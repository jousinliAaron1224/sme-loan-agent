// 流程 B 客戶清單上的行銷接點（F-141）：活動標籤＋客戶項目右側的結果選單（已聯繫／有興趣／不需要＋拒絕行銷）。
// 只給 WealthClientList 用；抓不到任務（沒權限、後端還沒好）就什麼都不顯示，不影響原本的清單。
import { useCallback, useEffect, useRef, useState } from "react";
import { LEAD_STATUS } from "./labels";
import { mkApi, TASKS_EVENT } from "./marketingApi";
import type { LeadStatus, LeadTask } from "./types";
import "./marketing.css";

/** 目前登入者的行銷任務，依客戶分組 */
export function useLeadTasks(): { byCustomer: Record<string, LeadTask[]>; reload: () => void } {
  const [tasks, setTasks] = useState<LeadTask[]>([]);
  const reload = useCallback(() => {
    mkApi()
      .tasks()
      .then(setTasks)
      .catch(() => setTasks([]));
  }, []);
  useEffect(() => {
    reload();
    window.addEventListener(TASKS_EVENT, reload);
    window.addEventListener("hashchange", reload);
    return () => {
      window.removeEventListener(TASKS_EVENT, reload);
      window.removeEventListener("hashchange", reload);
    };
  }, [reload]);
  const byCustomer: Record<string, LeadTask[]> = {};
  tasks.forEach((t) => (byCustomer[t.customer_id] ??= []).push(t));
  return { byCustomer, reload };
}

const STATUS_TEXT: Record<LeadStatus, string> = { todo: "待聯繫", contacted: "已聯繫", interested: "有興趣", declined: "不需要" };

/** 活動標籤（放在客戶名字後面） */
export function CampaignTags({ tasks }: { tasks?: LeadTask[] }) {
  if (!tasks?.length) return null;
  return (
    <>
      {tasks.map((t) => (
        <span key={t.task_id} className={`mk-ctag mk-ctag-${t.status}`} title={`${t.campaign_id} ${t.campaign_name}・${STATUS_TEXT[t.status]}・${t.due} 前聯繫`}>
          {t.tag}
        </span>
      ))}
    </>
  );
}

/** 客戶項目右側的「⋯」選單：標記聯繫結果 */
export function LeadTaskMenu({ tasks, onChanged }: { tasks: LeadTask[]; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const [optOut, setOptOut] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const task = tasks.find((t) => t.status === "todo") ?? tasks[0];

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  const mark = async (status: LeadStatus) => {
    setBusy(true);
    setErr("");
    try {
      await mkApi().patchTask(task.task_id, { status, ...(status === "declined" ? { opt_out: optOut } : {}) });
      setOpen(false);
      setOptOut(false);
      window.dispatchEvent(new Event(TASKS_EVENT));
      onChanged();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mk-lead" ref={box}>
      <button className="mk-lead-btn" aria-label={`標記 ${task.customer_name} 的聯繫結果`} title="標記聯繫結果" onClick={() => setOpen((o) => !o)}>
        ⋯
      </button>
      {open && (
        <div className="mk-lead-menu" role="menu">
          <div className="mk-lead-h">
            {task.tag}・{STATUS_TEXT[task.status]}
          </div>
          {LEAD_STATUS.map((s) => (
            <button key={s.value} role="menuitem" disabled={busy} className={task.status === s.value ? "on" : ""} onClick={() => mark(s.value)}>
              {s.label}
            </button>
          ))}
          <label className="mk-lead-opt">
            <input type="checkbox" checked={optOut} onChange={(e) => setOptOut(e.target.checked)} />
            客戶拒絕行銷（按「不需要」時寫回，之後所有活動都排除）
          </label>
          {err && <div className="mk-lead-err">{err}</div>}
        </div>
      )}
    </div>
  );
}
