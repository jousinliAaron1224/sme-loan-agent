"""每個服務一次最便宜的唯讀呼叫，判斷「可用／被擋／未設定／憑證過期」。

狀態列重新檢查（POST /api/cloud/status/refresh）和 scripts/aws_check.py 共用。
回傳的訊息只有服務名稱、狀態與錯誤代碼，**絕不含憑證值**。
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable

from .base import NotConfigured, classify

if TYPE_CHECKING:
    from . import Cloud

STATE_TEXT = {"ok": "可用", "denied": "被擋", "not_configured": "未設定", "expired": "憑證過期", "error": "錯誤"}


def _sts(cloud: "Cloud") -> str:
    cloud.client("sts").get_caller_identity()
    return "憑證有效"


def _bedrock(cloud: "Cloud") -> str:
    # 控制平面的清單呼叫（不是模型呼叫，不花 token）
    cloud.client("bedrock").list_foundation_models(byProvider="Anthropic")
    return "可列出 Claude 模型"


def _s3(cloud: "Cloud") -> str:
    if not cloud.settings.s3_bucket:
        raise NotConfigured("沒有設定 S3_BUCKET（先跑 scripts/aws_setup.py）")
    cloud.client("s3").head_bucket(Bucket=cloud.settings.s3_bucket)
    return "bucket 可存取"


def _transcribe(cloud: "Cloud") -> str:
    cloud.client("transcribe").list_transcription_jobs(MaxResults=1)
    return "可呼叫"


def _guardrails(cloud: "Cloud") -> str:
    if not cloud.settings.guardrail_id:
        raise NotConfigured("沒有設定 BEDROCK_GUARDRAIL_ID（先跑 scripts/aws_setup.py）")
    cloud.client("bedrock").get_guardrail(guardrailIdentifier=cloud.settings.guardrail_id,
                                          guardrailVersion=cloud.settings.guardrail_version or "DRAFT")
    return "Guardrail 存在"


def _comprehend(cloud: "Cloud") -> str:
    # 一個字的情緒分析（最低計費單位，約 0.0003 美元）
    cloud.client("comprehend").detect_sentiment(Text="好", LanguageCode="zh-TW")
    return "可呼叫"


CHECKS: dict[str, tuple[str, Callable[["Cloud"], str]]] = {
    "sts": ("AWS 憑證", _sts),
    "bedrock": ("Bedrock（模型清單）", _bedrock),
    "s3": ("S3", _s3),
    "transcribe": ("Transcribe", _transcribe),
    "guardrails": ("Guardrails", _guardrails),
    "comprehend": ("Comprehend", _comprehend),
}


def check_service(key: str, cloud: "Cloud") -> dict[str, Any]:
    label, fn = CHECKS[key]
    try:
        message = fn(cloud)
        return {"service": key, "label": label, "state": "ok", "state_label": STATE_TEXT["ok"], "message": message}
    except Exception as exc:
        err = classify(exc, label)
        return {"service": key, "label": label, "state": err.state, "state_label": STATE_TEXT.get(err.state, err.state),
                "message": str(err)}
