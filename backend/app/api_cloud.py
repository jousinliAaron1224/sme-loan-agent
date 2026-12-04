"""上傳與 AWS 狀態 API（F-31／F-32 的上傳、F-35 的狀態列）。main.py 用 include_router 掛上來。

| 方法 | 路徑 | 用途 |
|---|---|---|
| POST | /api/uploads | 上傳檔案（multipart：file、session_id），回 file_id、種類、大小、sha256 |
| GET | /api/uploads/{file_id} | 取回檔案（前端播放音檔、顯示圖片）；可用 `?access_token=` 代替標頭 |
| GET | /api/cloud/status | 每個 AWS 服務的模式與狀態（綠＝AWS 即時、灰＝示範、紅＝錯誤） |
| POST | /api/cloud/status/refresh | 重新檢查（aws 模式才會連 AWS） |
"""
from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .cloud import get_cloud
from .cloud.uploads import UploadError, clear_uploads, get_upload, save_upload

__all__ = ["router", "clear_uploads"]

router = APIRouter()


@router.post("/api/uploads")
def upload_file(file: UploadFile = File(...), session_id: str = Form("")) -> dict:
    try:
        return save_upload(file.file, file.filename or "", session_id or None, file.content_type or "")
    except UploadError as exc:
        raise HTTPException(exc.status, str(exc))
    finally:
        file.file.close()


@router.get("/api/uploads/{file_id}")
def download_file(file_id: str, access_token: str | None = None) -> FileResponse:
    """`<audio>` 不能帶標頭：這一支另外接受 `?access_token=<token>`（驗證在 auth/deps.py 的 require_login 統一做）。"""
    try:
        meta = get_upload(file_id)
    except UploadError as exc:
        raise HTTPException(exc.status, str(exc))
    return FileResponse(meta["path"], media_type=meta["content_type"], filename=meta["filename"])


@router.get("/api/cloud/status")
def cloud_status() -> dict:
    return get_cloud().status_report()


@router.post("/api/cloud/status/refresh")
def cloud_status_refresh() -> dict:
    return get_cloud().status_report(refresh=True)
