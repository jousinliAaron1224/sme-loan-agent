"""面談情緒（F-37，P1，Amazon Comprehend）：只算客戶的發言，標出哪幾段明顯負面。

aws：BatchDetectSentiment（LanguageCode=zh-TW，一次最多 25 段）。
mock：有對應的 fixture（kind=sentiment）就照 fixture，沒有就用關鍵字粗估（離線）。
回傳：{"service": "Comprehend", "mode", "items": [{"index", "speaker", "start", "text", "sentiment", "scores"}],
       "negative": [同 items，只有 NEGATIVE]}
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .base import FALLBACK_LABEL, classify
from .fixtures import find_fixture

if TYPE_CHECKING:
    from . import Cloud

SERVICE = "Comprehend"
BATCH = 25
NEGATIVE_WORDS = ("難過", "虧損", "擔心", "害怕", "不安", "後悔", "睡不著", "賠", "失望", "焦慮", "怕")
POSITIVE_WORDS = ("開心", "滿意", "好啊", "謝謝", "放心", "不錯")


def _heuristic(text: str) -> tuple[str, dict[str, float]]:
    neg = sum(text.count(w) for w in NEGATIVE_WORDS)
    pos = sum(text.count(w) for w in POSITIVE_WORDS)
    if neg > pos:
        return "NEGATIVE", {"Positive": 0.05, "Negative": 0.85, "Neutral": 0.08, "Mixed": 0.02}
    if pos > neg:
        return "POSITIVE", {"Positive": 0.8, "Negative": 0.05, "Neutral": 0.13, "Mixed": 0.02}
    return "NEUTRAL", {"Positive": 0.1, "Negative": 0.1, "Neutral": 0.78, "Mixed": 0.02}


def _items(segments: list[dict[str, Any]], speaker: str | None) -> list[dict[str, Any]]:
    return [{"index": i, "speaker": s["speaker"], "start": s.get("start", 0), "text": s["text"]}
            for i, s in enumerate(segments) if speaker is None or s["speaker"] == speaker]


def _result(mode: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    return {"service": SERVICE, "mode": mode, "items": items,
            "negative": [i for i in items if i.get("sentiment") == "NEGATIVE"]}


class MockSentiment:
    def __init__(self, cloud: "Cloud"):
        self._cloud = cloud

    def detect(self, segments: list[dict[str, Any]], speaker: str | None = None,
               fixture_key: str = "") -> dict[str, Any]:
        items = _items(segments, speaker)
        fx = find_fixture(self._cloud.settings.fixtures_dir, "sentiment", filename=fixture_key) if fixture_key else None
        by_index = {r["index"]: r for r in ((fx or {}).get("result") or {}).get("items", [])}
        for item in items:
            if item["index"] in by_index:
                item["sentiment"] = by_index[item["index"]]["sentiment"]
                item["scores"] = by_index[item["index"]].get("scores", {})
            else:
                item["sentiment"], item["scores"] = _heuristic(item["text"])
        return _result("mock", items)


class AwsSentiment:
    def __init__(self, cloud: "Cloud"):
        self._cloud = cloud

    def detect(self, segments: list[dict[str, Any]], speaker: str | None = None,
               fixture_key: str = "") -> dict[str, Any]:
        items = _items(segments, speaker)
        client = self._cloud.client("comprehend")
        try:
            for start in range(0, len(items), BATCH):
                chunk = items[start:start + BATCH]
                resp = client.batch_detect_sentiment(TextList=[i["text"][:4500] for i in chunk], LanguageCode="zh-TW")
                for r in resp.get("ResultList", []):
                    item = chunk[r["Index"]]
                    item["sentiment"] = r.get("Sentiment")
                    item["scores"] = r.get("SentimentScore", {})
                for e in resp.get("ErrorList", []):
                    chunk[e["Index"]]["sentiment"] = "UNKNOWN"
        except Exception as exc:
            raise classify(exc, SERVICE) from exc
        return _result("aws", items)


class SentimentService:
    def __init__(self, cloud: "Cloud"):
        self._cloud = cloud

    @property
    def mode(self) -> str:
        return self._cloud.mode("comprehend")

    def detect(self, segments: list[dict[str, Any]], speaker: str | None = None, fixture_key: str = "") -> dict[str, Any]:
        if self.mode == "mock":
            return MockSentiment(self._cloud).detect(segments, speaker, fixture_key)
        try:
            result = AwsSentiment(self._cloud).detect(segments, speaker, fixture_key)
        except Exception as exc:
            err = self._cloud.fail("comprehend", exc)
            result = MockSentiment(self._cloud).detect(segments, speaker, fixture_key)
            result.update({"mode": "aws", "fallback": FALLBACK_LABEL, "error": str(err), "error_state": err.state})
            return result
        self._cloud.status.mark_ok("comprehend")
        return result
