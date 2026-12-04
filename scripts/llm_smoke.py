"""F-41：Bedrock 冒煙測試。經 LLM 閘道（`app.llm.gateway.get_gateway()`）送兩次最小的請求：

  (a) 不帶工具：「請用一句話自我介紹」
  (b) 帶一個假工具 get_time：「現在幾點」→ 應回 tool_use → 送 tool_result → 拿最後回覆

印出 provider、model、每次耗時、stop_reason。**絕不印出任何憑證**（只印模型 ID 與錯誤訊息；
閘道的 LLMError 本來就不含金鑰）。`LLM_PROVIDER` 不是 bedrock 時說明後結束（exit 0），不會呼叫模型。
共呼叫模型 3 次（a 一次、b 兩次），不重試、不迴圈（節制呼叫）。

用法（repo 根目錄）：backend/.venv/bin/python scripts/llm_smoke.py
  --force：不是 bedrock 也照跑（給 mock 模式檢查腳本本身用）
結束碼：0＝通過或非 bedrock 而略過；1＝有任一步失敗。
"""
from __future__ import annotations

import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from app.cloud.config import load_env_file  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.llm.gateway import get_gateway  # noqa: E402
from app.llm.types import LLMError, ToolSpec  # noqa: E402

SYSTEM = "你是冒煙測試用的助理，用繁體中文簡短回答。"
GET_TIME = ToolSpec(
    name="get_time",
    description="取得現在的時間（台北時間）。使用者問現在幾點時呼叫。",
    input_schema={"type": "object", "properties": {}, "required": []},
)


def _short(text: str, n: int = 80) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n] + "…"


def main(argv: list[str] | None = None, out: Callable[[str], None] = print) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    loaded = load_env_file()
    if loaded:
        out(f"已從 .env 讀取 {len(loaded)} 個欄位（不顯示值）")
    provider = load_settings().llm_provider
    if provider != "bedrock" and "--force" not in argv:
        out(f"LLM_PROVIDER={provider}，不是 bedrock：本腳本只測 Bedrock，不呼叫模型，直接結束。")
        out("要測 Bedrock：.env 設 LLM_PROVIDER=bedrock 與 BEDROCK_MODEL_ID，先跑 scripts/aws_check.py。")
        return 0

    try:
        gw = get_gateway()
    except LLMError as exc:
        out(f"建立 provider 失敗：{exc}")
        return 1
    out(f"provider={gw.provider_name}  model={gw.model}")
    ok = True

    # (a) 不帶工具
    t0 = time.monotonic()
    try:
        r = gw.complete(SYSTEM, [{"role": "user", "content": [{"type": "text", "text": "請用一句話自我介紹"}]}], [])
        out(f"(a) 自我介紹｜{time.monotonic() - t0:.1f}s｜stop_reason={r.stop_reason}｜{_short(r.text)}")
        if not r.text.strip():
            out("(a) 失敗：回覆是空的")
            ok = False
    except LLMError as exc:
        out(f"(a) 失敗｜{time.monotonic() - t0:.1f}s｜{exc}")
        ok = False

    # (b) 帶假工具 get_time
    messages = [{"role": "user", "content": [{"type": "text", "text": "現在幾點？"}]}]
    t0 = time.monotonic()
    try:
        r1 = gw.complete(SYSTEM, messages, [GET_TIME])
        out(f"(b1) 問時間｜{time.monotonic() - t0:.1f}s｜stop_reason={r1.stop_reason}｜"
            f"工具呼叫={[c.name for c in r1.tool_calls]}")
        if not r1.tool_calls:
            out(f"(b) 失敗：模型沒有回 tool_use（回覆：{_short(r1.text)}）")
            ok = False
        else:
            now = datetime.now().strftime("%Y-%m-%d %H:%M")
            results = [{"type": "tool_result", "tool_use_id": c.id, "content": f"台北時間 {now}"}
                       for c in r1.tool_calls]
            messages += [{"role": "assistant", "content": r1.content}, {"role": "user", "content": results}]
            t0 = time.monotonic()
            r2 = gw.complete(SYSTEM, messages, [GET_TIME])
            out(f"(b2) 送 tool_result｜{time.monotonic() - t0:.1f}s｜stop_reason={r2.stop_reason}｜{_short(r2.text)}")
            if not r2.text.strip():
                out("(b) 失敗：最後回覆是空的")
                ok = False
    except LLMError as exc:
        out(f"(b) 失敗｜{time.monotonic() - t0:.1f}s｜{exc}")
        ok = False

    out("結果：通過" if ok else "結果：失敗（見上方；錄影改用 LLM_PROVIDER=mock、CLOUD_MODE=mock）")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
