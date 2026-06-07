# EHRSQL Clinical Text-to-SQL Assistant (MIMIC-III + eICU style)

A clinical **Text-to-SQL** system: hospital-staff questions in plain English go
in, executable SQL comes out, runs against an EHR warehouse, and returns an
answer — *or* the assistant safely **abstains** when it shouldn't guess.

This repository is a clean, runnable implementation built around the ideas in
the [EHRSQL benchmark](https://github.com/glee4810/EHRSQL): natural-language
questions over a MIMIC-III-style schema, **temporal reasoning** for time
expressions, and a **reliability/abstention** module that declines unanswerable
or low-confidence requests.

> **Data note.** This project ships with a small, fully **synthetic** dataset
> that imitates the MIMIC-III table structure. It contains **no real patient
> data**. The real MIMIC-III / eICU databases require credentialed access via
> [PhysioNet](https://physionet.org/) (a training course + a signed data use
> agreement). See [Using real MIMIC-III / eICU data](#using-real-mimic-iii--eicu-data).

---

## What it does

```
question  ->  Text-to-SQL  ->  abstention check  ->  run SQL  ->  answer
                  |                   |
            confidence +        decline if unanswerable,
            answerable?         low-confidence, or SQL fails
```

- **Translate** an English question into a single read-only `SELECT`.
- **Reason about time** — "last 24 hours", "since admission", "this week" — by
  anchoring to a dataset reference timestamp.
- **Abstain** rather than return a possibly-wrong answer, and **report the
  abstention rate**.
- **Execute reproducibly** through a SQLAlchemy + pandas layer with a read-only
  safety guard, query caching, and a full query log.

## Quick start

```bash
# 1. Install dependencies (a virtual environment is recommended)
pip install -r requirements.txt

# 2. Build the synthetic database (creates data/ehrsql.db)
python scripts/setup_db.py

# 3a. Run the guided demo over the example questions
python scripts/demo.py

# 3b. Or ask your own questions interactively
python -m src.cli
```

No API key is needed — out of the box it uses an offline, rule-based
translator. You can also plug in a local open-source model or a hosted API; see
[Choosing a translation backend](#choosing-a-translation-backend).

## Choosing a translation backend

The step that turns English into SQL is pluggable. Set `EHRSQL_BACKEND` in your
`.env` (or environment):

| Backend | What it is | Setup | Cost / privacy |
| --- | --- | --- | --- |
| `rules` | offline keyword matcher | none | free, fully local |
| `local` | open-source model via [Ollama](https://ollama.com) | install Ollama, `ollama pull qwen2.5-coder:7b` | free, runs on your machine |
| `anthropic` | Claude API | `pip install anthropic`, set `ANTHROPIC_API_KEY` | paid, hosted |
| `openai` | GPT API | `pip install openai`, set `OPENAI_API_KEY` | paid, hosted |
| `auto` (default) | Claude or GPT if a key is set, else `rules` | — | — |

All backends return the same structured result, so the abstention logic, the
executor, and the tests are identical regardless of which one you pick. If a
model backend is selected but unreachable (no key, server down, network error),
the code **automatically falls back to the rule-based backend** instead of
failing.

```bash
# Run the same question through different backends:
EHRSQL_BACKEND=rules     python -m src.cli
EHRSQL_BACKEND=local     python -m src.cli   # needs Ollama running
EHRSQL_BACKEND=anthropic python -m src.cli   # needs ANTHROPIC_API_KEY
EHRSQL_BACKEND=openai    python -m src.cli   # needs OPENAI_API_KEY
```

For a local model, code-tuned options like `qwen2.5-coder:7b`,
`sqlcoder`, or general models like `llama3.1:8b` work well; set
`EHRSQL_OLLAMA_MODEL` to switch.

## Example session

```
ask> How many male patients are there?
  SQL: SELECT COUNT(*) AS n FROM patients WHERE gender = 'M';
  result: 36

ask> How many abnormal glucose results were recorded in the last 24 hours?
  [time terms detected: last 24 hours]
  SQL: SELECT COUNT(*) ... WHERE le.flag='abnormal' AND ... charttime >= '2026-05-31 12:00:00';
  result: 92

ask> What is the patient's home address?
  ABSTAINED (model_marked_unanswerable): I can't answer this from the available data.
```

## How it works

### 1. The warehouse (`src/database/`)
A simplified MIMIC-III schema defined with SQLAlchemy: `patients`,
`admissions`, `icustays`, `labevents`, `prescriptions`, `diagnoses_icd`, and
their dictionary tables. `generate_data.py` fills it with reproducible
synthetic data and stores a **reference "now"** so relative-time questions have
stable answers. Default storage is SQLite (zero setup); switch to PostgreSQL by
changing one URL.

### 2. Extraction layer (`src/extraction/query_runner.py`)
Runs SQL into pandas via `pandas.read_sql_query`. Before executing, every query
passes a **read-only guard** (single `SELECT`/`WITH` only — no writes, no
multiple statements). Results are cached on disk by query hash, and every query
is logged to `data/query_log.jsonl`.

### 3. Text-to-SQL (`src/text_to_sql/`)
- `prompts.py` — a schema-aware prompt that asks the model for strict JSON
  (`answerable`, `sql`, `confidence`, `reason`).
- `temporal.py` — detects time expressions and resolves them to concrete
  timestamps using the reference "now".
- `types.py` — the shared `Translation` result object.
- `backends.py` — pluggable model backends: Claude, GPT, and a local
  open-source model (Ollama), all behind one interface.
- `translator.py` — the offline rule-based backend plus the dispatcher that
  picks a backend and falls back to rules if a model is unavailable.
- `abstention.py` — the decision logic and metrics.

### 4. Orchestration (`src/assistant.py`, `src/cli.py`)
`Assistant.ask()` ties it together: translate → decide → execute, abstaining at
any step where answering would be unreliable, and tracking metrics throughout.

## Reliability & abstention

In healthcare, a confident wrong answer is worse than no answer. The assistant
abstains when:

| Reason | Trigger |
| --- | --- |
| `model_marked_unanswerable` | the question isn't answerable from the schema |
| `confidence_below_threshold` | model confidence < `EHRSQL_ABSTAIN_THRESHOLD` |
| `no_sql_produced` | no reliable query could be formed |
| `sql_failed_to_execute` | the generated SQL errored when run |

The abstention rate and its breakdown are reported after every demo/CLI run.

## Testing

```bash
python -m pytest -q
```

The suite includes **execution-based tests** — the same evaluation philosophy
as EHRSQL: queries are *run* and their *results* checked (e.g. gender counts
must sum to the patient total, a relative-time window must be a subset of all
events), not just inspected as text. There are also tests for temporal
detection, the abstention logic, and the read-only safety guard.

## Using real MIMIC-III / eICU data

1. Complete the required training and request access on
   [PhysioNet](https://physionet.org/content/mimiciii/).
2. Load the official tables into PostgreSQL (PhysioNet provides build scripts).
3. Set `EHRSQL_DB_URL` in `.env` to your PostgreSQL connection string.
4. Because the schema in `src/database/schema.py` mirrors MIMIC-III names, the
   translator and queries carry over with minimal changes. Expand
   `SCHEMA_DESCRIPTION` to expose more tables as needed.

## Project layout

```
ehrsql-clinical-text-to-sql/
├── config.py                  # central settings (env-driven)
├── src/
│   ├── assistant.py           # end-to-end orchestration
│   ├── cli.py                 # interactive CLI
│   ├── database/              # schema, connection, synthetic data
│   ├── extraction/            # SQL <-> pandas, caching, logging, safety
│   └── text_to_sql/           # prompts, temporal, backends, abstention
│       ├── prompts.py         # schema-aware prompt (asks for JSON)
│       ├── temporal.py        # time-expression handling
│       ├── types.py           # shared Translation result
│       ├── backends.py        # Claude / GPT / local Ollama backends
│       ├── translator.py      # rule backend + backend dispatcher
│       └── abstention.py      # reliability decision + metrics
├── scripts/                   # setup_db.py, demo.py
├── examples/                  # example questions (answerable + not)
└── tests/                     # temporal, abstention, execution-based tests
```

## License

MIT — see [LICENSE](LICENSE).

## Acknowledgements

Schema and task framing inspired by the MIMIC-III database (MIT-LCP) and the
EHRSQL benchmark. All data in this repository is synthetic.
