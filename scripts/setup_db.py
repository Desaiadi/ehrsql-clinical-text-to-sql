"""Create (or rebuild) the synthetic EHR database.

    python scripts/setup_db.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from src.database.generate_data import generate


def main() -> None:
    print("Generating synthetic EHR warehouse (no real patient data)...")
    reference_now = generate()
    print(f"  database:      {config.DB_URL}")
    print(f"  reference now: {reference_now}")
    print("Done. Try:  python scripts/demo.py   or   python -m src.cli")


if __name__ == "__main__":
    main()
