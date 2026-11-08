"""Shared pytest helpers. pytest loads conftest.py automatically.

Tests never touch the network: they read the gzipped sample pages saved in
tests/fixtures/ during Phase 0 recon.
"""

import gzip
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> bytes:
    """Return the raw bytes of tests/fixtures/<name>.html.gz."""
    with gzip.open(FIXTURES / f"{name}.html.gz", "rb") as f:
        return f.read()


@pytest.fixture
def fixture_html():
    """Lets a test do `fixture_html("ad_mehran_12226667")`."""
    return load_fixture
