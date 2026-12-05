import React, { useMemo, useState } from "react";
import { Calendar, FileSearch, FileText, Filter, Layers } from "lucide-react";

export interface DetectedDocMeta {
  filename: string;
  doc_type?: string;
  lab_name?: string;
  report_date?: string;
  observation_count?: number;
  classification?: {
    doc_type?: string;
    doc_type_confidence?: number;
    document_date?: string;
    facility_or_lab?: string;
    brief_title?: string;
  };
}

interface Props {
  documents: DetectedDocMeta[];
  onOpenPdfPage: (filename: string, page: number, context?: string) => void;
}

const TYPE_META: Record<string, { label: string; color: string; bg: string }> = {
  lab_report: { label: "Lab Report", color: "#174ea6", bg: "#e8f0fe" },
  prescription: { label: "Prescription (Rx)", color: "#b06000", bg: "#fef7e0" },
  imaging_scan: { label: "Imaging / Scan", color: "#7627bb", bg: "#f3e8fd" },
  consult_summary: { label: "Consult / Discharge", color: "#137333", bg: "#e6f4ea" },
  other: { label: "Other Document", color: "#5f6368", bg: "#f1f3f4" },
};

export const ReportOrganizerCard: React.FC<Props> = ({ documents, onOpenPdfPage }) => {
  const [activeFilter, setActiveFilter] = useState<string>("all");

  const normalizedDocs = useMemo(() => {
    return (documents || [])
      .map((d) => {
        const dtype = d.doc_type || d.classification?.doc_type || "lab_report";
        const date = d.report_date || d.classification?.document_date || "";
        const facility = d.lab_name || d.classification?.facility_or_lab || "Uploaded Clinical Record";
        const title = d.classification?.brief_title || d.filename;
        const conf = d.classification?.doc_type_confidence;
        return {
          ...d,
          resolvedType: dtype,
          resolvedDate: date,
          resolvedFacility: facility,
          resolvedTitle: title,
          confidencePct: typeof conf === "number" ? Math.round(conf * 100) : 95,
        };
      })
      .sort((a, b) => (a.resolvedDate || "9999").localeCompare(b.resolvedDate || "9999"));
  }, [documents]);

  if (normalizedDocs.length === 0) return null;

  const counts = normalizedDocs.reduce<Record<string, number>>((acc, d) => {
    acc[d.resolvedType] = (acc[d.resolvedType] || 0) + 1;
    return acc;
  }, {});

  const filtered =
    activeFilter === "all"
      ? normalizedDocs
      : normalizedDocs.filter((d) => d.resolvedType === activeFilter);

  return (
    <div className="clean-card organizer-card">
      <div className="card-title-row" style={{ marginBottom: 10 }}>
        <span className="card-kicker" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <Layers size={15} color="#1a73e8" />
          Structured Report Detection &amp; Chronological Organization ({normalizedDocs.length} Files)
        </span>
        <span className="soft-badge badge-green">Auto-Classified • Oldest → Newest</span>
      </div>

      <div className="organizer-filter-bar">
        <Filter size={13} color="#5f6368" />
        <button
          type="button"
          className={`org-filter-pill ${activeFilter === "all" ? "active" : ""}`}
          onClick={() => setActiveFilter("all")}
        >
          All ({normalizedDocs.length})
        </button>
        {Object.entries(counts).map(([typeKey, cnt]) => {
          const meta = TYPE_META[typeKey] || TYPE_META.other;
          return (
            <button
              key={typeKey}
              type="button"
              className={`org-filter-pill ${activeFilter === typeKey ? "active" : ""}`}
              onClick={() => setActiveFilter(typeKey)}
            >
              {meta.label} ({cnt})
            </button>
          );
        })}
      </div>

      <div className="organizer-timeline">
        {filtered.map((doc, idx) => {
          const meta = TYPE_META[doc.resolvedType] || TYPE_META.other;
          return (
            <div key={`${doc.filename}-${idx}`} className="organizer-row">
              <div className="organizer-date-col">
                <Calendar size={13} color="#5f6368" />
                <span>{doc.resolvedDate || "Date Undetected"}</span>
              </div>
              <div className="organizer-main-col">
                <div className="organizer-top-line">
                  <span
                    className="organizer-type-tag"
                    style={{ background: meta.bg, color: meta.color }}
                  >
                    {meta.label} • {doc.confidencePct}%
                  </span>
                  <strong className="organizer-doc-title">{doc.resolvedTitle}</strong>
                </div>
                <div className="organizer-sub-line">
                  <FileText size={12} /> {doc.resolvedFacility} • File: {doc.filename}
                  {typeof doc.observation_count === "number" && doc.observation_count > 0
                    ? ` • ${doc.observation_count} extracted values`
                    : ""}
                </div>
              </div>
              <button
                type="button"
                className="page-link-pill"
                onClick={() => onOpenPdfPage(doc.filename, 1, doc.resolvedTitle)}
              >
                <FileSearch size={13} style={{ verticalAlign: "text-bottom", marginRight: 4 }} />
                Inspect
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
};
