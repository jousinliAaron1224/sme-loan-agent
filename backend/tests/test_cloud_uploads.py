"""T-HN-037 上傳限制與清除：副檔名白名單、大小上限、只存在暫存資料夾、重置後刪掉、轉完逐字稿後 S3 檔案被刪。"""
from __future__ import annotations

import io
import struct
import wave

import pytest
from cloud_helpers import REPO, StubbedClients, aws_cloud, streaming

from app.cloud import set_cloud
from app.cloud import uploads


@pytest.fixture()
def tmp_uploads(monkeypatch, tmp_path):
    monkeypatch.setenv("CLOUD_MODE", "mock")
    set_cloud(None)
    monkeypatch.setattr(uploads, "UPLOAD_ROOT", tmp_path / "uploads")
    yield tmp_path / "uploads"
    uploads.clear_uploads()
    set_cloud(None)


def _post(client, name, data, sid="sess01"):
    return client.post("/api/uploads", files={"file": (name, data, "application/octet-stream")}, data={"session_id": sid})


def test_T_HN_037_rejects_bad_extension_and_size(client, tmp_uploads):
    for name in ("evil.exe", "notes.txt", "noext", "a.png.sh"):
        resp = _post(client, name, b"x")
        assert resp.status_code == 400, name
    too_big = b"\0" * (int(3.5 * 1024 * 1024) + 1)
    assert _post(client, "statement.png", too_big).status_code == 413
    assert _post(client, "statement.pdf", b"\0" * (4 * 1024 * 1024 + 1)).status_code == 413
    assert _post(client, "ok.jpg", b"\xff\xd8small").status_code == 200
    assert _post(client, "bad session.png", b"x", sid="../../etc").status_code == 400
    # 失敗的上傳不留下半個檔案
    files = [p for p in tmp_uploads.rglob("*") if p.is_file()]
    assert len(files) == 1 and files[0].suffix == ".jpg"


def test_T_HN_037_audio_longer_than_5_minutes_rejected(client, tmp_uploads):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(1)
        w.setframerate(2000)
        w.writeframes(b"\x80" * 2000 * 301)
    resp = _post(client, "long.wav", buf.getvalue())
    assert resp.status_code == 413 and "5 分鐘" in resp.json()["detail"]


def test_T_HN_037_m4a_duration_is_read(tmp_uploads):
    mvhd = struct.pack(">B3xIIII", 0, 0, 0, 1000, 400_000) + b"\0" * 80  # 400 秒
    moov = struct.pack(">I4s", 8 + 8 + len(mvhd), b"moov") + struct.pack(">I4s", 8 + len(mvhd), b"mvhd") + mvhd
    data = struct.pack(">I4s", 16, b"ftyp") + b"M4A \0\0\0\0" + moov
    with pytest.raises(uploads.UploadError, match="太長"):
        uploads.save_upload(io.BytesIO(data), "long.m4a", "s")


def test_T_HN_037_files_only_in_tmp_and_cleared_on_reset(client, tmp_uploads):
    assert not str(uploads.UPLOAD_ROOT).startswith(str(REPO))
    assert REPO not in [*uploads.Path("/tmp/banking-agent-uploads").parents]
    meta = _post(client, "meeting_wang.m4a", b"audio-bytes").json()
    assert set(meta) >= {"file_id", "kind", "size", "sha256", "url"} and "path" not in meta
    stored = uploads.get_upload(meta["file_id"])["path"]
    assert stored.is_file() and tmp_uploads in stored.parents
    got = client.get(f"/api/uploads/{meta['file_id']}")
    assert got.status_code == 200 and got.content == b"audio-bytes"
    assert client.post("/api/reset").status_code == 200
    assert not stored.exists()
    assert client.get(f"/api/uploads/{meta['file_id']}").status_code == 404
    assert client.get("/api/uploads/../../etc/passwd").status_code == 404


def test_T_HN_037_clear_one_session(tmp_uploads):
    a = uploads.save_upload(io.BytesIO(b"a"), "a.mp3", "s1")
    b = uploads.save_upload(io.BytesIO(b"b"), "b.mp3", "s2")
    assert uploads.clear_uploads("s1") == 1
    with pytest.raises(uploads.UploadError):
        uploads.get_upload(a["file_id"])
    assert uploads.get_upload(b["file_id"])["path"].is_file()


TRANSCRIBE_OUTPUT = {"results": {"language_code": "zh-TW", "audio_segments": [
    {"id": 0, "transcript": "王先生您好，我是周理專。", "start_time": "0.5", "end_time": "3.0", "speaker_label": "spk_0"},
    {"id": 1, "transcript": "你好。", "start_time": "3.2", "end_time": "4.0", "speaker_label": "spk_1"},
    {"id": 2, "transcript": "最近想衝高一點報酬。", "start_time": "4.1", "end_time": "7.0", "speaker_label": "spk_1"},
]}}


def test_T_HN_037_transcribe_deletes_s3_objects_and_caches(tmp_path, tmp_uploads):
    clients = StubbedClients()
    cloud = aws_cloud(tmp_path, clients)
    meta = uploads.get_upload(uploads.save_upload(io.BytesIO(b"audio"), "real_meeting.m4a", "s1")["file_id"])
    media_key = f"uploads/s1/{meta['file_id']}.m4a"
    s3 = clients.stub("s3")
    tr = clients.stub("transcribe")
    s3.add_response("put_object", {}, expected_params={"Bucket": "test-bucket", "Key": media_key, "Body": b"audio"})
    from botocore.stub import ANY
    tr.add_response("start_transcription_job", {"TranscriptionJob": {"TranscriptionJobStatus": "IN_PROGRESS"}},
                    expected_params={"TranscriptionJobName": ANY, "LanguageCode": "zh-TW", "MediaFormat": "m4a",
                                     "Media": {"MediaFileUri": f"s3://test-bucket/{media_key}"},
                                     "OutputBucketName": "test-bucket", "OutputKey": ANY,
                                     "Settings": {"ShowSpeakerLabels": True, "MaxSpeakerLabels": 2}})
    tr.add_response("get_transcription_job", {"TranscriptionJob": {"TranscriptionJobStatus": "IN_PROGRESS"}})
    tr.add_response("get_transcription_job", {"TranscriptionJob": {"TranscriptionJobStatus": "COMPLETED"}})
    s3.add_response("get_object", {"Body": streaming(TRANSCRIBE_OUTPUT)})
    s3.add_response("delete_object", {}, expected_params={"Bucket": "test-bucket", "Key": media_key})
    s3.add_response("delete_object", {}, expected_params={"Bucket": "test-bucket", "Key": ANY})
    result = cloud.transcribe.run(meta)
    clients.assert_done()
    assert result["mode"] == "aws" and result["source"] == "aws" and "fallback" not in result
    assert media_key in result["s3_deleted"] and len(result["s3_deleted"]) == 2
    assert result["segments"] == [
        {"speaker": "spk_0", "start": 0.5, "end": 3.0, "text": "王先生您好，我是周理專。"},
        {"speaker": "spk_1", "start": 3.2, "end": 7.0, "text": "你好。最近想衝高一點報酬。"},
    ]
    assert cloud.status.get("transcribe")["light"] == "green"
    # 同一個檔案第二次：直接用 data/cache（這裡是 tmp）裡的結果，不再呼叫 AWS
    again = cloud.transcribe.run(meta)
    assert again["cached"] is True and again["segments"] == result["segments"]
    assert (tmp_path / "cache" / "transcribe" / f"{meta['sha256']}.json").is_file()


def test_T_HN_037_s3_deleted_even_when_job_fails(tmp_path, tmp_uploads):
    clients = StubbedClients()
    cloud = aws_cloud(tmp_path, clients)
    meta = uploads.get_upload(uploads.save_upload(io.BytesIO(b"audio"), "meeting_wang.mp3", "s1")["file_id"])
    s3 = clients.stub("s3")
    s3.add_response("put_object", {})
    tr = clients.stub("transcribe")
    tr.add_response("start_transcription_job", {"TranscriptionJob": {"TranscriptionJobStatus": "IN_PROGRESS"}})
    tr.add_response("get_transcription_job", {"TranscriptionJob": {"TranscriptionJobStatus": "FAILED", "FailureReason": "bad audio"}})
    s3.add_response("delete_object", {})
    s3.add_response("delete_object", {})
    result = cloud.transcribe.run(meta)  # 有 fixture（meeting_wang）→ 示範結果並標出原因
    clients.assert_done()
    assert result["fallback"] == "示範結果（AWS 呼叫失敗）" and "bad audio" in result["error"]
