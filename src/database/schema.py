"""Relational schema for the EHR warehouse.

The table layout is a simplified subset of the MIMIC-III schema, which is the
real database the EHRSQL benchmark targets. Keeping the same table/column
names means questions written for MIMIC-III translate naturally here, and you
can later point the project at the real data with little change.

Tables
------
patients        One row per patient (de-identified).
admissions      One row per hospital admission.
icustays        One row per ICU stay (an admission can have several).
d_labitems      Dictionary of lab test definitions (id -> human label).
labevents       Individual lab measurements.
prescriptions   Medications ordered during an admission.
d_icd_diagnoses Dictionary of diagnosis codes (ICD code -> title).
diagnoses_icd   Diagnoses assigned to an admission.
meta            Small key/value table (e.g. the dataset reference "now").
"""
from __future__ import annotations

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
)

metadata = MetaData()

patients = Table(
    "patients",
    metadata,
    Column("subject_id", Integer, primary_key=True),
    Column("gender", String(1)),            # 'M' / 'F'
    Column("dob", DateTime),                 # date of birth (shifted)
    Column("dod", DateTime, nullable=True),  # date of death, if any
)

admissions = Table(
    "admissions",
    metadata,
    Column("hadm_id", Integer, primary_key=True),
    Column("subject_id", Integer, ForeignKey("patients.subject_id")),
    Column("admittime", DateTime),
    Column("dischtime", DateTime),
    Column("admission_type", String(20)),    # EMERGENCY / ELECTIVE / URGENT
    Column("diagnosis", String(120)),        # free-text admitting diagnosis
    Column("hospital_expire_flag", Integer),  # 1 if patient died in hospital
)

icustays = Table(
    "icustays",
    metadata,
    Column("icustay_id", Integer, primary_key=True),
    Column("hadm_id", Integer, ForeignKey("admissions.hadm_id")),
    Column("subject_id", Integer, ForeignKey("patients.subject_id")),
    Column("first_careunit", String(20)),    # MICU / SICU / CCU ...
    Column("intime", DateTime),
    Column("outtime", DateTime),
    Column("los", Float),                     # length of stay in days
)

d_labitems = Table(
    "d_labitems",
    metadata,
    Column("itemid", Integer, primary_key=True),
    Column("label", String(60)),             # e.g. 'Glucose', 'Creatinine'
    Column("valueuom", String(20)),          # unit of measure
)

labevents = Table(
    "labevents",
    metadata,
    Column("labevent_id", Integer, primary_key=True),
    Column("subject_id", Integer, ForeignKey("patients.subject_id")),
    Column("hadm_id", Integer, ForeignKey("admissions.hadm_id")),
    Column("itemid", Integer, ForeignKey("d_labitems.itemid")),
    Column("charttime", DateTime),
    Column("valuenum", Float),
    Column("flag", String(12), nullable=True),  # 'abnormal' or NULL
)

prescriptions = Table(
    "prescriptions",
    metadata,
    Column("prescription_id", Integer, primary_key=True),
    Column("hadm_id", Integer, ForeignKey("admissions.hadm_id")),
    Column("subject_id", Integer, ForeignKey("patients.subject_id")),
    Column("drug", String(80)),
    Column("startdate", DateTime),
    Column("enddate", DateTime),
    Column("dose_val_rx", String(20)),
    Column("dose_unit_rx", String(20)),
)

d_icd_diagnoses = Table(
    "d_icd_diagnoses",
    metadata,
    Column("icd_code", String(10), primary_key=True),
    Column("long_title", String(120)),
)

diagnoses_icd = Table(
    "diagnoses_icd",
    metadata,
    Column("row_id", Integer, primary_key=True),
    Column("subject_id", Integer, ForeignKey("patients.subject_id")),
    Column("hadm_id", Integer, ForeignKey("admissions.hadm_id")),
    Column("icd_code", String(10), ForeignKey("d_icd_diagnoses.icd_code")),
)

meta = Table(
    "meta",
    metadata,
    Column("key", String(40), primary_key=True),
    Column("value", String(60)),
)

# A compact, human-readable description of the schema. The Text-to-SQL
# translator includes this in its prompt so the model knows what tables and
# columns exist. Keeping it here (next to the real schema) keeps the two in
# sync.
SCHEMA_DESCRIPTION = """\
Tables and columns (SQLite/PostgreSQL compatible):

patients(subject_id, gender, dob, dod)
  - one row per patient. dod is NULL unless the patient has died.
admissions(hadm_id, subject_id, admittime, dischtime, admission_type,
           diagnosis, hospital_expire_flag)
  - one hospital stay. hospital_expire_flag = 1 means died in hospital.
icustays(icustay_id, hadm_id, subject_id, first_careunit, intime, outtime, los)
  - one ICU stay; los is length of stay in days.
d_labitems(itemid, label, valueuom)
  - lookup of lab test names, e.g. label IN ('Glucose','Creatinine',
    'Hemoglobin','Potassium','Sodium','WBC').
labevents(labevent_id, subject_id, hadm_id, itemid, charttime, valuenum, flag)
  - one lab measurement. Join to d_labitems on itemid to filter by test name.
    flag = 'abnormal' for out-of-range results.
prescriptions(prescription_id, hadm_id, subject_id, drug, startdate, enddate,
              dose_val_rx, dose_unit_rx)
  - one medication order.
d_icd_diagnoses(icd_code, long_title)
  - lookup of diagnosis code -> description.
diagnoses_icd(row_id, subject_id, hadm_id, icd_code)
  - diagnoses assigned to an admission. Join to d_icd_diagnoses for the title.

Notes:
- Patient age = years between patients.dob and the admission's admittime.
- There is no real "current time". Relative time expressions are anchored to
  a fixed reference timestamp stored in meta(key='reference_now').
"""
