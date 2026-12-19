import sys
from pathlib import Path
import pytest

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root/"server"), str(root/"scripts"), str(root/"spark")]

import config
import db


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB", str(tmp_path/"test.sqlite"))
    db.init()
