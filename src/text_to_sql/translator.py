"""Turn a natural-language question into SQL.

The translation step is pluggable (see backends.py). This module:
  * holds the offline rule-based backend (no model needed), and
  * dispatches to whichever backend config selects, falling back to rules if
    a model backend is unavailable (no key, no server, network error).

Every path returns the same `Translation` object, so everything downstream
(abstention, execution, tests) is backend-agnostic.
"""
from __future__ import annotations

import re

from src.text_to_sql import backends, temporal
from src.text_to_sql.types import Translation  # re-exported for callers

__all__ = ["Translation", "translate"]


# --------------------------------------------------------------------------
# Rule-based offline backend
# --------------------------------------------------------------------------
def _translate_rules(question: str, tinfo: temporal.TemporalInfo) -> Translation:
    q = question.lower()

    def make(sql: str, conf: float, reason: str) -> Translation:
        return Translation(question, True, sql.strip(), conf, reason,
                           "rules", tinfo.phrases)

    def abstain(reason: str, conf: float = 0.2) -> Translation:
        return Translation(question, False, "", conf, reason, "rules",
                           tinfo.phrases)

    cutoff = tinfo.cutoff_iso()

    # --- Clearly out-of-scope -> abstain (exercises the safety path) ------
    if any(w in q for w in ["address", "phone", "ssn", "email", "name of the patient",
                            "insurance", "next of kin"]):
        return abstain("That information is not in the schema.")
    if "weather" in q or "stock" in q:
        return abstain("Unrelated to the clinical database.")

    # --- Counting patients -----------------------------------------------
    if "how many" in q and "patient" in q and "died" not in q and "icu" not in q:
        if "female" in q or "women" in q:
            return make("SELECT COUNT(*) AS n FROM patients WHERE gender = 'F';",
                        0.9, "Count patients filtered by gender.")
        if "male" in q or " men" in q:
            return make("SELECT COUNT(*) AS n FROM patients WHERE gender = 'M';",
                        0.9, "Count patients filtered by gender.")
        return make("SELECT COUNT(*) AS n FROM patients;", 0.95,
                    "Simple count of all patients.")

    # --- Deaths -----------------------------------------------------------
    if "died" in q or "death" in q or "mortality" in q:
        return make(
            "SELECT COUNT(DISTINCT subject_id) AS n FROM admissions "
            "WHERE hospital_expire_flag = 1;",
            0.85, "Count patients who died in hospital.")

    # --- ICU length of stay ----------------------------------------------
    if "length of stay" in q or ("icu" in q and "average" in q) or "los" in q:
        return make("SELECT AVG(los) AS avg_los_days FROM icustays;", 0.85,
                    "Average ICU length of stay.")

    # --- Prescriptions for a drug ----------------------------------------
    m = re.search(r"(?:prescribed|given|on)\s+([a-z]+)", q)
    if "prescrib" in q or (m and m.group(1) in
                           {"vancomycin", "furosemide", "insulin", "aspirin",
                            "metoprolol", "norepinephrine"}):
        drug = m.group(1).capitalize() if m else "Vancomycin"
        return make(
            "SELECT DISTINCT p.subject_id, pr.drug "
            "FROM prescriptions pr JOIN patients p "
            "ON p.subject_id = pr.subject_id "
            f"WHERE LOWER(pr.drug) = LOWER('{drug}');",
            0.8, f"Patients prescribed {drug}.")

    # --- Abnormal labs, possibly time-bounded ----------------------------
    if "abnormal" in q or ("lab" in q and ("how many" in q or "count" in q)):
        lab = None
        for name in ["glucose", "creatinine", "hemoglobin", "potassium",
                     "sodium", "wbc"]:
            if name in q:
                lab = name
                break
        where = ["le.flag = 'abnormal'"] if "abnormal" in q else []
        joins = ("FROM labevents le "
                 "JOIN d_labitems d ON d.itemid = le.itemid ")
        if lab:
            where.append(f"LOWER(d.label) = LOWER('{lab}')")
        if cutoff:
            where.append(f"le.charttime >= '{cutoff}'")
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        conf = 0.78 if not tinfo.detected else 0.72
        return make(f"SELECT COUNT(*) AS n {joins}{clause};", conf,
                    "Count lab events with optional test/time/abnormal filters.")

    # --- Recent lab events (generic temporal) ----------------------------
    if "lab" in q and tinfo.detected and cutoff:
        return make(
            "SELECT le.subject_id, d.label, le.valuenum, le.charttime "
            "FROM labevents le JOIN d_labitems d ON d.itemid = le.itemid "
            f"WHERE le.charttime >= '{cutoff}' "
            "ORDER BY le.charttime DESC LIMIT 20;",
            0.7, "Recent lab events within the relative time window.")

    # --- Nothing matched: low confidence, let abstention handle it -------
    return Translation(
        question, answerable=True, sql="", confidence=0.3,
        reason="No reliable pattern matched (offline mode).",
        backend="rules", temporal_phrases=tinfo.phrases,
    )


# --------------------------------------------------------------------------
# Public entry point
# --------------------------------------------------------------------------
def translate(question: str) -> Translation:
    """Translate `question` to SQL using the configured backend.

    If a model backend is selected but unavailable (missing key/server/network
    error), we degrade gracefully to the offline rule-based backend rather than
    failing the request.
    """
    tinfo = temporal.analyze(question)
    name = backends.select_backend_name()

    if name == "rules":
        return _translate_rules(question, tinfo)

    try:
        backend = backends.get_backend(name)
        return backend.translate(question, tinfo)
    except Exception as exc:  # noqa: BLE001 - any backend failure -> fallback
        fallback = _translate_rules(question, tinfo)
        fallback.reason = f"{name} backend unavailable ({exc}); used rules."
        return fallback
