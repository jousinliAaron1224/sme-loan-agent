"""首頁 API（F-89，README 14.5）：GET /api/home。

使用者從 request.state.user 讀（全站驗證放進去的約定：dict 有 user_id、name、role、perm）；拿不到回 401。
資料全部由 home.build_home 用程式算，不呼叫模型、不連網（鐵律 19）。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from .home import build_home

router = APIRouter(prefix="/api")


@router.get("/home")
def home(request: Request) -> dict:
    user = getattr(request.state, "user", None)
    if not isinstance(user, dict) or not user.get("user_id") or not user.get("role"):
        raise HTTPException(401, detail={"detail": "請重新登入。", "code": "unauthorized"})
    return build_home(user)


@router.get("/home/search")
def home_search(request: Request, q: str = "") -> dict:
    """F-93 首頁搜尋框：沿用知識庫檢索（BM25＋代碼比對，不經模型），回段落摘要給首頁列結果。"""
    user = getattr(request.state, "user", None)
    if not isinstance(user, dict) or not user.get("user_id"):
        raise HTTPException(401, detail={"detail": "請重新登入。", "code": "unauthorized"})
    q = q.strip()[:100]
    if not q:
        return {"query": "", "status": "not_found", "results": []}
    from .kb.search import get_kb

    res = get_kb().search(q, top_k=8)
    rows = []
    for p in res.passages:
        text = " ".join(p.text.split())
        rows.append({"id": p.id, "doc_id": p.doc_id, "title": p.title, "category": p.category,
                     "section": " > ".join(p.heading_path), "effective_date": p.effective_date,
                     "snippet": text[:120] + ("…" if len(text) > 120 else "")})
    return {"query": q, "status": res.status, "results": rows}
