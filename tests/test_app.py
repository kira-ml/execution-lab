from __future__ import annotations

import os
from pathlib import Path

import pytest

streamlit = pytest.importorskip("streamlit")
AppTest = pytest.importorskip("streamlit.testing.v1").AppTest

TEST_URL = os.environ.get("EXECUTION_LAB_TEST_DATABASE_URL")
if not TEST_URL:
    pytest.skip(
        "set EXECUTION_LAB_TEST_DATABASE_URL to run the Streamlit integration test",
        allow_module_level=True,
    )

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.integration


def test_app_boots_and_navigates(monkeypatch):
    monkeypatch.setenv("EXECUTION_LAB_DATABASE_URL", TEST_URL)
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    assert not at.exception
    assert any("Decision reliability" in title.value for title in at.title)

    for page in ("Data", "Order Decision", "Portfolio Audit", "Run History", "Method"):
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, page
        assert any(title.value for title in at.title)
