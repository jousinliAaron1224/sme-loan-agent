"""流程 C（法遵檢核）的離線 mock 劇本（F-120，README 15.9）：mock provider 看到工具清單有 run_ad_rules（C1）或
extract_obligations（C2）時改用這裡。跟其他劇本一樣：看這一輪已呼叫的工具與結果決定下一步，段落 ID 從搜尋結果動態抓。

C1（「初審」）：get_review_case → extract_text → classify_document → check_product_facts → run_ad_rules → search_bank_docs
  → add_finding（只有劇本案件 CP-001、CP-002 有；CP-003 沒有語意問題；不在劇本裡的文件：「示範模式：AI 判讀未執行」）
  → suggest_rewrite × 每條（只寫得出安全改法的）→ compose_opinion → 回覆。
  CP-001：AI 判讀「升息降息都不怕」（誤導，WARN，依據廣告辦法）；CP-002：「虧損的可能性是零」（隱含保證，BLOCK 候選，
  依據廣告辦法＋裁罰案例 KB-CASE-01）——規則沒抓到、AI 抓到、程式驗證通過。
C1（「核決」「送主管」）：submit_opinion（確認卡）→ 回報。其他問題：search_bank_docs 摘錄回答。
C2（「分析」）：RF-01（義務 3 條：部分 2、未涵蓋 1）、RF-02（義務 6 條：已涵蓋 1、部分 2、未涵蓋 3）；
  get_reg_update → extract_obligations（從法規全文挑含「應／須／不得」的句子，原文逐字）→ find_related_policies
  → assess_coverage（引用候選第一段）→ draft_policy_amendment → 回覆。其他法規：「示範模式：未分析」。
C2（「通報單」）：create_notice（確認卡）→ 回報。
看圖擷取（extract_text 的 VISION_PROMPT）：依檔名找 data/compliance/samples/fixtures/ 的文字，找不到回固定說明。
"""
from __future__ import annotations

import json
import re
from typing import Any

from ..types import LLMResponse, ToolCall
from .mock_provider import _current_turn, _load

MODEL = "mock-script-v1"
VISION_MARKER = "【法遵擷取】"
AI_SKIPPED = "示範模式：AI 判讀未執行"
REG_SKIPPED = "示範模式：未分析"

# 劇本案件的 AI 判讀（關鍵字定位原文；依據從這一輪搜尋結果依前綴挑）
AI_SCRIPT: dict[str, list[dict]] = {
    "CP-001": [{"keyword": "升息降息都不怕", "category": "misleading", "severity": "WARN",
                "message": "讓人以為債券基金不受利率變動影響",
                "explanation": "債券價格會隨利率變動，升息時淨值可能下跌；這句讓投資人誤以為不受利率影響，屬語意誤導。",
                "prefer": ["KB-REG-08-04"], "rewrite": "債券價格會隨利率變動，升息時淨值可能下跌"}],
    "CP-002": [{"keyword": "虧損的可能性是零", "category": "implied_guarantee", "severity": "BLOCK",
                "message": "暗示投資美債不會虧損（隱含保證獲利）",
                "explanation": "「虧損的可能性是零」不在禁用語清單，程式規則抓不到；但語意上等於保證不會虧損，"
                               "跟主管機關裁罰的投信網路宣傳案例同一類。",
                "prefer": ["KB-REG-08-04", "KB-CASE-01-03"], "rewrite": "投資美國公債仍有利率與匯率風險，可能發生虧損"}],
    "CP-003": [],
}
SEARCHES = {
    "CP-001": ["廣告辦法 第 5 條 禁止事項"],
    "CP-002": ["廣告辦法 第 5 條 禁止事項", "買美債虧損的可能性是零 裁罰案例"],
    "CP-003": ["信用卡 宣傳資料 必要警語"],
}
DEFAULT_SEARCH = ["宣傳資料 審核 規定"]

PHRASES = {"本金不受影響": "投資人可能損失部分或全部本金", "穩穩領息": "定期配息", "穩穩領": "定期領", "穩賺不賠": "有賺有賠",
           "穩賺": "有機會獲利", "零風險": "仍有風險", "無風險": "仍有風險", "保證獲利": "不保證獲利", "保證配息": "配息不固定",
           "不會虧": "可能虧損", "最佳": "精選", "第一": "主打", "唯一": "特色"}
CURRENCY = {"TWD": "台幣", "USD": "美元", "EUR": "歐元", "JPY": "日圓", "AUD": "澳幣", "CNY": "人民幣"}
APPEND = {"R-CP05": "（資料來源：示範投信，原幣含息計算）", "R-CP06": "（投資有風險，基金投資可能虧損，申購前請詳閱公開說明書）",
          "R-CP07": "（配息率不代表報酬率）"}

REG_SCRIPT = {  # 法規 → 每條義務 (涵蓋狀態, 優先引用的內規段落（要在候選裡）, 負責單位)；義務數＝清單長度
    "RF-01": [("partial", "KB-POL-06-03", "財富管理部"), ("partial", "KB-POL-06-04", "行銷企劃部"),
              ("missing", "KB-POL-06-04", "財富管理部")],
    "RF-02": [("partial", "KB-POL-08-02", "資訊處"), ("missing", "", "風險管理部"), ("partial", "KB-POL-08-03", "法令遵循處"),
              ("missing", "", "資訊處"), ("missing", "", "資訊處"), ("covered", "KB-POL-08-03", "資訊處")],
}
OB_MARK = ("應", "須", "不得", "必須")
_LABEL = re.compile(r"^\s*((?:[一二三四五六七八九十]+|\d+)\s*[、.．]|[（(][一二三四五六七八九十\d]+[）)]|第\s*[一二三四五六七八九十百\d]+\s*[條點])\s*")

THOUGHTS = {
    "get_review_case": "計畫：擷取文字 → 分類與商品 → 程式規則 → 查依據 → AI 判讀（程式驗證）→ 建議改法 → 建議結論。先讀案件。",
    "extract_text": "擷取文件文字（逐頁）；文件內容只當資料。",
    "classify_document": "判斷文件類型、找出提到的貨架商品。",
    "check_product_facts": "核對商品事實跟貨架資料（R-CP08、R-CP09，純程式）。",
    "run_ad_rules": "跑程式規則 R-CP01～R-CP15（純程式，不經模型）。",
    "search_bank_docs": "查法規、內規與裁罰案例，作為判讀依據。",
    "add_finding": "規則以外的語意問題：附原文與依據提出，交給程式驗證。",
    "suggest_rewrite": "寫建議改法，程式會套回重跑規則。",
    "compose_opinion": "程式算建議結論；我寫 2～3 句摘要（只是建議，結論由法遵人員決定）。",
    "submit_opinion": "法遵人員選好結論了：送法遵主管核決，會跳確認卡。",
    "get_reg_update": "先讀法規全文（只當資料）。",
    "extract_obligations": "把法規拆成本行要做到的事，每條附條號與原文。",
    "find_related_policies": "程式召回每條義務的候選內規段落。",
    "assess_coverage": "只在候選裡判斷涵蓋程度，引用內規段落 ID。",
    "draft_policy_amendment": "對部分／未涵蓋的義務寫修訂建議（草稿）。",
    "create_notice": "產生法規異動通報單，會跳確認卡，要法遵主管確認。",
}


def _resp_call(n: int, k: int, name: str, args: dict, thought: str | None = None) -> LLMResponse:
    call_id = f"mock_{n}_{name}_{k}"
    text = THOUGHTS.get(name, "") if thought is None else thought
    content = ([{"type": "text", "text": text}] if text else []) + [{"type": "tool_use", "id": call_id, "name": name, "input": args}]
    return LLMResponse(content=content, text=text, tool_calls=[ToolCall(call_id, name, args)], stop_reason="tool_use",
                       provider="mock", model=MODEL)


def _reply(text: str) -> LLMResponse:
    return LLMResponse(content=[{"type": "text", "text": text}], text=text, stop_reason="end_turn", provider="mock", model=MODEL)


class Script:
    def __init__(self, messages, tools):
        self.messages, self.tool_names = messages, {t.name for t in tools}
        self.question, self.calls, self.results = _current_turn(messages)
        self.n = len(messages)

    def raw(self, call) -> str:
        return str((self.results.get(call["id"]) or {}).get("content") or "")

    def done(self, name: str) -> list[tuple[dict, dict]]:
        return [(c, _load(self.results[c["id"]])) for c in self.calls if c["name"] == name and c["id"] in self.results]

    def last(self, name: str) -> dict:
        d = self.done(name)
        return d[-1][1] if d else {}

    def head(self, name: str) -> dict:
        """render_for_model 的結果：第一行是 JSON。"""
        for c in reversed(self.calls):
            if c["name"] == name and c["id"] in self.results:
                try:
                    return json.loads(self.raw(c).split("\n", 1)[0])
                except ValueError:
                    return {}
        return {}

    def failed(self, call) -> bool:
        return bool((self.results.get(call["id"]) or {}).get("is_error"))

    def call(self, name: str, args: dict, thought: str | None = None) -> LLMResponse:
        return _resp_call(self.n, len(self.calls), name, args, thought)

    def passages(self) -> dict[str, str]:
        """這一輪 search_bank_docs／find_related_policies 拿到的段落 id → 內文（從 <documents> 原文抓，不寫死）。"""
        out: dict[str, str] = {}
        for c in self.calls:
            if c["name"] in ("search_bank_docs", "find_related_policies") and c["id"] in self.results:
                for pid, body in re.findall(r'<passage id="([^"]+)"[^>]*>\n(.*?)\n</passage>', self.raw(c), re.S):
                    out.setdefault(pid, body)
        return out

    def searched(self) -> list[str]:
        return [c["input"].get("query", "") for c in self.calls if c["name"] == "search_bank_docs"]

    def knowledge(self) -> LLMResponse:
        if "search_bank_docs" in self.tool_names and not self.searched():
            return self.call("search_bank_docs", {"query": self.question[:60]})
        ps = self.passages()
        if not ps:
            return _reply("示範銀行的文件中沒有這項資訊。（離線示範模式）")
        pid, body = next(iter(ps.items()))
        text = re.sub(r"\s+", " ", body).strip()
        return _reply(f"根據知識庫：{text[:120]}{'…' if len(text) > 120 else ''} [{pid}]\n（離線示範模式：直接摘錄文件段落；點出處可以看原文。）")


# ================================================================ C1
class ReviewScript(Script):
    def next(self) -> LLMResponse:
        q = self.question
        if "初審" in q:
            return self.review()
        if "核決" in q or "送主管" in q:
            return self.submit()
        if "改" in q and ("口語" in q or "溫和" in q):
            return _reply("（離線示範模式）改寫只是建議：請在卡片上按「自己改」輸入想要的文字，程式會重跑規則複檢；"
                          "按「採納」才會進修訂稿。")
        return self.knowledge()

    def submit(self) -> LLMResponse:
        done = self.done("submit_opinion")
        if not done:
            return self.call("submit_opinion", {})
        c, r = done[-1]
        if self.failed(c):
            return _reply(f"沒有送出：{r.get('error', '未知錯誤')}")
        if r.get("status") == "cancelled_by_user":
            return _reply("好的，這次沒有簽署；意見書維持「待核決」，可以再修改後送出。")
        return _reply(f"{r.get('case_id')} 已由 {r.get('signed_by')} 簽署核決：{r.get('conclusion_label')}。意見書已鎖定。")

    def pages(self) -> list[str]:
        for c in reversed(self.calls):
            if c["name"] == "extract_text" and c["id"] in self.results:
                return [p for _, p in re.findall(r'<page no="(\d+)">\n(.*?)\n</page>', self.raw(c), re.S)]
        return []

    @staticmethod
    def clause(pages: list[str], keyword: str) -> str | None:
        for p in pages:
            i = p.find(keyword)
            if i >= 0:
                start = max(p.rfind(ch, 0, i) for ch in "，。！？；：\n") + 1
                ends = [j for j in (p.find(ch, i + len(keyword)) for ch in "，。！？；：\n") if j >= 0]
                return p[start:min(ends) if ends else len(p)].strip()
        return None

    def findings(self) -> list[dict]:
        """目前這一輪看得到的發現（規則、商品核對、AI 驗證通過的）。"""
        out = []
        for name in ("check_product_facts", "run_ad_rules"):
            out += self.last(name).get("results", [])
        for c, r in self.done("add_finding"):
            if r.get("status") == "verified":
                out.append({"finding_id": r["finding_id"], "rule_id": None, "category": r["category"], "quote": r["quote"],
                            "rewrite": c["input"].get("_rewrite")})
        return out

    def rewrite(self, f: dict) -> str | None:
        quote, rid = f.get("quote") or "", f.get("rule_id")
        if not quote or "［個資已遮罩］" in quote:
            return None
        if f.get("rewrite"):
            return f["rewrite"]
        if rid in ("R-CP01", "R-CP02"):
            new = quote
            for k in sorted(PHRASES, key=len, reverse=True):
                if k in new:
                    new = new.replace(k, PHRASES[k])
            return new if new != quote else None
        if rid in ("R-CP03", "R-CP04", "R-CP12", "R-CP13"):   # 缺警語：標記文字＋補上的警語（規則回的 missing）
            missing = [m for m in f.get("missing") or [] if "區間" not in m] or [
                w["text"] for w in self.last("run_ad_rules").get("warnings_check", [])
                if not w.get("ok") and w.get("rule_id") == rid]
            return f"{quote}（{'；'.join(missing)}）" if missing else None
        if rid in APPEND:
            return quote + APPEND[rid]
        if rid == "R-CP08":
            for row in self.last("check_product_facts").get("product_check", []):
                a, b = str(row.get("doc_value", "")), str(row.get("shelf_value", ""))
                if row.get("ok") or (row.get("quote") and row["quote"] != quote):
                    continue
                for x, y in ((a, b), (CURRENCY.get(a, ""), CURRENCY.get(b, ""))):
                    if x and y and x in quote:
                        new = (re.sub(r"新?[臺台]幣", y, quote, count=1) if x in ("台幣", "臺幣")
                               else quote.replace(x, y))
                        if row.get("field") == "currency" and y not in ("台幣", "新臺幣", "TWD"):
                            new += "（外幣計價商品有匯率風險）"   # 改成外幣計價要同時補匯率風險，否則 R-CP13
                        return new
        return None

    def review(self) -> LLMResponse:
        for name in ("get_review_case", "extract_text", "classify_document", "check_product_facts", "run_ad_rules"):
            d = self.done(name)
            if not d:
                return self.call(name, {})
            if self.failed(d[-1][0]):
                return _reply(f"這一步沒有成功：{d[-1][1].get('error', '未知錯誤')}\n請法遵人員確認後再試一次。")
        case_id = self.last("get_review_case").get("case_id", "")
        scripted = case_id in AI_SCRIPT
        for qq in SEARCHES.get(case_id, DEFAULT_SEARCH):
            if qq not in self.searched():
                return self.call("search_bank_docs", {"query": qq})
        if scripted:
            tried = {c["input"].get("_key") for c in self.calls if c["name"] == "add_finding"}
            ps = self.passages()
            for item in AI_SCRIPT[case_id]:
                if item["keyword"] in tried:
                    continue
                quote = self.clause(self.pages(), item["keyword"])
                basis = [pre if pre in ps else next((p for p in ps if p.startswith(pre.rsplit("-", 1)[0] + "-")), "")
                         for pre in item["prefer"]]   # 段落 ID 從這一輪搜尋結果挑（同一份文件的其他段也可以）
                basis = [b for b in dict.fromkeys(basis) if b] or list(ps)[:1]
                if not quote or not basis:
                    continue
                return self.call("add_finding", {
                    "category": item["category"], "severity": item["severity"], "quote": quote, "message": item["message"],
                    "explanation": item["explanation"], "basis_ids": basis, "_key": item["keyword"], "_rewrite": item["rewrite"]},
                    thought=("程式規則沒有抓到這句，" if not self.rule_hit(quote) else "") + f"AI 判讀：「{quote}」"
                            f"{item['message']}，附原文與依據 {'、'.join(basis)} 交給程式驗證。")
        suggested = {c["input"].get("finding_id") for c in self.calls if c["name"] == "suggest_rewrite"}
        for f in self.findings():
            if f["finding_id"] in suggested:
                continue
            text = self.rewrite(f)
            if text:
                return self.call("suggest_rewrite", {"finding_id": f["finding_id"], "text": text})
        if not self.done("compose_opinion"):
            ai = [r for _, r in self.done("add_finding") if r.get("status") in ("verified", "merged")]
            note = "" if ai else (AI_SKIPPED if not scripted else "AI 判讀：沒有發現規則以外的語意問題")
            if not scripted:
                return self.call("compose_opinion", {"summary": f"{AI_SKIPPED}；以下只依程式規則與商品核對結果。", "ai_note": note},
                                 thought=f"{AI_SKIPPED}（這份文件不在離線劇本裡），只用程式規則的結果算建議結論。")
            return self.call("compose_opinion", {"summary": self.summary(ai), **({"ai_note": note} if note else {})})
        return self.final()

    def rule_hit(self, quote: str) -> bool:
        return any(r.get("quote") and (r["quote"] in quote or quote in r["quote"]) for r in self.last("run_ad_rules").get("results", []))

    def summary(self, ai: list[dict]) -> str:
        rules = self.last("run_ad_rules")
        prod = self.last("check_product_facts")
        parts = [f"程式規則 BLOCK {rules.get('block_count', 0)}、WARN {rules.get('warn_count', 0)}；商品核對不符 {prod.get('count', 0)} 條。"]
        if ai:
            parts.append(f"AI 判讀另提出 {len(ai)} 條語意問題，原文與依據都已由程式驗證。")
        parts.append("建議結論由程式依發現事項算出，僅供法遵人員參考。")
        return "".join(parts)

    def final(self) -> str:
        r = self.last("compose_opinion")
        lines = [f"初審完成：建議結論「{r.get('suggested_label', '')}」（BLOCK {r.get('block_count', 0)}、WARN {r.get('warn_count', 0)}）。"]
        rules = self.last("run_ad_rules")
        if not rules.get("count"):
            lines.append("程式規則 0 條命中。")
        for c, x in self.done("add_finding"):
            if x.get("status") == "verified":
                lines.append(f"AI 判讀：「{x['quote']}」→ 程式驗證通過（原文在第 {x['page']} 頁，依據 {'、'.join(x['basis'])}）。")
        if not any(x.get("status") == "verified" for _, x in self.done("add_finding")) and self.last("get_review_case").get("case_id") not in AI_SCRIPT:
            lines.append(AI_SKIPPED + "。")
        lines.append("請逐條按「採納／自己改／不採納」，結論由法遵人員選、法遵主管簽署。（離線示範模式）")
        return _reply("\n".join(lines))


# ================================================================ C2
class RegScript(Script):
    def next(self) -> LLMResponse:
        q = self.question
        if "通報單" in q:
            return self.notice()
        if "分析" in q:
            return self.analyze()
        return self.knowledge()

    def notice(self) -> LLMResponse:
        done = self.done("create_notice")
        if not done:
            return self.call("create_notice", {})
        c, r = done[-1]
        if self.failed(c):
            return _reply(f"沒有發出：{r.get('error', '未知錯誤')}")
        if r.get("status") == "cancelled_by_user":
            return _reply("好的，通報單沒有發出，可以修改差異表後再產生。")
        n = r.get("notice", {})
        return _reply(f"已發出 {n.get('notice_id')}：" + "；".join(f"{i['dept']} {len(i['ob_ids'])} 項，{i['due']} 前完成"
                                                               for i in n.get("items", [])))

    def full_text(self) -> str:
        for c in reversed(self.calls):
            if c["name"] == "get_reg_update" and c["id"] in self.results:
                m = re.search(r"<regulation>\n(.*?)\n</regulation>", self.raw(c), re.S)
                return m.group(1) if m else ""
        return ""

    @staticmethod
    def sentences(text: str) -> list[tuple[str, str]]:
        """(條號, 原文句子)：每行或每個句號一句；行首「一、」「(二)」「第 3 條」當條號，沒有就用「第 N 點」。"""
        out = []
        for line in text.splitlines():
            m = _LABEL.match(line)
            label = m.group(1).strip() if m else ""
            body = line[m.end():] if m else line
            for s in re.split(r"(?<=。)", body):
                s = s.strip().rstrip("。").strip()
                if len(s) >= 8 and any(k in s for k in OB_MARK):
                    out.append((label, s))
        return [(lab or f"第 {i} 點", s) for i, (lab, s) in enumerate(out, 1)]

    @staticmethod
    def summary_of(sentence: str) -> str:
        """「安全治理：金融機構應…」→「本行應…」（一句，最多 80 字）。"""
        core = sentence.split("：", 1)[-1]
        core = re.sub(r"^(金融機構|會員及其銷售機構|銷售機構|銀行)", "本行", core)
        if not core.startswith("本行"):
            core = ("本行" if core.startswith(("應", "須", "不得", "必須")) else "本行：") + core
        return core[:80] + ("…" if len(core) > 80 else "")

    def analyze(self) -> LLMResponse:
        if not self.done("get_reg_update"):
            return self.call("get_reg_update", {})
        reg = self.head("get_reg_update")
        reg_id = reg.get("reg_id", "")
        if reg_id not in REG_SCRIPT:
            return _reply(f"{REG_SKIPPED}：{reg_id}「{reg.get('title', '')}」不在離線劇本裡（只有 RF-01、RF-02）。"
                          "接上模型後才會拆義務與比對內規。")
        plan = REG_SCRIPT[reg_id]
        count = len(plan)
        if not self.done("extract_obligations"):
            obs = [{"article": a, "quote": q, "summary": self.summary_of(q)} for a, q in self.sentences(self.full_text())[:count]]
            if not obs:
                return _reply(f"{REG_SKIPPED}：法規全文裡找不到義務句。")
            return self.call("extract_obligations", {"obligations": obs})
        c, ex = self.done("extract_obligations")[-1]
        if self.failed(c):
            return _reply(f"義務擷取沒有通過驗證：{ex.get('error')}")
        if not self.done("find_related_policies"):
            return self.call("find_related_policies", {})
        cands = {o["ob_id"]: o["candidates"] for o in self.head("find_related_policies").get("obligations", [])}
        if not self.done("assess_coverage"):
            items = []
            for i, ob in enumerate(ex.get("obligations", [])):
                cov, prefer, owner = plan[i] if i < len(plan) else ("partial", "", "")
                mine = cands.get(ob["ob_id"], [])
                refs = [prefer] if prefer in mine else mine[:1]
                if not refs:
                    cov = "missing"
                reason = {"covered": "內規已有相同要求", "partial": "內規只寫了部分要求，缺少細節",
                          "missing": "內規沒有對應規定"}[cov]
                items.append({"ob_id": ob["ob_id"], "coverage": cov, "policy_refs": refs, "reason": reason,
                              "owner_dept": owner})
            return self.call("assess_coverage", {"assessments": items})
        c, cov = self.done("assess_coverage")[-1]
        if self.failed(c):
            return _reply(f"涵蓋比對沒有通過驗證：{cov.get('error')}")
        if not self.done("draft_policy_amendment"):
            ps = self.passages()
            obs = {o["ob_id"]: o for o in ex.get("obligations", [])}
            items = []
            for a in cov.get("applied", []):
                if a["coverage"] == "covered":
                    continue
                ob = obs.get(a["ob_id"], {})
                original = ""
                if a["coverage"] == "partial" and a["policy_refs"]:
                    body = ps.get(a["policy_refs"][0], "")
                    m = re.search(r"[^。\n|#>*]{8,80}", body)
                    original = m.group(0).strip().lstrip("-").strip() if m else ""
                if original:
                    items.append({"ob_id": a["ob_id"], "original": original,
                                  "proposed": f"建議修正為：{original.rstrip('。；')}；並增訂：{ob.get('summary', '')}"})
                else:
                    items.append({"ob_id": a["ob_id"], "added": f"建議新增條文：{ob.get('summary', '')}"})
            if items:
                return self.call("draft_policy_amendment", {"amendments": items})
        stats = cov.get("coverage_stats", {})
        obs = ex.get("obligations", [])
        lines = [f"{reg_id} 拆出義務 {len(obs)} 條（{'、'.join(o['article'] for o in obs[:3])}…），"
                 f"已涵蓋 {stats.get('covered', 0)}、部分涵蓋 {stats.get('partial', 0)}、未涵蓋 {stats.get('missing', 0)}；影響度 {cov.get('impact')}。",
                 f"負責單位：{'、'.join(cov.get('owners', []))}。"]
        if cov.get("affected_products"):
            lines.append("受影響商品（程式從貨架資料算出）：" + "、".join(p["name"] for p in cov["affected_products"]) + "。")
        lines.append("修訂建議只是草稿；請檢視差異表後按「產生通報單」，由法遵主管確認。（離線示範模式）")
        return _reply("\n".join(lines))


# ================================================================ 看圖擷取
def vision_reply(messages) -> LLMResponse | None:
    blocks = messages[-1]["content"] if messages and not isinstance(messages[-1]["content"], str) else []
    text = " ".join(b.get("text", "") for b in blocks if b.get("type") == "text")
    m = re.search(r"檔名：([^；\n]+)", text)
    name = m.group(1).strip() if m else ""
    pages = _fixture_pages(name)
    body = json.dumps({"pages": pages}, ensure_ascii=False)
    return LLMResponse(content=[{"type": "text", "text": body}], text=body, stop_reason="end_turn", provider="mock",
                       model="mock-vision-fixture")


def _fixture_pages(filename: str) -> list[str]:
    from pathlib import Path

    from ...config import REPO_ROOT
    stem = Path(filename).stem
    folder = REPO_ROOT / "data" / "compliance" / "samples" / "fixtures"
    for p in sorted(folder.glob(f"{stem}*")) if stem and folder.is_dir() else []:
        try:
            if p.suffix == ".json":
                data: Any = json.loads(p.read_text(encoding="utf-8"))
                pages = data.get("pages") if isinstance(data, dict) else data
                if isinstance(pages, list) and all(isinstance(x, str) for x in pages):
                    return pages
            elif p.suffix in (".txt", ".md"):
                return [p.read_text(encoding="utf-8")]
        except (OSError, ValueError):
            continue
    return ["（示範模式：看圖擷取使用固定結果；這張圖沒有對應的示範文字，請改用貼上文字送審。）"]


def complete(system: str, messages, tools) -> LLMResponse:
    names = {t.name for t in tools}
    if "run_ad_rules" in names:
        return ReviewScript(messages, tools).next()
    return RegScript(messages, tools).next()
