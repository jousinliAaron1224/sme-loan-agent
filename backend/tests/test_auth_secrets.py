"""T-HN-066 密碼不外洩（鐵律 18）：登入、改密碼、重設密碼一輪，所有回應與 log 都不含明碼密碼、`scrypt$`、AUTH_SECRET；
帳號檔的 pw 都是 scrypt 雜湊；data/runtime/ 不進 git。"""
from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

from app.auth import audit, store, tokens
from app.auth.passwords import DEFAULT_PASSWORD
from conftest import login_as

REPO = Path(__file__).resolve().parents[2]
NEW_PW = "Leak9Check42"
WRONG_PW = "Wrong9Guess77"


def test_T_HN_066_no_password_or_secret_leaks(client, anon_client, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    responses = []

    def keep(r):
        responses.append(r.text)
        return r

    secret = tokens.secret()
    keep(anon_client.post("/api/auth/login", json={"email": "advisor@workbench.demo", "password": WRONG_PW}))
    keep(anon_client.post("/api/auth/login", json={"email": "ghost@workbench.demo", "password": WRONG_PW}))
    responses.append(json.dumps(login_as(anon_client, "A001"), ensure_ascii=False))
    for path in ("/api/me", "/api/me/logins", "/api/users"):
        keep(anon_client.get(path))
    keep(anon_client.patch("/api/me", json={"name": "周理專（虛構）", "title": "理專"}))
    keep(anon_client.post("/api/me/password", json={"current_password": WRONG_PW, "new_password": NEW_PW}))
    keep(anon_client.post("/api/me/password", json={"current_password": DEFAULT_PASSWORD, "new_password": "short1"}))
    keep(anon_client.post("/api/me/password", json={"current_password": DEFAULT_PASSWORD, "new_password": NEW_PW}))
    keep(anon_client.post("/api/auth/login", json={"email": "advisor@workbench.demo", "password": NEW_PW}))
    # 格式怪的請求也不能把密碼原樣回出來（例如 422 回 input）
    keep(anon_client.post("/api/auth/login", json=[DEFAULT_PASSWORD]))
    keep(anon_client.post("/api/auth/login", content=f'{{"password": "{NEW_PW}"',
                          headers={"Content-Type": "application/json"}))
    keep(anon_client.post("/api/me/password", json={"current_password": NEW_PW, "new_password": [NEW_PW]}))
    for path in ("/api/admin/users", "/api/admin/audit"):
        keep(client.get(path))
    keep(client.patch("/api/admin/users/A001", json={"role": "wealth_supervisor"}))
    keep(client.post("/api/admin/users/A001/reset-password"))
    keep(client.get("/api/admin/users"))
    keep(client.get("/api/admin/audit"))
    keep(client.get("/api/health"))

    out, err = capfd.readouterr()
    haystacks = {"回應": "\n".join(responses), "log": caplog.text, "stdout": out, "stderr": err,
                 "稽核": audit.audit_path().read_text(encoding="utf-8")}
    for where, text in haystacks.items():
        for needle in (DEFAULT_PASSWORD, NEW_PW, WRONG_PW, "scrypt$", secret):
            assert needle not in text, f"{where} 出現了不該出現的內容"
        assert '"pw"' not in text, where

    saved = json.loads(store.accounts_path().read_text(encoding="utf-8"))["items"]
    assert saved and all(u["pw"].startswith("scrypt$") for u in saved)
    assert not any(DEFAULT_PASSWORD in u["pw"] or NEW_PW in u["pw"] for u in saved)


def test_T_HN_066_runtime_not_in_git():
    out = subprocess.run(["git", "ls-files", "data/runtime"], cwd=REPO, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == ""
    ignored = subprocess.run(["git", "check-ignore", "-q", "data/runtime/accounts.json"], cwd=REPO)
    assert ignored.returncode == 0, "data/runtime/ 要在 .gitignore 裡"


def test_T_HN_066_default_password_only_in_allowed_places():
    """預設密碼只能出現在 backend/app/auth/ 的常數、測試與文件裡（鐵律 18）。"""
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                         cwd=REPO, capture_output=True, text=True, check=True).stdout.splitlines()
    allowed = ("backend/app/auth/", "backend/tests/", "docs/", "README.md", "PROGRESS.md", "ARCHITECTURE.md",
               "frontend/src/auth/")   # 前端登入頁的「示範帳號」按鈕會帶入預設密碼（F-86）
    hits = []
    for rel in out:
        p = REPO / rel
        if rel.startswith(allowed) or not p.is_file() or p.stat().st_size > 2_000_000:
            continue
        if DEFAULT_PASSWORD in p.read_text(encoding="utf-8", errors="ignore"):
            hits.append(rel)
    assert not hits, hits
