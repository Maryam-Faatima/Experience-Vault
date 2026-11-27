import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.setdefault("EMBEDDER", "hashing")

from app import db as dbm, embeddings  # noqa: E402
from app.config import settings  # noqa: E402
from app.llm import LLMRouter, set_router  # noqa: E402
from app.llm.providers import MockProvider  # noqa: E402

# Tests talk to the API with X-User-Id instead of logging in, and must not share cached answers.
settings.allow_header_auth = True
settings.cache_enabled = False


@pytest.fixture()
def db(tmp_path):
    settings.embedder = "hashing"
    embeddings._model = None
    dbm.reset_engine(f"sqlite:///{tmp_path}/t.db")
    s = dbm.session()
    yield s
    s.close()


@pytest.fixture()
def mock_llm():
    """Install a mock provider; tests set `.handler` to script replies."""
    prov = MockProvider()
    set_router(LLMRouter(prov, None, log_usage=False))
    yield prov
    set_router(None)
