// 知識庫頁（#/kb?doc=KB-POL-02&hl=段落 id&from=wealth）：沿用現有 KnowledgePanel
import { KnowledgePanel } from "../components/KnowledgePanel";
import { ROUTES, href, type RouteName } from "../router";

const BACK: RouteName[] = ["wealth", "credit", "retail", "compliance", "marketing", "research", "service_qa"];

export function KbPage({ params }: { params: Record<string, string> }) {
  const docId = params.doc || "KB-POL-01";
  const from = BACK.find((r) => r === params.from);
  return (
    <div className="shell-kb">
      <header className="topbar shell-subbar">
        <div className="shell-subbar-title">知識庫 ／ 銀行文件</div>
        {from && (
          // 回到工作台：工作台在外框層沒有卸載，對話與 session 都還在
          <button type="button" className="btn-reset shell-back" onClick={() => window.history.length > 1 ? window.history.back() : (window.location.hash = href(from))}>
            ← 回到{ROUTES[from].label}
          </button>
        )}
      </header>
      <KnowledgePanel
        docId={docId}
        highlight={params.hl || ""}
        // 換文件用 replace：按上一頁一次就回到原本的工作台
        onSelect={(id) => window.location.replace(href("kb", from ? { doc: id, from } : { doc: id }))}
      />
    </div>
  );
}
