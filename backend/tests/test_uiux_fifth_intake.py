"""UI／UX 第五份：企業端收件示範資料（F-337～F-341）。T-HN-226～229、T-HN-253（原 230，跟 test_intake.py 撞號改號）（後端部分）。一律 mock、斷網可跑。"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.intake import seed, store

ROOT = Path(__file__).resolve().parents[2]
REQUIRED = {"module", "module_name", "case_id", "submitted_at", "customer", "payload", "internal", "nodes", "current", "referral"}


@pytest.fixture
def intake(client):
    store.reset()
    yield client
    store.reset()


def _walk(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k, v
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def test_demo_cases_format(intake):
    """T-HN-226：8 件都跟 store.submit() 建的案件同格式；引用的文件都存在；身分證字號、帳號是 FAKE- 開頭或遮罩。"""
    assert seed.load() == 8
    ref = store.get(store.submit("payroll", {}, {}, [{"id": "a", "label": "A"}], "x"))
    for c in store.all_cases():
        if c is ref:
            continue
        assert REQUIRED <= set(c) and set(ref) <= set(c)
        assert c["module"] in store.MODULE_NAMES and c["case_id"].startswith("IN-")
        assert all({"id", "label", "status", "done_at", "by"} <= set(n) for n in c["nodes"])
        assert c["files"] and all((seed.FILES_DIR / f["file"]).is_file() for f in c["files"])
        assert all((seed.FILES_DIR / f["file"]).stat().st_size < 200 * 1024 for f in c["files"])
        for k, v in _walk(c["payload"]):
            if k in ("id_no", "account", "扣款帳號") and isinstance(v, str):
                assert v.startswith("FAKE-"), (k, v)
    mods = {c["module"] for c in store.all_cases()}
    assert mods == {"sme-loan", "trade-lc", "biz-account", "payroll"}
    cur = {c["current"] for c in store.all_cases()}
    assert None in cur and "first_review" in cur and "in_review" in cur  # 剛送件、已轉授信、已完成都有


def test_startup_load_only_when_empty(intake):
    """T-HN-227：空的 → 載入 8 件；已有 1 件 → 不載入、仍 1 件。"""
    assert seed.load() == 8 and len(store.CASES) == 8
    assert any(a["action"] == "載入示範收件" for a in store.AUDIT)
    store.reset()
    store.submit("payroll", {}, {}, [{"id": "a", "label": "A"}], "x")
    assert seed.load() == 0 and len(store.CASES) == 1


def test_startup_hook_registered():
    """T-HN-227：後端啟動時會呼叫 seed.load（router on_startup）。"""
    from app.main import app
    handlers = list(getattr(app.router, "on_startup", []))
    assert seed.startup in handlers


def test_generator_reproducible(tmp_path):
    """T-HN-228：跑 make_intake_samples.py 的結果跟 commit 的檔案相同（缺產生器套件時略過）。"""
    pytest.importorskip("fpdf")
    pytest.importorskip("fontTools")
    def digest():
        d = ROOT / "data" / "intake_demo"
        return {p.relative_to(d).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.rglob("*")) if p.is_file()}
    before = digest()
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "make_intake_samples.py")], capture_output=True, text=True, cwd=ROOT)
    if r.returncode != 0 and "找不到可嵌入的中文字型" in (r.stdout + r.stderr):
        pytest.skip("沒有中文字型")
    assert r.returncode == 0, r.stderr
    assert digest() == before


def test_list_detail_and_files(intake):
    """T-HN-229（後端）：清單 8 件、最新在最上面；明細有文件；文件可取（PDF／PNG）；不在清單的檔名 404。"""
    seed.load()
    rows = intake.get("/api/intake/cases").json()
    assert len(rows) == 8 and rows == sorted(rows, key=lambda r: r["submitted_at"], reverse=True)
    assert all(r["file_count"] > 0 for r in rows)
    d = intake.get(f"/api/intake/cases/{rows[0]['case_id']}").json()
    assert d["files"]
    f = d["files"][0]["file"]
    r = intake.get(f"/api/intake/cases/{d['case_id']}/files/{f}")
    assert r.status_code == 200 and r.headers["content-type"] in ("application/pdf", "image/png") and "inline" in r.headers["content-disposition"]
    assert intake.get(f"/api/intake/cases/{d['case_id']}/files/..%2F..%2Fcases.json").status_code == 404
    other = next(x for x in d["files"][1:] or [{"file": "nope.pdf"}])
    assert intake.get(f"/api/intake/cases/{rows[-1]['case_id']}/files/{other['file']}").status_code in (200, 404)
    lc = next(r for r in rows if r["module"] == "trade-lc")
    assert intake.get(f"/api/intake/cases/{lc['case_id']}").json()["credit_note"]
    pr = next(r for r in rows if r["module"] == "payroll")
    m = intake.get(f"/api/intake/cases/{pr['case_id']}").json()["media"]
    assert m["error_count"] == 0 and m["trailer_ok"]


def test_reset_back_to_demo(intake):
    """T-HN-253（原第五份 T-HN-230；後端）：新送一件 → 9 件 → 重置 Demo → 回到 8 件、狀態是初始值。"""
    seed.load()
    init = {c["customer"]: c["current"] for c in store.all_cases()}
    first = store.all_cases()[0]["case_id"]
    intake.post(f"/api/intake/cases/{first}/advance")
    store.submit("payroll", {}, {}, [{"id": "a", "label": "A"}], "新客戶")
    assert len(intake.get("/api/intake/cases").json()) == 9
    assert intake.get("/api/intake/cases").json()[0]["customer"] == "新客戶"
    assert intake.post("/api/reset").status_code == 200
    rows = intake.get("/api/intake/cases").json()
    assert len(rows) == 8 and {r["customer"]: r["current"] for r in rows} == init


def test_demo_json_marks_fictional():
    """資料檔照樣標虛構（第 4.2 節第 5 點）；檔案位置跟 Dockerfile 一致（部署後不變空）。"""
    data = json.loads((ROOT / "data" / "intake_demo" / "cases.json").read_text(encoding="utf-8"))
    assert "虛構" in data["note"] and len(data["cases"]) == 8
    assert "COPY data/intake_demo data/intake_demo" in (ROOT / "Dockerfile").read_text(encoding="utf-8")
