"""Central configuration, loaded from environment variables / .env file.

Importing this module is the single place the rest of the codebase reads
settings from, so behaviour stays consistent whether you run the CLI, the
tests, or the demo script.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Load a .env file if present. Never commit your real .env (see .gitignore).
load_dotenv()

# Project root = the directory that contains this file.
ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

# --- Database -------------------------------------------------------------
# Default to a local SQLite file so the project runs with zero setup.
DB_URL = os.getenv("EHRSQL_DB_URL", f"sqlite:///{DATA_DIR / 'ehrsql.db'}")

# --- Translation backend --------------------------------------------------
# Which engine turns English into SQL. One of:
#   "auto"      pick the best available (an API if a key is set, else rules)
#   "rules"     offline keyword matcher (no install, no key)
#   "local"     open-source model running locally via Ollama
#   "anthropic" Claude API
#   "openai"    GPT API
BACKEND = os.getenv("EHRSQL_BACKEND", "auto").strip().lower()

# Anthropic (Claude)
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
# EHRSQL_MODEL kept as a fallback name for backward compatibility.
ANTHROPIC_MODEL = os.getenv(
    "EHRSQL_ANTHROPIC_MODEL", os.getenv("EHRSQL_MODEL", "claude-sonnet-4-6")
).strip()

# OpenAI (GPT)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("EHRSQL_OPENAI_MODEL", "gpt-4o-mini").strip()

# Local open-source via Ollama (https://ollama.com). No key needed; you run
# `ollama serve` and `ollama pull <model>` first. Code-tuned models work best.
OLLAMA_URL = os.getenv("EHRSQL_OLLAMA_URL", "http://localhost:11434").strip()
OLLAMA_MODEL = os.getenv("EHRSQL_OLLAMA_MODEL", "qwen2.5-coder:7b").strip()

# Kept for backward compatibility with older code/imports.
MODEL = ANTHROPIC_MODEL
USE_LLM = BACKEND not in ("rules",) and (
    BACKEND != "auto" or bool(ANTHROPIC_API_KEY) or bool(OPENAI_API_KEY)
)

# --- Reliability / abstention --------------------------------------------
# If the translator's confidence is below this, we decline to answer.
ABSTAIN_THRESHOLD = float(os.getenv("EHRSQL_ABSTAIN_THRESHOLD", "0.6"))

# --- Caching --------------------------------------------------------------
CACHE_DIR = DATA_DIR / "query_cache"
CACHE_DIR.mkdir(exist_ok=True)

# --- Dataset reference "now" ---------------------------------------------
# Real EHR timestamps are shifted, so there is no true "today". We anchor
# relative time expressions ("last 24 hours") to the latest event time in
# the database. generate_data.py writes this value into a small meta table.
META_NOW_KEY = "reference_now"
