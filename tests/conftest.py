"""测试夹具：每个用例一个全新的临时数据库与归档目录，绝不触碰 demo/data/。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from demo import db, storage  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "strataward.db")
    storage.initialize_storage()
    from demo.app import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def data_dir(tmp_path):
    return tmp_path
