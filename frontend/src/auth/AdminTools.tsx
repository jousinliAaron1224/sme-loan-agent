// F-281：管理員工具移到使用者選單（原本在模組頁的「檢視身分」「重置 Demo」、服務狀態列＋LLM 模式）。
// 非管理員看不到（UserMenu 只在 isAdmin 時放這一塊）。鐵律 34：模組頁不顯示模型與環境模式，只在這裡。
import { useEffect, useState } from "react";
import { api } from "../api";
import { CloudStatusBar } from "../components/CloudStatusBar";
import { href, useRoute } from "../router";
import type { CloudStatus, Health } from "../types";
import { Modal } from "./Modal";

const VIEW_LABEL: Record<string, [string, string]> = {
  wealth: ["理專", "主管覆核"],
  credit: ["企金 RM", "審查部"],
};

/** 選單裡的項目；對話框由 AdminDialogs 畫（放在選單外，關掉選單後還在） */
export function AdminMenuItems({ onPick, onClose }: { onPick: (what: "reset" | "status") => void; onClose?: () => void }) {
  const route = useRoute();
  const views = VIEW_LABEL[route.name];
  const cur = route.params.view === "supervisor" ? 1 : 0;
  return (
    <div className="um-menu">
      {views && (
        <a role="menuitem" href={href(route.name, { ...route.params, view: cur ? "advisor" : "supervisor" })} onClick={onClose}>
          檢視身分：切換為{views[cur ? 0 : 1]}
        </a>
      )}
      <button type="button" role="menuitem" onClick={() => onPick("status")}>
        系統狀態
      </button>
      <button type="button" role="menuitem" onClick={() => onPick("reset")}>
        重置 Demo
      </button>
    </div>
  );
}

export function AdminDialogs({ open, onClose }: { open: "reset" | "status" | null; onClose: () => void }) {
  const [health, setHealth] = useState<Health | null>(null);
  const [cloud, setCloud] = useState<CloudStatus | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (open !== "status") return;
    api.health().then(setHealth).catch(() => setHealth(null));
    api.cloudStatus().then(setCloud).catch(() => setCloud(null));
  }, [open]);
  if (!open) return null;
  if (open === "status")
    return (
      <Modal title="系統狀態" onClose={onClose}>
        <div className="auth-stack">
          <p>
            模型：{health ? `${health.llm_provider}${health.model ? `（${health.model}）` : ""}` : "讀取中"}
            {health?.llm_error ? `・設定錯誤：${health.llm_error}` : ""}
          </p>
          <CloudStatusBar
            status={cloud}
            health={health}
            busy={busy}
            onRefresh={() => {
              setBusy(true);
              api.cloudRefresh().then(setCloud).catch(() => undefined).finally(() => setBusy(false));
            }}
          />
        </div>
      </Modal>
    );
  return (
    <Modal title="重置 Demo" onClose={onClose}>
      <div className="auth-stack">
        <p>清除所有示範資料與對話，回到初始狀態。</p>
        <div className="auth-actions">
          <button type="button" className="auth-btn" onClick={onClose}>
            取消
          </button>
          <button
            type="button"
            className="auth-btn auth-btn-primary"
            disabled={busy}
            onClick={() => {
              setBusy(true);
              api.reset().catch(() => undefined).finally(() => window.location.reload());
            }}
          >
            確認重置
          </button>
        </div>
      </div>
    </Modal>
  );
}
