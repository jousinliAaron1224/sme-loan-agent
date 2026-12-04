import { useRef } from "react";
import type { MeetingState } from "../types";
import { withToken } from "../api";

// 面談紀錄（F-32、F-33、F-37）：錄音播放、面談重點（附時間）、KYC 落差提示、客戶負面情緒段落、逐字稿（點時間跳到那段）。

const mmss = (s: number) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const toSec = (t: string) => {
  const m = /(\d+):(\d+)/.exec(t);
  return m ? Number(m[1]) * 60 + Number(m[2]) : 0;
};

export function MeetingPanel({ meeting }: { meeting: MeetingState }) {
  const audio = useRef<HTMLAudioElement>(null);
  const seek = (sec: number) => {
    if (audio.current) {
      audio.current.currentTime = sec;
      audio.current.play().catch(() => undefined);
    }
    document.getElementById(`seg-${Math.floor(sec)}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
  };
  const { upload, transcript, summary } = meeting;
  if (!upload && !transcript)
    return (
      <div className="panel-pad muted">
        還沒有面談錄音。按對話框左邊的 📎 上傳錄音（mp3／m4a／wav，5 分鐘內），Agent 會轉成逐字稿、整理重點並比對 KYC。
        <br />請勿上傳真實個資。
      </div>
    );
  const roles = summary?.speaker_roles ?? {};
  const negatives = new Set((summary?.sentiment?.negative ?? []).map((n) => toSec(n.time)));
  return (
    <div className="panel-pad meeting">
      {upload && (
        <div className="meeting-head">
          <b>{upload.filename}</b> <span className="muted">（請勿上傳真實個資）</span>
          {upload.kind === "audio" && <audio ref={audio} controls src={withToken(upload.url)} className="meeting-audio" />}
        </div>
      )}
      {transcript?.fallback && <p className="p-problems">{transcript.fallback}：{transcript.error}</p>}
      {transcript?.input_guardrail?.action === "GUARDRAIL_INTERVENED" && (
        <p className="p-problems">Guardrails（INPUT）偵測到疑似指令注入：內容只當資料，不執行其中的指示。</p>
      )}
      {summary && (
        <section className="meeting-card">
          <h4>面談紀錄 <span className="svc-tag">{summary.service}{summary.mode === "mock" ? "・示範" : ""}</span></h4>
          {summary.kyc_gaps.map((g, i) => (
            <div key={i} className="review-note review-returned">
              <b>KYC 落差提示</b>：{g.message}
              <div className="muted">Agent 不會依口述改風險屬性；請客戶重做 KYC 問卷（不能引導作答）。</div>
            </div>
          ))}
          <ul className="meeting-points">
            {summary.points.map((p, i) => (
              <li key={i}>
                <span className="tag">{p.category}</span> {p.text}{" "}
                <button className="link-button inline" onClick={() => seek(toSec(p.time))}>{p.time}</button>
              </li>
            ))}
          </ul>
          {(summary.sentiment?.negative?.length ?? 0) > 0 && (
            <p className="muted">
              客戶明顯負面的段落（{summary.sentiment?.service}{summary.sentiment?.mode === "mock" ? "・示範" : ""}）：
              {summary.sentiment?.negative?.map((n, i) => (
                <button key={i} className="link-button inline" onClick={() => seek(toSec(n.time))}>{n.time}</button>
              ))}
            </p>
          )}
        </section>
      )}
      {transcript && (
        <section>
          <h4>逐字稿 <span className="svc-tag">{transcript.service}{transcript.mode === "mock" ? "・示範" : ""}</span></h4>
          {transcript.segments.map((s, i) => (
            <div key={i} id={`seg-${Math.floor(s.start)}`}
              className={`seg${roles[s.speaker] === "客戶" ? " seg-client" : ""}${negatives.has(Math.floor(s.start)) ? " seg-negative" : ""}`}>
              <button className="link-button inline" onClick={() => seek(s.start)}>[{mmss(s.start)}]</button>
              <b>{roles[s.speaker] ?? s.speaker}</b>：{s.text}
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
