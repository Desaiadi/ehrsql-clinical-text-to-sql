"""Generate a synthetic EHR dataset that mimics MIMIC-III's structure.

IMPORTANT: this is fully synthetic, randomly generated data. It contains NO
real patients. It exists so the project runs out of the box. To use the real
MIMIC-III / eICU data you must get credentialed access from PhysioNet
(https://physionet.org) and load those tables instead — see the README.

The generator anchors a "reference now" so that relative time questions
("last 24 hours", "this week") have meaningful answers: the most recent lab
events are placed shortly before that anchor.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from sqlalchemy import insert
from sqlalchemy.engine import Engine

import config
from src.database import schema
from src.database.connection import get_engine

# A fixed seed makes the dataset reproducible (same data every run) which is
# what the execution-based tests rely on.
SEED = 20260603

LAB_DEFS = [
    ("Glucose", "mg/dL", 70, 110, 40, 400),
    ("Creatinine", "mg/dL", 0.6, 1.3, 0.3, 8.0),
    ("Hemoglobin", "g/dL", 12.0, 17.0, 5.0, 20.0),
    ("Potassium", "mEq/L", 3.5, 5.1, 2.0, 7.5),
    ("Sodium", "mEq/L", 135, 145, 110, 165),
    ("WBC", "K/uL", 4.0, 11.0, 0.5, 40.0),
]

ICD_DEFS = [
    ("4280", "Congestive heart failure, unspecified"),
    ("5849", "Acute kidney failure, unspecified"),
    ("0389", "Unspecified septicemia"),
    ("41401", "Coronary atherosclerosis of native coronary artery"),
    ("51881", "Acute respiratory failure"),
    ("25000", "Diabetes mellitus without complication"),
]

DIAGNOSES_FREETEXT = [
    "SEPSIS", "PNEUMONIA", "CHEST PAIN", "CONGESTIVE HEART FAILURE",
    "ACUTE KIDNEY INJURY", "DIABETIC KETOACIDOSIS",
]

DRUGS = [
    ("Furosemide", "40", "mg"),
    ("Insulin", "10", "units"),
    ("Vancomycin", "1000", "mg"),
    ("Aspirin", "81", "mg"),
    ("Norepinephrine", "8", "mcg/min"),
    ("Metoprolol", "25", "mg"),
]

CAREUNITS = ["MICU", "SICU", "CCU", "CSRU"]
ADMIT_TYPES = ["EMERGENCY", "ELECTIVE", "URGENT"]


def _reset_tables(engine: Engine) -> None:
    schema.metadata.drop_all(engine)
    schema.metadata.create_all(engine)


def generate(n_patients: int = 60) -> str:
    """Build a fresh synthetic database. Returns the reference-now ISO string."""
    random.seed(SEED)
    engine = get_engine()
    _reset_tables(engine)

    # Anchor "now" to a fixed point so relative-time questions are stable.
    reference_now = datetime(2026, 6, 1, 12, 0, 0)

    patients_rows, admissions_rows, icustays_rows = [], [], []
    labevents_rows, prescriptions_rows, diagnoses_rows = [], [], []

    hadm_seq, icustay_seq, labevent_seq, rx_seq, dx_seq = 0, 0, 0, 0, 0

    for subject_id in range(1, n_patients + 1):
        gender = random.choice(["M", "F"])
        age_years = random.randint(18, 92)
        dob = reference_now - timedelta(days=age_years * 365 + random.randint(0, 364))
        died = random.random() < 0.18
        dod = None

        patients_rows.append(
            dict(subject_id=subject_id, gender=gender, dob=dob, dod=None)
        )

        # 1-3 admissions per patient.
        for _ in range(random.randint(1, 3)):
            hadm_seq += 1
            hadm_id = hadm_seq
            # Admission somewhere in the ~60 days before "now".
            admit = reference_now - timedelta(
                days=random.randint(0, 60), hours=random.randint(0, 23)
            )
            los_days = random.randint(1, 14)
            disch = admit + timedelta(days=los_days)
            expired = 1 if (died and random.random() < 0.5) else 0
            if expired:
                dod = disch

            admissions_rows.append(
                dict(
                    hadm_id=hadm_id,
                    subject_id=subject_id,
                    admittime=admit,
                    dischtime=disch,
                    admission_type=random.choice(ADMIT_TYPES),
                    diagnosis=random.choice(DIAGNOSES_FREETEXT),
                    hospital_expire_flag=expired,
                )
            )

            # ICU stay for most admissions.
            if random.random() < 0.8:
                icustay_seq += 1
                in_time = admit + timedelta(hours=random.randint(0, 12))
                icu_los = round(random.uniform(0.5, float(los_days)), 2)
                icustays_rows.append(
                    dict(
                        icustay_id=icustay_seq,
                        hadm_id=hadm_id,
                        subject_id=subject_id,
                        first_careunit=random.choice(CAREUNITS),
                        intime=in_time,
                        outtime=in_time + timedelta(days=icu_los),
                        los=icu_los,
                    )
                )

            # Lab events spread across the stay, with some very recent ones so
            # "last 24 hours" returns rows.
            for _ in range(random.randint(4, 10)):
                labevent_seq += 1
                itemid = random.randint(1, len(LAB_DEFS))
                label, uom, lo, hi, vmin, vmax = LAB_DEFS[itemid - 1]
                # Bias chart times toward the recent end of the admission.
                offset_hours = random.choice(
                    [random.randint(0, 23)] * 2 + [random.randint(0, los_days * 24)]
                )
                charttime = reference_now - timedelta(hours=offset_hours)
                value = round(random.uniform(vmin, vmax), 2)
                flag = "abnormal" if (value < lo or value > hi) else None
                labevents_rows.append(
                    dict(
                        labevent_id=labevent_seq,
                        subject_id=subject_id,
                        hadm_id=hadm_id,
                        itemid=itemid,
                        charttime=charttime,
                        valuenum=value,
                        flag=flag,
                    )
                )

            # Prescriptions.
            for _ in range(random.randint(1, 4)):
                rx_seq += 1
                drug, dose, unit = random.choice(DRUGS)
                prescriptions_rows.append(
                    dict(
                        prescription_id=rx_seq,
                        hadm_id=hadm_id,
                        subject_id=subject_id,
                        drug=drug,
                        startdate=admit,
                        enddate=disch,
                        dose_val_rx=dose,
                        dose_unit_rx=unit,
                    )
                )

            # Diagnoses.
            for _ in range(random.randint(1, 3)):
                dx_seq += 1
                icd_code, _title = random.choice(ICD_DEFS)
                diagnoses_rows.append(
                    dict(
                        row_id=dx_seq,
                        subject_id=subject_id,
                        hadm_id=hadm_id,
                        icd_code=icd_code,
                    )
                )

        # Persist date of death if assigned.
        if dod is not None:
            patients_rows[-1]["dod"] = dod

    labitem_rows = [
        dict(itemid=i + 1, label=label, valueuom=uom)
        for i, (label, uom, *_rest) in enumerate(LAB_DEFS)
    ]
    icd_rows = [
        dict(icd_code=code, long_title=title) for code, title in ICD_DEFS
    ]

    with engine.begin() as conn:
        conn.execute(insert(schema.patients), patients_rows)
        conn.execute(insert(schema.admissions), admissions_rows)
        if icustays_rows:
            conn.execute(insert(schema.icustays), icustays_rows)
        conn.execute(insert(schema.d_labitems), labitem_rows)
        conn.execute(insert(schema.labevents), labevents_rows)
        conn.execute(insert(schema.prescriptions), prescriptions_rows)
        conn.execute(insert(schema.d_icd_diagnoses), icd_rows)
        conn.execute(insert(schema.diagnoses_icd), diagnoses_rows)
        conn.execute(
            insert(schema.meta),
            [{"key": config.META_NOW_KEY, "value": reference_now.isoformat()}],
        )

    return reference_now.isoformat()


if __name__ == "__main__":
    now = generate()
    print(f"Synthetic EHR database created at: {config.DB_URL}")
    print(f"Reference 'now' anchored to: {now}")
