import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import engine  # noqa: E402

SCRIPT_PATH = os.path.join(ROOT, "script.yaml")
SCHEMA_PATH = os.path.join(ROOT, "schema.json")


@pytest.fixture(scope="session")
def script():
    return engine.load_script(SCRIPT_PATH)
