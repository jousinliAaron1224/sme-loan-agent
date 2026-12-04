"""讀 data/public/ 的三個檔（7.1～7.3）。官網小幫手只能讀這個資料夾（鐵律 32）。"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..config import load_settings
from .types import Feature

FEATURE_FIELDS = ("id", "name", "segment", "summary", "when_to_use", "keywords", "route", "status")
ASSISTANT_NAME = "AI 小幫手"
GREETING = "嗨，我是 AI 小幫手。告訴我你想處理什麼，我幫你找到對的服務。"


def public_dir() -> Path:
    return load_settings().guide_public_dir


def _read(name: str) -> Any:
    return json.loads((public_dir() / name).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def catalog() -> dict:
    return _read("feature_catalog.json")


def features() -> list[Feature]:
    return list(catalog().get("features") or [])


def feature(feature_id: str) -> Feature | None:
    return next((f for f in features() if f["id"] == feature_id), None)


def openers() -> list[dict]:
    return list(catalog().get("openers") or [])


@lru_cache(maxsize=1)
def faq_items() -> list[dict]:
    return list(_read("faq.json").get("items") or [])


@lru_cache(maxsize=1)
def emergency_rules() -> dict:
    raw = _read("emergency_rules.json")
    for r in raw.get("rules") or []:
        r["_re"] = [re.compile(p, re.I) for p in r.get("patterns") or []]
    return raw


def reload() -> None:
    for fn in (catalog, faq_items, emergency_rules):
        fn.cache_clear()
