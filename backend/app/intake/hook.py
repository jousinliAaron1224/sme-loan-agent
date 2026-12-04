"""企業端模組送出時呼叫的掛勾：submitted(module_id)。

從企業端目前的狀態整理 payload（客戶看得到的）與 internal（內部欄位），在 intake 建一筆案件，
並在企業端的銀行節點上記 intake_case（partner/bank.py 用它查後台推進到哪）。
掛勾出錯不影響客戶送件（只寫稽核）。
"""
from __future__ import annotations

from . import media, store


def _bank_nodes(progress: list[dict]) -> list[dict]:
    return [{"id": n["stage"], "label": n["label"]} for n in progress if n.get("kind") == "bank"]


def _sme_loan() -> tuple[dict, dict, str]:
    from ..partner.modules.sme_loan import handler, service
    return service.package(), {}, handler.company()


def _biz_account() -> tuple[dict, dict, str]:
    from ..partner.modules.biz_account import engine, service
    from ..partner.modules.biz_account.service import FIELDS
    st = service.m()
    f = st["f"]
    payload = {"公司資料": {FIELDS[k][0]: v for k, v in f.items() if k in FIELDS},
               "股東": st.get("holders", []), "實質受益人": service.ubo(),
               "應備文件": [{"name": i.get("name"), "status": i.get("status")} for i in service.checklist()["items"]],
               "預約": st.get("booking", {})}
    internal = {"洗錢防制風險評分": service._risk(), "婉拒情形": engine.refuse_reasons(st.get("internal", {}))}
    return payload, internal, f.get("name", "")


def _payroll() -> tuple[dict, dict, str]:
    from ..partner.modules.payroll import engine, service
    st, c = service.m(), service.check()
    rows = [{"emp_no": r.get("emp_no"), "name": engine.mask_name(r.get("name", "")), "id_no": engine.mask_id(r.get("id_no", "")),
             "bank": r.get("bank"), "branch": r.get("branch"), "account": engine.mask_account(str(r.get("account", ""))), "amount": r.get("amount")}
            for r in st["rows"]]
    labels = {k: lb for k, lb, *_ in service.ACCOUNT + service.ONBOARD + service.CONTRACT}
    payload = {"撥薪設定": {labels.get(k, k): v for k, v in st["f"].items()}, "員工名單": rows, "檢核": {"人數": c["count"], "每月實發總額": c["total"], "本行帳戶": c["own"], "他行帳戶": c["other"]},
               "首次撥薪日": service.first_pay_date()}
    try:
        lines = service.media()
        internal = {"媒體檔": [b.decode(media.spec()["encoding"], "replace") for b in lines]}
    except Exception as exc:  # noqa: BLE001
        internal = {"媒體檔": [], "媒體檔錯誤": str(exc)}
    return payload, internal, f"統編 {st['f']['tax_id']}" if st["f"].get("tax_id") else ""


BUILDERS = {"sme-loan": _sme_loan, "biz-account": _biz_account, "payroll": _payroll}


def submitted(module_id: str) -> str | None:
    """模組送出後呼叫（進度軸已建好）。回 case_id；失敗回 None。"""
    from ..partner import state
    s = state.get()
    try:
        payload, internal, customer = BUILDERS[module_id]()
        case_id = store.submit(module_id, payload, internal, _bank_nodes(s["progress"]), customer)
    except Exception as exc:  # noqa: BLE001 掛勾出錯不能擋客戶送件
        store.write_audit("", "系統", "收件失敗", f"{module_id}：{exc}")
        return None
    for n in s["progress"]:
        if n.get("kind") == "bank":
            n["intake_case"] = case_id
    return case_id
