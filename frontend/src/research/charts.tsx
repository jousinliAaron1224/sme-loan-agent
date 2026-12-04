// 圖表（F-165）：後端 make_chart 給規格，前端用 SVG 畫（README 第 3 節：不加圖表套件）。
// 色票：類別色依固定順序（藍、橘、綠），通過色盲分離檢查；對比不足的用「看表格」與 hover 數值補足。
// 第五份 F-348／F-349／F-373：不顯示圖表代碼與檔案路徑；名稱經 displayText（「示範」字樣不顯示）。
import { useState } from "react";
import { displayName, displayText } from "../lib/displayText";
import type { ChartSpec } from "./types";

/** 資料來源若是檔案路徑（data/….json），畫面上寫中文名稱 */
const sourceLabel = (src: string) => (/[/\\]|\.json|market_monthly/.test(src) ? "本行月報酬資料" : displayText(src));

const SERIES = ["#257de0", "#f47230", "#00b894"];
const fmt = (v: number, unit: string) => `${v > 0 ? "+" : ""}${v.toFixed(unit === "σ" ? 2 : 1)}${unit}`;

function niceRange(values: number[], threshold?: number): [number, number] {
  let lo = Math.min(0, ...values, threshold !== undefined ? -threshold : 0);
  let hi = Math.max(0, ...values, threshold ?? 0);
  const pad = (hi - lo) * 0.08 || 1;
  lo = lo < 0 ? lo - pad : lo;
  hi += pad;
  return [lo, hi];
}

function Legend({ spec }: { spec: ChartSpec }) {
  if (spec.series.length < 2) return null;
  return (
    <div className="rs-legend">
      {spec.series.map((s, i) => (
        <span key={s.name}><i style={{ background: SERIES[i] }} />{s.name}</span>
      ))}
    </div>
  );
}

/** 橫向（分組）長條：類別在左，零線分正負 */
function BarChart({ spec }: { spec: ChartSpec }) {
  const [hover, setHover] = useState<{ i: number; s: number } | null>(null);
  const n = spec.x_labels.length;
  const k = spec.series.length;
  const barH = k > 1 ? 7 : 12;
  const rowH = barH * k + 2 * (k - 1) + 8;
  const left = 104;
  const right = 52;
  const width = 460;
  const top = 6;
  const height = top + n * rowH + 22;
  const threshold = spec.unit === "σ" ? 2 : undefined;
  const [lo, hi] = niceRange(spec.series.flatMap((s) => s.values), threshold);
  const x = (v: number) => left + ((v - lo) / (hi - lo)) * (width - left - right);
  const ticks = [lo, 0, hi].filter((v, i, a) => a.indexOf(v) === i);
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="rs-svg" role="img" aria-label={spec.title}>
      {threshold !== undefined && (
        <g>
          <line x1={x(threshold)} x2={x(threshold)} y1={top} y2={top + n * rowH} className="rs-threshold" />
          <text x={x(threshold)} y={height - 6} className="rs-axis" textAnchor="middle">門檻 {threshold}σ</text>
        </g>
      )}
      <line x1={x(0)} x2={x(0)} y1={top} y2={top + n * rowH} className="rs-zero" />
      {ticks.filter((t) => t !== 0).map((t) => (
        <text key={t} x={x(t)} y={height - 6} className="rs-axis" textAnchor="middle">{t.toFixed(0)}{spec.unit}</text>
      ))}
      {spec.x_labels.map((label, i) => {
        const y0 = top + i * rowH + 4;
        return (
          <g key={label}>
            <text x={left - 6} y={y0 + (rowH - 8) / 2 + 4} className="rs-label" textAnchor="end">{label}</text>
            {spec.series.map((s, j) => {
              const v = s.values[i];
              const y = y0 + j * (barH + 2);
              const x1 = x(Math.min(0, v));
              const w = Math.max(1, Math.abs(x(v) - x(0)));
              const on = hover?.i === i && hover.s === j;
              return (
                <g key={s.name} onMouseEnter={() => setHover({ i, s: j })} onMouseLeave={() => setHover(null)}>
                  <rect x={left} y={y - 1} width={width - left - right} height={barH + 2} fill="transparent" />
                  <rect x={x1} y={y} width={w} height={barH} rx={2} fill={SERIES[j]} opacity={hover && !on ? 0.45 : 1} />
                  {(on || k === 1) && (
                    <text x={v >= 0 ? x(v) + 4 : x(v) - 4} y={y + barH - 1} className="rs-val" textAnchor={v >= 0 ? "start" : "end"}>
                      {fmt(v, spec.unit)}
                    </text>
                  )}
                </g>
              );
            })}
          </g>
        );
      })}
    </svg>
  );
}

/** 折線：月份在 x 軸；滑過顯示該月各線數值；線尾直接標名稱 */
function LineChart({ spec }: { spec: ChartSpec }) {
  const [hi_, setHi] = useState<number | null>(null);
  const width = 460;
  const height = 200;
  const left = 34;
  const right = 78;
  const top = 10;
  const bottom = 24;
  const n = spec.x_labels.length;
  const [lo, hi] = niceRange(spec.series.flatMap((s) => s.values));
  const x = (i: number) => left + (i / (n - 1)) * (width - left - right);
  const y = (v: number) => top + (1 - (v - lo) / (hi - lo)) * (height - top - bottom);
  const step = Math.max(1, Math.round(n / 4));
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="rs-svg" role="img" aria-label={spec.title} onMouseLeave={() => setHi(null)}>
      {[lo, 0, hi].map((t) => (
        <g key={t}>
          <line x1={left} x2={width - right} y1={y(t)} y2={y(t)} className={t === 0 ? "rs-zero" : "rs-grid"} />
          <text x={left - 4} y={y(t) + 4} className="rs-axis" textAnchor="end">{t.toFixed(0)}</text>
        </g>
      ))}
      {spec.x_labels.map((l, i) => (i % step === 0 || i === n - 1 ? <text key={l} x={x(i)} y={height - 6} className="rs-axis" textAnchor="middle">{l}</text> : null))}
      {spec.series.map((s, j) => (
        <g key={s.name}>
          <polyline points={s.values.map((v, i) => `${x(i)},${y(v)}`).join(" ")} fill="none" stroke={SERIES[j]} strokeWidth={2} strokeLinejoin="round" />
          <text x={x(n - 1) + 6} y={y(s.values[n - 1]) + 4} className="rs-label">{s.name} {fmt(s.values[n - 1], spec.unit)}</text>
        </g>
      ))}
      {hi_ !== null && (
        <g>
          <line x1={x(hi_)} x2={x(hi_)} y1={top} y2={height - bottom} className="rs-cross" />
          {spec.series.map((s, j) => (
            <circle key={s.name} cx={x(hi_)} cy={y(s.values[hi_])} r={4} fill={SERIES[j]} stroke="#fff" strokeWidth={2} />
          ))}
          <g transform={`translate(${Math.min(x(hi_) + 8, width - right - 110)},${top + 2})`}>
            <rect width={110} height={16 + spec.series.length * 14} rx={4} className="rs-tip" />
            <text x={6} y={13} className="rs-tip-t">{spec.x_labels[hi_]}</text>
            {spec.series.map((s, j) => (
              <text key={s.name} x={6} y={27 + j * 14} className="rs-tip-t">
                <tspan fill={SERIES[j]}>■</tspan> {s.name} {fmt(s.values[hi_], spec.unit)}
              </text>
            ))}
          </g>
        </g>
      )}
      {spec.x_labels.map((l, i) => (
        <rect key={l} x={x(i) - (width - left - right) / (2 * (n - 1))} y={top} width={(width - left - right) / (n - 1)} height={height - top - bottom}
          fill="transparent" onMouseEnter={() => setHi(i)} />
      ))}
    </svg>
  );
}

export function Chart({ spec: raw }: { spec: ChartSpec }) {
  const [table, setTable] = useState(false);
  const spec: ChartSpec = { ...raw, title: displayText(raw.title), x_labels: raw.x_labels.map(displayName),
    series: raw.series.map((x) => ({ ...x, name: displayName(x.name) })) };
  return (
    <figure className="rs-chart">
      <figcaption>
        {spec.title}
        <button className="rs-link" onClick={() => setTable((t) => !t)}>{table ? "看圖" : "看表格"}</button>
      </figcaption>
      <Legend spec={spec} />
      {table ? (
        <table className="rs-table">
          <thead>
            <tr><th />{spec.series.map((s) => <th key={s.name}>{s.name}</th>)}</tr>
          </thead>
          <tbody>
            {spec.x_labels.map((l, i) => (
              <tr key={l}><td>{l}</td>{spec.series.map((s) => <td key={s.name}>{fmt(s.values[i], spec.unit)}</td>)}</tr>
            ))}
          </tbody>
        </table>
      ) : spec.type === "line" ? <LineChart spec={spec} /> : <BarChart spec={spec} />}
      <div className="rs-chart-src">資料：{sourceLabel(spec.source)}・基準日 {spec.as_of}</div>
    </figure>
  );
}
