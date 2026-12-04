import os
import sys
import tempfile
from pathlib import Path

# 測試一律用 mock，不打真的模型；狀態寫到暫存資料夾
os.environ["LLM_PROVIDER"] = "mock"
os.environ["BANK_MODE"] = "auto"
os.environ["RUNTIME_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from app import progress, state
from app.main import app


class Clock:
    """把進度軸的時間往前撥。"""
    def __init__(self):
        self.skip = 0.0

    def time(self):
        import time
        return time.time() + self.skip


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(progress, "time", c)
    return c


@pytest.fixture
def client():
    state.reset()
    return TestClient(app)
