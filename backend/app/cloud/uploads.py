"""上傳暫存（F-31／F-32 的入口）：檔案只放在 `/tmp/banking-agent-uploads/<session_id>/`，不在 repo、不用 docker volume。

限制（工程預設，README AWS 服務整合 11.3）：圖片 ≤ 3.5 MB、PDF ≤ 4 MB、音檔 ≤ 20 MB 且 ≤ 5 分鐘。
音檔長度只有 wav、m4a 能在本機讀出來（mp3 讀不到就不擋，Transcribe 輪詢 5 分鐘上限兜底）。
重置 Demo 時 `clear_uploads()` 刪掉暫存檔（main.py 的 /api/reset 呼叫）。
中繼資料只放記憶體：服務重啟後舊的 file_id 就找不到（跟 session 一樣）。
"""
from __future__ import annotations

import hashlib
import re
import shutil
import struct
import threading
import uuid
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO

UPLOAD_ROOT = Path("/tmp/banking-agent-uploads")
MB = 1024 * 1024
KINDS = {"png": "image", "jpg": "image", "jpeg": "image", "pdf": "pdf", "mp3": "audio", "m4a": "audio", "wav": "audio"}
MAX_BYTES = {"image": int(3.5 * MB), "pdf": 4 * MB, "audio": 20 * MB}
MAX_AUDIO_SECONDS = 5 * 60
CONTENT_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "pdf": "application/pdf",
                 "mp3": "audio/mpeg", "m4a": "audio/mp4", "wav": "audio/wav"}
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
FILE_ID_RE = re.compile(r"^up_[0-9a-f]{16}$")
CHUNK = 1024 * 1024


class UploadError(ValueError):
    """上傳不合規定。status 給 API 用：400 格式不對、413 太大、404 找不到。"""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


_lock = threading.Lock()
_uploads: dict[str, dict[str, Any]] = {}


def root() -> Path:
    return UPLOAD_ROOT


def _audio_seconds(path: Path, ext: str) -> float | None:
    """盡量讀出音檔長度；讀不到回 None。"""
    try:
        if ext == "wav":
            with wave.open(str(path), "rb") as w:
                return w.getnframes() / float(w.getframerate() or 1)
        if ext == "m4a":
            return _mp4_seconds(path)
    except (wave.Error, OSError, EOFError, struct.error, ZeroDivisionError):
        return None
    return None


def _mp4_seconds(path: Path) -> float | None:
    """讀 MP4／M4A 的 moov/mvhd box 取得長度（只讀 box 標頭，不解碼）。"""
    data = path.read_bytes()

    def boxes(start: int, end: int):
        pos = start
        while pos + 8 <= end:
            size, kind = struct.unpack(">I4s", data[pos:pos + 8])
            header = 8
            if size == 1:
                size = struct.unpack(">Q", data[pos + 8:pos + 16])[0]
                header = 16
            elif size == 0:
                size = end - pos
            if size < header:
                return
            yield kind, pos + header, pos + size
            pos += size

    for kind, body, end in boxes(0, len(data)):
        if kind == b"moov":
            for sub, sbody, _ in boxes(body, end):
                if sub == b"mvhd":
                    version = data[sbody]
                    if version == 1:
                        timescale, duration = struct.unpack(">IQ", data[sbody + 20:sbody + 32])
                    else:
                        timescale, duration = struct.unpack(">II", data[sbody + 12:sbody + 20])
                    return duration / timescale if timescale else None
    return None


def save_upload(stream: BinaryIO, filename: str, session_id: str | None = None,
                content_type: str = "") -> dict[str, Any]:
    """存一個上傳檔；不合規定丟 UploadError（已寫一半的檔案會刪掉）。回傳公開的中繼資料。"""
    name = Path(filename or "").name
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in KINDS:
        raise UploadError(f"不支援的檔案格式「{ext or '無副檔名'}」，只接受 {'、'.join(KINDS)}")
    session = session_id or "nosession"
    if not SESSION_RE.match(session):
        raise UploadError("session_id 格式不對")
    kind = KINDS[ext]
    limit = MAX_BYTES[kind]
    file_id = "up_" + uuid.uuid4().hex[:16]
    folder = root() / session
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{file_id}.{ext}"
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("wb") as out:
            while True:
                chunk = stream.read(CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise UploadError(f"檔案太大：{kind} 上限 {limit / MB:g} MB", 413)
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise UploadError("檔案是空的")
        duration = _audio_seconds(path, ext) if kind == "audio" else None
        if duration is not None and duration > MAX_AUDIO_SECONDS:
            raise UploadError(f"錄音太長：{duration:.0f} 秒，上限 {MAX_AUDIO_SECONDS // 60} 分鐘", 413)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    meta = {"file_id": file_id, "session_id": session, "filename": name, "ext": ext, "kind": kind, "size": size,
            "sha256": digest.hexdigest(), "content_type": CONTENT_TYPES[ext], "duration_seconds": duration,
            "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "path": path}
    with _lock:
        _uploads[file_id] = meta
    return public(meta)


def public(meta: dict[str, Any]) -> dict[str, Any]:
    """給前端與 Agent 看的欄位（不含伺服器路徑）。"""
    out = {k: v for k, v in meta.items() if k != "path"}
    out["url"] = f"/api/uploads/{meta['file_id']}"
    out["notice"] = "請勿上傳真實個資"
    return out


def get_upload(file_id: str) -> dict[str, Any]:
    """找上傳檔（含 path，給工具用）；找不到丟 UploadError(404)。"""
    if not FILE_ID_RE.match(str(file_id or "")):
        raise UploadError(f"找不到上傳檔 {file_id}（file_id 格式應為 up_ 開頭）", 404)
    with _lock:
        meta = _uploads.get(file_id)
    if meta is None or not Path(meta["path"]).is_file():
        raise UploadError(f"找不到上傳檔 {file_id}（可能已重置），請重新上傳", 404)
    return dict(meta)


def list_uploads(session_id: str | None = None) -> list[dict[str, Any]]:
    with _lock:
        return [public(m) for m in _uploads.values() if session_id is None or m["session_id"] == session_id]


def clear_uploads(session_id: str | None = None) -> int:
    """刪掉暫存檔（重置 Demo 或 session 結束時）。session_id=None 刪全部。回傳刪掉幾個檔案。"""
    with _lock:
        targets = [fid for fid, m in _uploads.items() if session_id is None or m["session_id"] == session_id]
        for fid in targets:
            _uploads.pop(fid, None)
    count = 0
    base = root()
    folders = [base] if session_id is None else [base / session_id]
    for folder in folders:
        if folder.is_dir():
            count += sum(1 for p in folder.rglob("*") if p.is_file())
            shutil.rmtree(folder, ignore_errors=True)
    from . import current_cloud
    cloud = current_cloud()
    if cloud is not None:
        cloud.transcribe.forget(None if session_id is None else targets)
    return count
