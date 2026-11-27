import React, { useState } from "react";
import { TrajectoryAlert } from "../types";

interface Props {
  trajectories: TrajectoryAlert[];
  onOpenPdfPage: (filename: string, page: number, context: string) => void;
}

export const BiomarkerTrendsCard: React.FC<Props> = ({ trajectories, onOpenPdfPage }) => {
  const [showSecondary, setShowSecondary] = useState(false);

  const primaryKeys = new Set(["hba1c", "creatinine"]);
  const primary = trajectories.filter((t) => primaryKeys.has(t.canonical_key));
  const secondary = trajectories.filter((t) => !primaryKeys.has(t.canonical_key));
  const mainList = primary.length > 0 ? primary : trajectories.slice(0, 2);
  const extraList = primary.length > 0 ? secondary : trajectories.slice(2);

  return (
    <div className="clean-card">
      <div className="card-title-row">
        <span className="card-kicker">📈 18-Month Lab Trends (Units Standardized Automatically)</span>
        <span className="soft-badge badge-blue">Tap any point to see original PDF page</span>
      </div>

      <div className="charts-2col">
        {mainList.map((t) => (
          <SingleTrajectoryTile key={t.canonical_key} trajectory={t} onOpenPdfPage={onOpenPdfPage} />
        ))}
      </div>

      {extraList.length > 0 && (
        <div className="expand-more-labs">
          <button
            type="button"
            className="text-toggle-btn"
            onClick={() => setShowSecondary((prev) => !prev)}
          >
            {showSecondary
              ? "Hide additional lab trends ▲"
              : `Show ${extraList.length} more lab trends (Kidney eGFR, Ferritin Iron, Hemoglobin, Fasting Sugar) ▼`}
          </button>
          {showSecondary && (
            <div className="charts-2col" style={{ marginTop: 12 }}>
              {extraList.map((t) => (
                <SingleTrajectoryTile key={t.canonical_key} trajectory={t} onOpenPdfPage={onOpenPdfPage} />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

const SingleTrajectoryTile: React.FC<{
  trajectory: TrajectoryAlert;
  onOpenPdfPage: (filename: string, page: number, context: string) => void;
}> = ({ trajectory: t, onOpenPdfPage }) => {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const W = 360;
  const H = 132;
  const padL = 30;
  const padR = 24;
  const padT = 24;
  const padB = 26;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const vals = t.points.map((p) => p.value);
  const all = [...vals];
  if (t.ref_low !== null && t.ref_low !== undefined) all.push(t.ref_low);
  if (t.ref_high !== null && t.ref_high !== undefined) all.push(t.ref_high);
  let minV = Math.min(...all);
  let maxV = Math.max(...all);
  const span = Math.max(maxV - minV, 0.2);
  minV -= span * 0.22;
  maxV += span * 0.26;

  const xOf = (i: number) =>
    t.points.length === 1 ? padL + plotW / 2 : padL + (i / (t.points.length - 1)) * plotW;
  const yOf = (v: number) => padT + plotH - ((v - minV) / (maxV - minV)) * plotH;

  const bTop = Math.max(padT, Math.min(padT + plotH, yOf(t.ref_high ?? maxV)));
  const bBot = Math.max(padT, Math.min(padT + plotH, yOf(t.ref_low ?? minV)));
  const lineColor =
    t.severity === "critical" ? "#c5221f" : t.severity === "warning" ? "#b06000" : "#137333";
  const badgeCls =
    t.severity === "critical" ? "badge-red" : t.severity === "warning" ? "badge-amber" : "badge-green";
  const poly = t.points.map((p, i) => `${xOf(i).toFixed(1)},${yOf(p.value).toFixed(1)}`).join(" ");

  const hoveredPoint = hoveredIdx !== null ? t.points[hoveredIdx] : null;

  return (
    <div className="chart-tile">
      <div className="chart-tile-head">
        <div>
          <span className="chart-name">
            {t.display_name} ({t.standard_unit})
          </span>
          <span className="chart-normal-note">Normal range: {t.ref_label}</span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
          <span className={`soft-badge ${badgeCls}`}>{t.badge_text}</span>
          <button
            type="button"
            className="page-link-pill"
            onClick={() => onOpenPdfPage(t.latest_pdf, t.latest_page, t.display_name)}
          >
            Page {t.latest_page}
          </button>
        </div>
      </div>

      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: "auto", display: "block" }}>
        <rect
          x={padL}
          y={bTop}
          width={plotW}
          height={Math.max(0, bBot - bTop)}
          fill="#e6f4ea"
          rx={5}
        />
        <polyline
          fill="none"
          stroke={lineColor}
          strokeWidth={2.6}
          strokeLinecap="round"
          strokeLinejoin="round"
          points={poly}
        />
        {t.points.map((p, i) => {
          const cx = xOf(i);
          const cy = yOf(p.value);
          const ptColor = p.status === "normal" ? "#137333" : lineColor;
          return (
            <g
              key={`${p.date}-${i}`}
              style={{ cursor: "pointer" }}
              onMouseEnter={() => setHoveredIdx(i)}
              onMouseLeave={() => setHoveredIdx(null)}
              onClick={() =>
                onOpenPdfPage(p.pdf_filename, p.page_number, `${p.display_name} (${p.month_label})`)
              }
            >
              <circle cx={cx} cy={cy} r={11} fill="transparent" />
              <circle
                cx={cx}
                cy={cy}
                r={hoveredIdx === i ? 6.5 : 5}
                fill={ptColor}
                stroke="#ffffff"
                strokeWidth={2}
              />
              <text
                x={cx}
                y={cy - 9}
                textAnchor="middle"
                fontSize={11}
                fontWeight={700}
                fill="#1f1f1f"
              >
                {p.value}
                {t.standard_unit === "%" ? "%" : ""}
              </text>
              <text x={cx} y={H - 6} textAnchor="middle" fontSize={10} fill="#747775">
                {p.month_label}
              </text>
            </g>
          );
        })}
      </svg>

      <div className="chart-hover-caption">
        {hoveredPoint ? (
          <span>
            <strong>{hoveredPoint.month_label}</strong> ({hoveredPoint.lab_name}):{" "}
            {hoveredPoint.value} {hoveredPoint.unit}
            {hoveredPoint.unit_converted
              ? ` • Converted from ${hoveredPoint.raw_value} ${hoveredPoint.raw_unit}`
              : ""}{" "}
            — Click for Page {hoveredPoint.page_number}
          </span>
        ) : (
          <span>Hover any reading to inspect lab name &amp; unit conversion</span>
        )}
      </div>
    </div>
  );
};
