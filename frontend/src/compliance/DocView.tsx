// 中欄的文件預覽：PDF（pdf.js，打包進前端；worker 也是本地檔）在文字層標色；圖片顯示原圖＋擷取文字；
// 貼上的文字、修訂稿、pdf.js 失敗時都退回「逐頁文字＋標色」。
import { useEffect, useRef, useState } from "react";
import workerUrl from "pdfjs-dist/legacy/build/pdf.worker.min.mjs?url";
import type { CpClient } from "./cpApi";
import { rangesFor, renderMarked, type Mark } from "./highlight";
import type { CpVersion, ReviewCase } from "./types";

export interface Focus {
  id: string;
  n: number; // 每次點都 +1，同一個也會重新捲過去
}

/** 捲到標記並閃一下 */
function scrollToMark(root: HTMLElement | null, id: string) {
  const el = root?.querySelector<HTMLElement>(`[data-mid="${CSS.escape(id)}"]`);
  if (!el) return false;
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  el.classList.remove("cp-mark-flash");
  void el.offsetWidth;
  el.classList.add("cp-mark-flash");
  return true;
}

export function TextPages({ pages, marks, focus, active, onPick }: { pages: string[]; marks: Mark[]; focus: Focus | null; active?: string; onPick: (id: string) => void }) {
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (focus) scrollToMark(root.current, focus.id);
  }, [focus]);
  return (
    <div className="cp-text-pages" ref={root}>
      {pages.map((p, i) => (
        <section key={i} className="cp-page" data-page={i + 1}>
          <div className="cp-page-no">第 {i + 1} 頁</div>
          <div className="cp-page-text">{renderMarked(p, marks.filter((m) => !m.page || m.page === i + 1), onPick, active)}</div>
        </section>
      ))}
    </div>
  );
}

interface Layer {
  page: number;
  divs: HTMLElement[];
  strs: string[];
}

export function PdfView({ blob, marks, focus, onPick, onFail }: { blob: Blob; marks: Mark[]; focus: Focus | null; onPick: (id: string) => void; onFail: (why: string) => void }) {
  const host = useRef<HTMLDivElement>(null);
  const layers = useRef<Layer[]>([]);
  const pick = useRef(onPick);
  pick.current = onPick;
  const fail = useRef(onFail);
  fail.current = onFail;
  const [ready, setReady] = useState(0);
  const [loading, setLoading] = useState(true);
  const [missing, setMissing] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let destroy: (() => void) | null = null;
    setLoading(true);
    (async () => {
      try {
        const pdfjs = await import("pdfjs-dist/legacy/build/pdf.mjs");
        pdfjs.GlobalWorkerOptions.workerSrc = workerUrl;
        const data = new Uint8Array(await blob.arrayBuffer());
        const task = pdfjs.getDocument({ data });
        destroy = () => void task.destroy();
        const doc = await task.promise;
        const el = host.current;
        if (!el || cancelled) return;
        el.innerHTML = "";
        layers.current = [];
        const width = Math.max(320, el.clientWidth - 32);
        for (let n = 1; n <= doc.numPages; n++) {
          if (cancelled) return;
          const page = await doc.getPage(n);
          const scale = Math.min(1.8, width / page.getViewport({ scale: 1 }).width);
          const viewport = page.getViewport({ scale });
          const label = document.createElement("div");
          label.className = "cp-page-no";
          label.textContent = `第 ${n} 頁`;
          const wrap = document.createElement("div");
          wrap.className = "cp-pdf-page";
          wrap.dataset.page = String(n);
          wrap.style.width = `${viewport.width}px`;
          wrap.style.height = `${viewport.height}px`;
          wrap.style.setProperty("--scale-factor", String(scale));
          wrap.style.setProperty("--total-scale-factor", String(scale));
          wrap.style.setProperty("--scale-round-x", "1px");
          wrap.style.setProperty("--scale-round-y", "1px");
          const canvas = document.createElement("canvas");
          const dpr = window.devicePixelRatio || 1;
          canvas.width = Math.floor(viewport.width * dpr);
          canvas.height = Math.floor(viewport.height * dpr);
          canvas.style.width = `${viewport.width}px`;
          canvas.style.height = `${viewport.height}px`;
          const tl = document.createElement("div");
          tl.className = "textLayer";
          wrap.append(canvas, tl);
          el.append(label, wrap);
          await page.render({ canvas, canvasContext: canvas.getContext("2d")!, viewport, transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : undefined }).promise;
          const textLayer = new pdfjs.TextLayer({ textContentSource: await page.getTextContent(), container: tl, viewport });
          await textLayer.render();
          layers.current.push({ page: n, divs: textLayer.textDivs, strs: textLayer.textContentItemsStr });
        }
        if (!cancelled) {
          setLoading(false);
          setReady((r) => r + 1);
        }
      } catch (e) {
        if (!cancelled) fail.current(String((e as Error)?.message ?? e));
      }
    })();
    return () => {
      cancelled = true;
      destroy?.();
    };
  }, [blob]);

  // 依原文片段在文字層標色（片段可能跨好幾個文字塊）
  useEffect(() => {
    if (!ready) return;
    const found = new Set<string>();
    for (const L of layers.current) {
      L.divs.forEach((d, i) => {
        if (d.querySelector("mark")) d.textContent = L.strs[i] ?? "";
      });
      const offsets: number[] = [];
      let all = "";
      L.strs.forEach((s) => {
        offsets.push(all.length);
        all += s;
      });
      const ranges = rangesFor(all, marks.filter((m) => !m.page || m.page === L.page));
      const perItem = new Map<number, { s: number; e: number; mark: Mark }[]>();
      for (const r of ranges) {
        found.add(r.mark.id);
        L.strs.forEach((s, i) => {
          const a = offsets[i];
          const b = a + s.length;
          const s0 = Math.max(r.start, a);
          const e0 = Math.min(r.end, b);
          if (s0 < e0) perItem.set(i, [...(perItem.get(i) ?? []), { s: s0 - a, e: e0 - a, mark: r.mark }]);
        });
      }
      perItem.forEach((segs, i) => {
        const div = L.divs[i];
        const str = L.strs[i] ?? "";
        if (!div) return;
        div.textContent = "";
        let last = 0;
        for (const seg of segs.sort((x, y) => x.s - y.s)) {
          if (seg.s > last) div.append(str.slice(last, seg.s));
          const m = document.createElement("mark");
          m.className = `cp-mark ${seg.mark.cls}`;
          m.dataset.mid = seg.mark.id;
          m.title = seg.mark.title;
          m.textContent = str.slice(seg.s, seg.e);
          m.addEventListener("click", () => pick.current(seg.mark.id));
          div.append(m);
          last = seg.e;
        }
        if (last < str.length) div.append(str.slice(last));
      });
    }
    setMissing(marks.filter((m) => m.quote && !found.has(m.id)).length);
  }, [ready, marks]);

  useEffect(() => {
    if (focus && ready) scrollToMark(host.current, focus.id);
  }, [focus, ready]);

  return (
    <div className="cp-pdf">
      {loading && <p className="muted cp-pad">載入 PDF…</p>}
      {!loading && missing > 0 && <p className="cp-note">有 {missing} 處原文在 PDF 上找不到位置，可切到「文字」檢視。</p>}
      <div ref={host} className="cp-pdf-pages" />
    </div>
  );
}

type Mode = "pdf" | "image" | "text";

/** 依案件與版本選檢視方式；原檔拿不到或 pdf.js 失敗 → 文字 */
export function DocView({ kase, version, client, marks, focus, active, onPick }: {
  kase: ReviewCase; version: CpVersion; client: CpClient; marks: Mark[]; focus: Focus | null; active?: string; onPick: (id: string) => void;
}) {
  const original = version.source !== "revise" && version.source !== "paste" && kase.file_kind !== "text";
  const [blob, setBlob] = useState<Blob | null>(null);
  const [url, setUrl] = useState("");
  const [mode, setMode] = useState<Mode>("text");
  const [why, setWhy] = useState("");

  useEffect(() => {
    let alive = true;
    setBlob(null);
    setWhy("");
    setMode("text");
    if (!original) return;
    client.file(kase, version).then((b) => {
      if (!alive) return;
      if (!b) {
        setWhy(client.demo ? "示範模式沒有原檔，顯示擷取的文字" : "");
        return;
      }
      setBlob(b);
      setMode(kase.file_kind === "image" || b.type.startsWith("image/") ? "image" : "pdf");
    });
    return () => {
      alive = false;
    };
  }, [kase.case_id, version.no, original, client]);

  useEffect(() => {
    if (!blob || mode !== "image") return;
    const u = URL.createObjectURL(blob);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [blob, mode]);

  const canPdf = !!blob && kase.file_kind === "pdf";
  return (
    <div className="cp-doc">
      {(canPdf || (blob && mode === "image")) && (
        <div className="cp-seg cp-doc-mode">
          {canPdf && <button className={mode === "pdf" ? "on" : ""} onClick={() => setMode("pdf")}>PDF</button>}
          {blob && kase.file_kind === "image" && <button className={mode === "image" ? "on" : ""} onClick={() => setMode("image")}>原圖</button>}
          <button className={mode === "text" ? "on" : ""} onClick={() => setMode("text")}>文字</button>
        </div>
      )}
      {why && <p className="cp-note">{why}</p>}
      {mode === "pdf" && blob && (
        <PdfView blob={blob} marks={marks} focus={focus} onPick={onPick}
          onFail={(w) => { setMode("text"); setWhy(`PDF 預覽失敗，改用文字（${w.slice(0, 60)}）`); }} />
      )}
      {mode === "image" && url && (
        <div className="cp-image-split">
          <img src={url} alt={kase.title} className="cp-image" />
          <TextPages pages={version.pages} marks={marks} focus={focus} active={active} onPick={onPick} />
        </div>
      )}
      {mode === "text" && <TextPages pages={version.pages} marks={marks} focus={focus} active={active} onPick={onPick} />}
    </div>
  );
}
