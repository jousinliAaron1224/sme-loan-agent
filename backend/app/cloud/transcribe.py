"""面談錄音轉逐字稿（F-32，Amazon Transcribe 批次）。

aws 流程：上傳 S3 `uploads/<session>/<file_id>.<副檔名>` → StartTranscriptionJob（zh-TW、講者分離、最多 2 人、
輸出到同一個 bucket）→ 每 2 秒輪詢，最多 5 分鐘（工程預設）→ 讀結果 JSON → 組成段落 → 刪掉 S3 上的音檔與結果。
同一個檔案（sha256）的 aws 結果快取在 `data/cache/transcribe/<sha256>.json`（不進 git），第二次直接用。
mock：回 `data/demo/fixtures/` 的示範逐字稿（kind=transcript）。

回傳的段落格式：[{"speaker": "spk_0", "start": 秒, "end": 秒, "text": "..."}]
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from .base import FALLBACK_LABEL, CloudError, NotConfigured, classify
from .fixtures import find_fixture

if TYPE_CHECKING:
    from . import Cloud

SERVICE = "Transcribe"
POLL_SECONDS = 2        # 工程預設
MAX_WAIT_SECONDS = 300  # 工程預設：5 分鐘
MEDIA_FORMATS = {"mp3": "mp3", "m4a": "m4a", "wav": "wav"}


def parse_transcript(data: dict[str, Any], language: str = "zh-TW") -> list[dict[str, Any]]:
    """把 Transcribe 的結果 JSON 轉成「講者／開始時間／文字」段落；同一個講者連續講的併成一段。"""
    results = data.get("results") or {}
    joiner = "" if language.lower().startswith(("zh", "ja", "ko")) else " "
    raw: list[dict[str, Any]] = []
    audio_segments = results.get("audio_segments") or []
    if audio_segments:
        for seg in audio_segments:
            text = str(seg.get("transcript") or "").strip()
            if text:
                raw.append({"speaker": seg.get("speaker_label") or "spk_0", "start": float(seg.get("start_time") or 0),
                            "end": float(seg.get("end_time") or seg.get("start_time") or 0), "text": text})
    else:
        current: dict[str, Any] | None = None
        for item in results.get("items") or []:
            content = ((item.get("alternatives") or [{}])[0]).get("content", "")
            if item.get("type") == "punctuation":
                if current is not None:
                    current["text"] += content
                continue
            speaker = item.get("speaker_label") or "spk_0"
            if current is None or speaker != current["speaker"]:
                current = {"speaker": speaker, "start": float(item.get("start_time") or 0),
                           "end": float(item.get("end_time") or 0), "text": content}
                raw.append(current)
            else:
                current["text"] += (joiner if current["text"] else "") + content
                current["end"] = float(item.get("end_time") or current["end"])
        if not raw:
            transcripts = results.get("transcripts") or []
            text = "".join(t.get("transcript", "") for t in transcripts).strip()
            if text:
                raw.append({"speaker": "spk_0", "start": 0.0, "end": 0.0, "text": text})
    merged: list[dict[str, Any]] = []
    for seg in raw:
        if merged and merged[-1]["speaker"] == seg["speaker"]:
            merged[-1]["text"] += joiner + seg["text"]
            merged[-1]["end"] = seg["end"]
        else:
            merged.append(dict(seg))
    for seg in merged:
        seg["start"], seg["end"] = round(seg["start"], 2), round(seg["end"], 2)
    return merged


def _speakers(segments: list[dict[str, Any]]) -> list[str]:
    return sorted({s["speaker"] for s in segments})


def _base_result(upload: dict[str, Any], mode: str, segments: list[dict[str, Any]], language: str) -> dict[str, Any]:
    return {
        "service": SERVICE, "mode": mode, "file_id": upload.get("file_id"), "filename": upload.get("filename"),
        "language": language, "segments": segments, "speakers": _speakers(segments),
        "duration_seconds": max((s.get("end") or s.get("start") or 0) for s in segments) if segments else 0,
        "cached": False,
    }


class AwsTranscribe:
    def __init__(self, cloud: "Cloud"):
        self._cloud = cloud

    def transcribe(self, upload: dict[str, Any]) -> dict[str, Any]:
        settings = self._cloud.settings
        bucket = settings.s3_bucket
        if not bucket:
            raise NotConfigured("Transcribe：沒有設定 S3_BUCKET（音檔要先放 S3），請先跑 scripts/aws_setup.py", SERVICE)
        ext = str(upload.get("ext") or "").lower()
        if ext not in MEDIA_FORMATS:
            raise CloudError(f"Transcribe：不支援的音檔格式 {ext}", SERVICE)
        session = upload.get("session_id") or "nosession"
        file_id = upload["file_id"]
        job = f"bah-{file_id}-{uuid.uuid4().hex[:6]}"
        media_key = f"uploads/{session}/{file_id}.{ext}"
        out_key = f"transcripts/{session}/{job}.json"
        storage = self._cloud.storage
        client = self._cloud.client("transcribe")
        started = time.monotonic()
        deleted: list[str] = []
        storage.upload(upload["path"], media_key)
        try:
            try:
                client.start_transcription_job(
                    TranscriptionJobName=job,
                    LanguageCode=settings.transcribe_language,
                    MediaFormat=MEDIA_FORMATS[ext],
                    Media={"MediaFileUri": f"s3://{bucket}/{media_key}"},
                    OutputBucketName=bucket,
                    OutputKey=out_key,
                    Settings={"ShowSpeakerLabels": True, "MaxSpeakerLabels": 2},
                )
                polls = 0
                while True:
                    job_info = client.get_transcription_job(TranscriptionJobName=job)["TranscriptionJob"]
                    status = job_info.get("TranscriptionJobStatus")
                    if status == "COMPLETED":
                        break
                    if status == "FAILED":
                        raise CloudError(f"Transcribe：轉寫失敗：{job_info.get('FailureReason', '未知原因')}", SERVICE)
                    if polls * POLL_SECONDS >= MAX_WAIT_SECONDS:
                        raise CloudError(f"Transcribe：超過 {MAX_WAIT_SECONDS // 60} 分鐘還沒轉完", SERVICE)
                    self._cloud.sleep(POLL_SECONDS)
                    polls += 1
            except CloudError:
                raise
            except Exception as exc:
                raise classify(exc, SERVICE) from exc
            data = storage.read_json(out_key)
        finally:
            # 不管成功失敗都刪掉 S3 上的音檔與結果（bucket 另有 1 天生命週期兜底）
            for key in (media_key, out_key):
                try:
                    storage.delete(key)
                    deleted.append(key)
                except CloudError:
                    pass
        segments = parse_transcript(data, settings.transcribe_language)
        result = _base_result(upload, "aws", segments, settings.transcribe_language)
        result.update({"source": "aws", "job_name": job, "elapsed_seconds": round(time.monotonic() - started, 1),
                       "s3_deleted": deleted})
        return result


class MockTranscribe:
    def __init__(self, cloud: "Cloud"):
        self._cloud = cloud

    def transcribe(self, upload: dict[str, Any]) -> dict[str, Any]:
        fx = find_fixture(self._cloud.settings.fixtures_dir, "transcript", upload.get("sha256", ""),
                          upload.get("filename", ""), allow_default=True)
        if fx is None:
            raise CloudError("Transcribe（示範模式）：找不到示範逐字稿（data/demo/fixtures/）", SERVICE)
        return from_fixture(fx, upload, "mock")


def from_fixture(fx: dict[str, Any], upload: dict[str, Any], mode: str) -> dict[str, Any]:
    res = fx.get("result") or {}
    language = res.get("language", "zh-TW")
    result = _base_result(upload, mode, [dict(s) for s in res.get("segments", [])], language)
    result.update({"source": "fixture", "fixture": fx.get("_file"), "elapsed_seconds": 0})
    return result


class TranscribeService:
    """依模式選 adapter；aws 失敗時處理快取、fixture 備援與狀態列。"""

    def __init__(self, cloud: "Cloud"):
        self._cloud = cloud
        self._memo: dict[str, dict[str, Any]] = {}  # file_id → 這次執行期間的結果（summarize_meeting 直接拿）
        self._lock = threading.Lock()

    @property
    def mode(self) -> str:
        return self._cloud.mode("transcribe")

    def _cache_path(self, sha256: str):
        return self._cloud.settings.cache_dir / "transcribe" / f"{sha256}.json"

    def _read_cache(self, upload: dict[str, Any]) -> dict[str, Any] | None:
        sha = upload.get("sha256")
        if not sha:
            return None
        path = self._cache_path(sha)
        if not path.is_file():
            return None
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        result = _base_result(upload, "aws", cached.get("segments", []), cached.get("language", "zh-TW"))
        result.update({"source": "cache", "cached": True, "cached_at": cached.get("created_at"), "elapsed_seconds": 0})
        return result

    def _write_cache(self, upload: dict[str, Any], result: dict[str, Any]) -> None:
        sha = upload.get("sha256")
        if not sha:
            return
        path = self._cache_path(sha)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"sha256": sha, "language": result["language"], "segments": result["segments"],
                                        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
                                       ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass  # 快取寫不進去不影響這次結果

    def run(self, upload: dict[str, Any]) -> dict[str, Any]:
        if self.mode == "mock":
            result = MockTranscribe(self._cloud).transcribe(upload)
        else:
            result = self._read_cache(upload)
            if result is None:
                try:
                    result = AwsTranscribe(self._cloud).transcribe(upload)
                except Exception as exc:
                    key = "s3" if isinstance(exc, CloudError) and exc.service == "S3" else "transcribe"
                    err = self._cloud.fail(key, exc)
                    if key == "s3":  # S3 壞掉時 Transcribe 也用不了，兩個燈都標紅
                        self._cloud.status.mark_error("transcribe", err)
                    fx = find_fixture(self._cloud.settings.fixtures_dir, "transcript", upload.get("sha256", ""),
                                      upload.get("filename", ""), allow_default=False)
                    if fx is None:
                        raise err
                    result = from_fixture(fx, upload, "aws")
                    result.update({"fallback": FALLBACK_LABEL, "error": str(err), "error_state": err.state})
                else:
                    self._cloud.status.mark_ok("transcribe")
                    self._cloud.status.mark_ok("s3")
                    self._write_cache(upload, result)
        with self._lock:
            if upload.get("file_id"):
                self._memo[upload["file_id"]] = result
        return result

    def result_for(self, file_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._memo.get(file_id)

    def forget(self, file_ids: list[str] | None = None) -> None:
        with self._lock:
            if file_ids is None:
                self._memo.clear()
            else:
                for fid in file_ids:
                    self._memo.pop(fid, None)
