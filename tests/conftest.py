"""Shared pytest fixtures.

Builds the synthetic database once for the whole test session so the
execution-based tests have data to run against.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.database.generate_data import generate


@pytest.fixture(scope="session", autouse=True)
def _build_database():
    generate()
    yield
