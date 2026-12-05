"""Guards against SQL that SQLite accepts but PostgreSQL (the deployed database) rejects."""
import logging
import re
from pathlib import Path


def test_no_sum_over_boolean_expression():
    """PostgreSQL has no sum(boolean): /usage failed in production with 'function sum(boolean) does not exist'."""
    src = (Path(__file__).resolve().parent.parent / "app" / "api.py").read_text(encoding="utf-8")
    assert not re.search(r"func\.sum\([^()]*\.is_\(", src), "wrap boolean conditions in case(...) before summing"


def test_httpx_logs_do_not_expose_api_keys():
    import app.api  # noqa: F401  (configures logging)
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
