import os
import sys
import tempfile
from pathlib import Path

# 測試一律用 mock，不打真的模型；狀態寫到暫存資料夾
os.environ["LLM_PROVIDER"] = "mock"
os.environ["RUNTIME_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from app import state
from app.main import app


@pytest.fixture
def client():
    state.reset()
    return TestClient(app)
