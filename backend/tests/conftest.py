from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import Settings

FIXTURES_DIR = Path(__file__).parent / "ingestion" / "fixtures"


@pytest.fixture(scope="session")
def fixtures_dir() -> Path:
    return FIXTURES_DIR


@pytest.fixture
def default_settings() -> Settings:
    return Settings()
