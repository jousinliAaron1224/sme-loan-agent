// AI 小幫手對話視窗（F-261；變更文件 6.2～6.4）。#/other 整頁用，個人／企業頁的抽屜（F-275）也用同一個元件。
// F-361：畫面上的字一律經過 displayText（不顯示「示範／虛構」）；送回後端的值用原文。
// 只導覽、不辦事：畫推薦卡（F-264）、帶摘要跳頁（F-265）、緊急卡（F-267）、留言單（F-268）。
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { displayText } from "../lib/displayText";
import { IconAlert, IconArrow, IconChat, IconClose, IconHeadset, IconRefresh } from "../site/Icons";
import { fetchCatalog, newConversationId, resetConversation, streamChat, writeHandoff } from "./api";
import { HandoffForm } from "./HandoffForm";
import type { ChatRequest, EmergencySection, FeatureCard, FeatureEntry, GuideEvent } from "./types";

type Page = NonNullable<ChatRequest["page"]>;

type Block =
  | { k: "text"; text: string }
  | { k: "choices"; options: string[]; send?: string[]; picked?: string }
  | { k: "cards"; cards: FeatureCard[]; summary: string }
  | { k: "emergency"; title?: string; sections: EmergencySection[]; closed?: boolean }
  | { k: "handoff"; summary: string }
  | { k: "notice"; text: string };

interface Item {
  id: number;
  who: "user" | "agent" | "error";
  text?: string;
  blocks: Block[];
}

interface Saved {
  conversationId: string;
  items: Item[];
}

/** 6.2 開場快速選項：按鈕文字 → 送出的文字 */
const OPENING: [string, string][] = [
  ["我想開始存錢／理財", "我想開始存錢或理財"],
  ["試算個人信貸", "我想試算個人信貸"],
  ["看帳戶與支出", "我想看帳戶與支出"],
  ["公司需要資金", "我的公司需要資金"],
  ["準備貸款文件", "我要準備貸款文件"],
  ["查申請進度", "我想查申請進度"],
  ["卡片遺失／被詐騙", "我的卡片遺失或可能被詐騙"],
];

const PAGE_NAME: Partial<Record<Page, string>> = { personal: "個人服務", business: "企業服務" };

/** F-325：開場合併成一個泡泡（兩行），下面先放身分選項、再放主題選項；點了之後的流程不變 */
function opening(page: Page): Item {
  const hello = "嗨，我是 AI 小幫手。告訴我您想處理什麼，我幫您找到對的服務。";
  const topics: Block = { k: "choices", options: OPENING.map((o) => o[0]), send: OPENING.map((o) => o[1]) };
  const blocks: Block[] = PAGE_NAME[page]
    ? [{ k: "text", text: `${hello}\n您正在看${PAGE_NAME[page]}，直接說說您想做什麼就好。` }, topics]
    : [
        { k: "text", text: `${hello}\n您是以個人身分，還是公司／商家？` },
        { k: "choices", options: ["個人", "公司／商家", "我也不確定"] },
        topics,
      ];
  return { id: 1, who: "agent", blocks };
}

let seq = Date.now();
const nid = () => ++seq;

const storeKey = (page: Page) => `guide_chat_${page}`;

function load(page: Page): Saved {
  try {
    const raw = sessionStorage.getItem(storeKey(page));
    if (raw) {
      const s = JSON.parse(raw) as Saved;
      if (s.conversationId && Array.isArray(s.items) && s.items.length) {
        // 串流到一半重新整理時留下的空泡泡拿掉
        return { ...s, items: s.items.filter((x) => x.who !== "agent" || x.blocks.length > 0) };
      }
    }
  } catch {
    /* 讀不到就開新的 */
  }
  return { conversationId: newConversationId(), items: [opening(page)] };
}

/** 把一個串流事件套到最後一則 Agent 訊息上 */
function applyEvent(item: Item, e: GuideEvent): Item {
  const blocks = [...item.blocks];
  const last = blocks[blocks.length - 1];
  switch (e.type) {
    case "text_delta":
      if (last?.k === "text") blocks[blocks.length - 1] = { k: "text", text: last.text + e.text };
      else blocks.push({ k: "text", text: e.text });
      break;
    case "choices":
      // 第三份 4.6：問題文字已經用 text_delta 串流出來的話不要再畫一次（之前同一題會出現兩次）
      if (e.question && !(last?.k === "text" && last.text.trim().endsWith(e.question.trim())))
        blocks.push({ k: "text", text: e.question });
      blocks.push({ k: "choices", options: e.options.slice(0, 4) });
      break;
    case "feature_cards":
      blocks.push({ k: "cards", cards: e.cards.slice(0, 2), summary: e.summary });
      break;
    case "emergency_card":
      blocks.push({ k: "emergency", title: e.title, sections: e.sections });
      break;
    case "handoff_form":
      blocks.push({ k: "handoff", summary: e.summary });
      break;
    default:
      return item;
  }
  return { ...item, blocks };
}

export function GuideChat({
  page,
  onClose,
  onNavigate,
}: {
  page: Page;
  onClose?: () => void; // 抽屜模式才有：右上多一顆關閉
  onNavigate?: () => void; // 按「前往 →」之後（抽屜要關起來）
}) {
  const [saved, setSaved] = useState<Saved>(() => load(page));
  const [busy, setBusy] = useState(false);
  const [input, setInput] = useState("");
  const [catalog, setCatalog] = useState<FeatureEntry[]>([]);
  const [form, setForm] = useState<{ summary: string } | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const { conversationId, items } = saved;

  useEffect(() => {
    fetchCatalog().then(setCatalog).catch(() => setCatalog([]));
    return () => abortRef.current?.abort();
  }, []);

  useEffect(() => {
    try {
      sessionStorage.setItem(storeKey(page), JSON.stringify(saved));
    } catch {
      /* 存不了沒關係 */
    }
  }, [saved, page]);

  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [items, busy]);

  const update = useCallback((fn: (items: Item[]) => Item[]) => setSaved((s) => ({ ...s, items: fn(s.items) })), []);

  /** 最近一次 Agent 整理的摘要；沒有就用客戶最後說的話（找真人預填用） */
  const latestSummary = () => {
    for (let i = items.length - 1; i >= 0; i--) {
      for (let j = items[i].blocks.length - 1; j >= 0; j--) {
        const b = items[i].blocks[j];
        if ((b.k === "cards" || b.k === "handoff") && b.summary) return b.summary;
      }
    }
    const lastUser = [...items].reverse().find((x) => x.who === "user");
    return lastUser?.text?.slice(0, 300) ?? "";
  };

  const send = async (raw: string) => {
    const message = raw.trim();
    if (!message || busy) return;
    if (message.length > 500) {
      update((xs) => [...xs, { id: nid(), who: "error", text: "訊息太長了，請精簡在 500 字以內", blocks: [] }]);
      return;
    }
    const agentId = nid();
    update((xs) => [
      ...xs,
      { id: nid(), who: "user", text: message, blocks: [] },
      { id: agentId, who: "agent", blocks: [] },
    ]);
    setInput("");
    setBusy(true);
    const ac = new AbortController();
    abortRef.current = ac;
    try {
      await streamChat({ conversation_id: conversationId, message, page }, (e) => {
        if (e.type === "error") {
          update((xs) => [...xs, { id: nid(), who: "error", text: e.message, blocks: [] }]);
          return;
        }
        if (e.type === "handoff_form") setForm({ summary: e.summary });
        update((xs) => xs.map((x) => (x.id === agentId ? applyEvent(x, e) : x)));
      }, ac.signal);
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        update((xs) => [...xs, { id: nid(), who: "error", text: (err as Error).message, blocks: [] }]);
      }
    } finally {
      // 串流沒吐任何東西就把空泡泡拿掉
      update((xs) => xs.filter((x) => !(x.id === agentId && x.blocks.length === 0)));
      setBusy(false);
      if (abortRef.current === ac) abortRef.current = null;
    }
  };

  const restart = () => {
    abortRef.current?.abort();
    resetConversation(conversationId);
    setForm(null);
    setInput("");
    setBusy(false);
    setSaved({ conversationId: newConversationId(), items: [opening(page)] });
  };

  const pick = (itemId: number, blockIdx: number, label: string, text: string) => {
    update((xs) =>
      xs.map((x) =>
        x.id === itemId ? { ...x, blocks: x.blocks.map((b, i) => (i === blockIdx && b.k === "choices" ? { ...b, picked: label } : b)) } : x,
      ),
    );
    send(text);
  };

  const closeEmergency = (itemId: number, blockIdx: number) => {
    update((xs) =>
      xs.map((x) =>
        x.id === itemId ? { ...x, blocks: x.blocks.map((b, i) => (i === blockIdx && b.k === "emergency" ? { ...b, closed: true } : b)) } : x,
      ),
    );
    inputRef.current?.focus();
  };

  const go = (c: FeatureEntry, summary: string) => {
    if (c.segment === "business") {
      writeHandoff({ summary: summary.slice(0, 80), feature_id: c.id, feature_name: c.name, route: c.route, created_at: new Date().toISOString() });
    }
    onNavigate?.();
    window.location.hash = c.route.replace(/^#/, "");
  };

  const handoffDone = (id: string) => {
    setForm(null);
    update((xs) => [
      ...xs,
      { id: nid(), who: "agent", blocks: [{ k: "notice", text: `已收到，留言編號 ${id}。行員會在您方便的時段聯絡您。` }] },
    ]);
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    send(input);
  };

  const lastId = items[items.length - 1]?.id;

  const renderCard = (raw: FeatureCard, summary: string) => {
    const base = catalog.find((f) => f.id === raw.id);
    if (!base) return null; // 目錄裡沒有的 id 不畫（鐵律 33，後端也會擋）
    const c = { ...raw, ...base };
    const soon = c.status === "coming_soon";
    return (
      <div key={c.id} className={soon ? "guide-card soon" : "guide-card"}>
        <div className="guide-card-head">
          <span className="guide-card-seg">{c.segment === "business" ? "企業" : "個人"}</span>
          <b>{displayText(c.name)}</b>
          {soon && <span className="guide-card-badge">即將推出</span>}
        </div>
        <p>{displayText(c.reason || c.summary)}</p>
        {soon ? (
          <button className="guide-btn ghost" onClick={() => setForm({ summary })}>
            留言給行員
          </button>
        ) : (
          <button className="guide-btn" onClick={() => go(c, summary)}>
            前往 <IconArrow size={16} />
          </button>
        )}
      </div>
    );
  };

  return (
    <div className={onClose ? "guide-box drawer" : "guide-box"}>
      <header className="guide-head">
        <span className="guide-avatar">
          <IconChat size={20} />
        </span>
        <b className="guide-name">AI 小幫手</b>
        <span className="guide-grow" />
        <button className="guide-head-btn" onClick={restart}>
          <IconRefresh size={16} /> 重新開始
        </button>
        <button className="guide-head-btn strong" onClick={() => setForm({ summary: latestSummary() })}>
          <IconHeadset size={16} /> 找真人
        </button>
        {onClose && (
          <button className="guide-head-x" aria-label="關閉 AI 小幫手" onClick={onClose}>
            <IconClose size={20} />
          </button>
        )}
      </header>

      <div className="guide-log" ref={logRef} aria-live="polite">
        {items.map((it) => {
          if (it.who === "user")
            return (
              <div key={it.id} className="guide-msg me">
                <div className="guide-bub">{it.text}</div>
              </div>
            );
          if (it.who === "error")
            return (
              <div key={it.id} className="guide-msg err">
                <div className="guide-bub">{displayText(it.text)}</div>
              </div>
            );
          const active = it.id === lastId && !busy;
          return (
            <div key={it.id} className="guide-msg bot">
              <span className="guide-avatar sm">
                <IconChat size={16} />
              </span>
              <div className="guide-bot-body">
                {it.blocks.map((b, i) => {
                  switch (b.k) {
                    case "text": {
                      const t = displayText(b.text).trim();
                      return t ? <p key={i} className="guide-text">{t}</p> : null;
                    }
                    case "notice":
                      return <p key={i} className="guide-text guide-notice">{displayText(b.text)}</p>;
                    case "choices":
                      return (
                        <div key={i} className="guide-chips">
                          {b.options.map((o, j) => (
                            <button
                              key={o}
                              className={b.picked === o ? "guide-chip picked" : "guide-chip"}
                              disabled={!active || !!b.picked}
                              onClick={() => pick(it.id, i, o, b.send?.[j] ?? o)}
                            >
                              {displayText(o)}
                            </button>
                          ))}
                        </div>
                      );
                    case "cards":
                      return (
                        <div key={i} className="guide-cards">
                          {b.cards.map((c) => renderCard(c, b.summary))}
                        </div>
                      );
                    case "emergency":
                      return (
                        <div key={i} className="guide-emergency" role="alert">
                          <div className="guide-emergency-head">
                            <IconAlert size={20} /> {displayText(b.title) || "先處理緊急狀況"}
                          </div>
                          {b.sections.map((s) => (
                            <div key={s.rule_id} className="guide-emergency-sec">
                              {s.title && <b>{displayText(s.title)}</b>}
                              {s.lines.map((l) => (
                                <p key={l}>{displayText(l)}</p>
                              ))}
                            </div>
                          ))}
                          {!b.closed && (
                            <div className="guide-row end">
                              <button className="guide-btn ghost" onClick={() => setForm({ summary: latestSummary() })}>
                                留言給行員
                              </button>
                              <button className="guide-btn" onClick={() => closeEmergency(it.id, i)}>
                                我知道了，繼續聊
                              </button>
                            </div>
                          )}
                        </div>
                      );
                    case "handoff":
                      return (
                        <div key={i} className="guide-row">
                          <button className="guide-btn ghost" onClick={() => setForm({ summary: b.summary })}>
                            <IconHeadset size={16} /> 填寫留言單
                          </button>
                        </div>
                      );
                  }
                })}
                {busy && it.id === lastId && <span className="guide-typing" aria-label="小幫手正在回覆" />}
              </div>
            </div>
          );
        })}
      </div>

      <form className="guide-input" onSubmit={onSubmit}>
        <input
          ref={inputRef}
          value={input}
          maxLength={500}
          onChange={(e) => setInput(e.target.value)}
          placeholder="請描述您想處理的事（不要輸入身分證字號、帳號或密碼）"
          aria-label="訊息"
        />
        <button className="guide-btn" type="submit" disabled={busy || !input.trim()}>
          送出
        </button>
      </form>

      {form && (
        <HandoffForm conversationId={conversationId} summary={form.summary} onCancel={() => setForm(null)} onDone={handoffDone} />
      )}
    </div>
  );
}
