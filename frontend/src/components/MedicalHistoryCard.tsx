import React, { useState } from "react";
import { CompiledMedicalHistory } from "../types";
import { friendlyReportShort } from "../utils";

interface Props {
  history: CompiledMedicalHistory;
  onOpenPdfPage: (filename: string, page: number, context: string) => void;
}

type HistoryTab = "conditions" | "medications" | "imaging" | "consults";

export const MedicalHistoryCard: React.FC<Props> = ({ history, onOpenPdfPage }) => {
  const conditions = history.conditions || [];
  const allergies = history.allergies || [];
  const procedures = history.procedures || [];
  const medications = history.medications || [];
  const safetyAlerts = history.safety_alerts || [];
  const needsVerification = history.needs_verification_docs || [];
  const imaging = history.imaging_reports || [];
  const consults = history.consultations || [];

  const [showAllAlerts, setShowAllAlerts] = useState(false);
  const visibleAlerts = showAllAlerts ? safetyAlerts : safetyAlerts.slice(0, 3);

  const hasContent =
    conditions.length > 0 ||
    allergies.length > 0 ||
    medications.length > 0 ||
    imaging.length > 0 ||
    consults.length > 0 ||
    safetyAlerts.length > 0 ||
    needsVerification.length > 0;

  const defaultTab: HistoryTab =
    medications.length > 0
      ? "medications"
      : imaging.length > 0
        ? "imaging"
        : consults.length > 0
          ? "consults"
          : "conditions";

  const [activeTab, setActiveTab] = useState<HistoryTab>(defaultTab);

  if (!hasContent) return null;

  return (
    <div className="clean-card" style={{ marginBottom: 14 }}>
      <div className="card-title-row">
        <span className="card-kicker">🗂 Compiled Longitudinal Medical History</span>
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {safetyAlerts.length > 0 && (
            <span className="soft-badge badge-red">
              ⚠ {safetyAlerts.length} Cross-Record Safety Alert{safetyAlerts.length > 1 ? "s" : ""}
            </span>
          )}
          <span className="soft-badge badge-blue">
            {medications.length} Meds • {imaging.length} Scans • {consults.length} Consults
          </span>
        </div>
      </div>

      {/* Low-Legibility Quarantine Banner (Never Silently Used in Drift Math) */}
      {needsVerification.length > 0 && (
        <div className="safety-alerts-box">
          {needsVerification.map((doc, idx) => (
            <div key={idx} className="safety-alert-row warning">
              <div className="safety-alert-top">
                <strong>
                  🔍 Needs Human Verification: {friendlyReportShort(doc.filename)} (Legibility{" "}
                  {Math.round(doc.legibility_prob * 100)}%)
                </strong>
                <button
                  type="button"
                  className="page-link-pill"
                  onClick={() => onOpenPdfPage(doc.filename, 1, "Low-legibility scan")}
                >
                  📄 Inspect Original
                </button>
              </div>
              <p style={{ margin: "4px 0 0", fontSize: "0.82rem", color: "#3c4043" }}>{doc.reason}</p>
            </div>
          ))}
        </div>
      )}

      {/* Tiered, Guideline-Cited Cross-Document Safety Alerts (Top 3 by default to prevent alert fatigue) */}
      {safetyAlerts.length > 0 && (
        <div className="safety-alerts-box">
          {visibleAlerts.map((al, i) => (
            <div
              key={i}
              className={`safety-alert-row ${al.severity === "critical" ? "critical" : "warning"}`}
            >
              <div className="safety-alert-top">
                <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                  {al.tier && (
                    <span
                      className={`soft-badge ${
                        al.tier === "contraindicated"
                          ? "badge-red"
                          : al.tier === "review_dose"
                            ? "badge-amber"
                            : "badge-blue"
                      }`}
                      style={{ textTransform: "uppercase", fontSize: "0.68rem" }}
                    >
                      {al.tier.replace("_", " ")}
                    </span>
                  )}
                  <strong>⚠ {al.title}</strong>
                </div>
                {al.source_file && (
                  <button
                    type="button"
                    className="page-link-pill"
                    onClick={() => onOpenPdfPage(al.source_file, al.page_number || 1, al.title)}
                  >
                    📄 {friendlyReportShort(al.source_file)} • p.{al.page_number || 1}
                  </button>
                )}
              </div>
              <p style={{ margin: "4px 0 0", fontSize: "0.82rem", color: "#3c4043" }}>{al.detail}</p>
              {al.guideline_source && (
                <div style={{ marginTop: 4, fontSize: "0.74rem", color: "#5f6368", fontWeight: 500 }}>
                  Guideline Source: {al.guideline_source}
                </div>
              )}
            </div>
          ))}
          {safetyAlerts.length > 3 && (
            <button
              type="button"
              className="text-toggle-btn"
              style={{ alignSelf: "flex-start" }}
              onClick={() => setShowAllAlerts((prev) => !prev)}
            >
              {showAllAlerts
                ? "Show top 3 priority alerts only"
                : `Show ${safetyAlerts.length - 3} more lower-priority alert${safetyAlerts.length - 3 > 1 ? "s" : ""}`}
            </button>
          )}
        </div>
      )}

      {/* 4-Tab Structured Medical History Switcher */}
      <div className="history-tabs">
        <button
          type="button"
          className={`h-tab ${activeTab === "medications" ? "active" : ""}`}
          onClick={() => setActiveTab("medications")}
        >
          💊 Medications ({medications.length})
        </button>
        <button
          type="button"
          className={`h-tab ${activeTab === "imaging" ? "active" : ""}`}
          onClick={() => setActiveTab("imaging")}
        >
          🩻 Scans &amp; Imaging ({imaging.length})
        </button>
        <button
          type="button"
          className={`h-tab ${activeTab === "conditions" ? "active" : ""}`}
          onClick={() => setActiveTab("conditions")}
        >
          🩺 Conditions &amp; Allergies ({conditions.length + allergies.length})
        </button>
        <button
          type="button"
          className={`h-tab ${activeTab === "consults" ? "active" : ""}`}
          onClick={() => setActiveTab("consults")}
        >
          📋 Past Consults ({consults.length})
        </button>
      </div>

      <div className="history-tab-body">
        {activeTab === "medications" && (
          <div className="history-list">
            {medications.length === 0 ? (
              <div className="history-empty">No prescriptions uploaded yet.</div>
            ) : (
              medications.map((m, idx) => (
                <div className="history-item-row" key={idx}>
                  <div>
                    <strong>{m.drug_name}</strong>{" "}
                    <span style={{ color: "#444746", fontSize: "0.84rem" }}>
                      {m.dosage} {m.frequency}
                    </span>
                    <div style={{ display: "flex", gap: 6, marginTop: 4, flexWrap: "wrap" }}>
                      <span className={`soft-badge ${m.status === "stopped" ? "badge-amber" : "badge-green"}`}>
                        {m.status}
                      </span>
                      {m.dose_changed && (
                        <span className="soft-badge badge-amber">
                          Dose Changed: {(m.dose_history || []).join(" → ")}
                        </span>
                      )}
                      {m.prescriber && (
                        <span style={{ fontSize: "0.78rem", color: "#5f6368", alignSelf: "center" }}>
                          {m.prescriber} {m.date ? `• ${m.date}` : ""}
                        </span>
                      )}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="page-link-pill"
                    onClick={() => onOpenPdfPage(m.source_file, m.page_number || 1, m.drug_name)}
                  >
                    📄 {friendlyReportShort(m.source_file)} • p.{m.page_number || 1}
                  </button>
                </div>
              ))
            )}
          </div>
        )}

        {activeTab === "imaging" && (
          <div className="history-list">
            {imaging.length === 0 ? (
              <div className="history-empty">No ultrasound, CT, MRI, X-Ray, or ECG reports uploaded yet.</div>
            ) : (
              imaging.map((img, idx) => (
                <div className="history-item-row" key={idx}>
                  <div>
                    <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                      <span className="soft-badge badge-blue">{img.modality}</span>
                      <strong>{img.body_site || "Diagnostic Scan"}</strong>
                      {img.date && <span style={{ fontSize: "0.78rem", color: "#5f6368" }}>{img.date}</span>}
                    </div>
                    <p style={{ margin: "6px 0 4px", fontSize: "0.86rem", fontWeight: 500 }}>
                      Impression: {img.impression}
                    </p>
                    {(img.key_findings || []).length > 0 && (
                      <ul style={{ margin: "4px 0 0 16px", fontSize: "0.8rem", color: "#444746" }}>
                        {img.key_findings.map((kf, i) => (
                          <li key={i}>{kf}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                  <button
                    type="button"
                    className="page-link-pill"
                    onClick={() => onOpenPdfPage(img.source_file, img.page_number || 1, img.modality)}
                  >
                    📄 {friendlyReportShort(img.source_file)} • p.{img.page_number || 1}
                  </button>
                </div>
              ))
            )}
          </div>
        )}

        {activeTab === "conditions" && (
          <div className="history-list">
            {allergies.length > 0 && (
              <div className="allergy-strip">
                <strong>🚨 Known Allergies:</strong>{" "}
                {allergies.map((a) => a.allergen).join(", ")}
              </div>
            )}
            {conditions.length === 0 && procedures.length === 0 ? (
              <div className="history-empty">No chronic diagnoses or past procedures extracted yet.</div>
            ) : (
              <>
                {conditions.map((c, idx) => (
                  <div className="history-item-row" key={`c-${idx}`}>
                    <div>
                      <strong>{c.condition}</strong>
                      {c.first_documented && (
                        <span style={{ marginLeft: 8, fontSize: "0.78rem", color: "#5f6368" }}>
                          Documented: {c.first_documented}
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      className="page-link-pill"
                      onClick={() => onOpenPdfPage(c.source_file, c.page_number || 1, c.condition)}
                    >
                      📄 {friendlyReportShort(c.source_file)} • p.{c.page_number || 1}
                    </button>
                  </div>
                ))}
                {procedures.map((p, idx) => (
                  <div className="history-item-row" key={`p-${idx}`}>
                    <div>
                      <span className="soft-badge badge-amber" style={{ marginRight: 6 }}>
                        Procedure
                      </span>
                      <strong>{p.procedure}</strong>
                    </div>
                    <button
                      type="button"
                      className="page-link-pill"
                      onClick={() => onOpenPdfPage(p.source_file, p.page_number || 1, p.procedure)}
                    >
                      📄 {friendlyReportShort(p.source_file)} • p.{p.page_number || 1}
                    </button>
                  </div>
                ))}
              </>
            )}
          </div>
        )}

        {activeTab === "consults" && (
          <div className="history-list">
            {consults.length === 0 ? (
              <div className="history-empty">No prior consultation notes or discharge summaries uploaded yet.</div>
            ) : (
              consults.map((c, idx) => (
                <div className="history-item-row" key={idx}>
                  <div>
                    <strong>
                      {c.specialty || c.provider} ({c.encounter_type})
                    </strong>
                    {c.date && <span style={{ marginLeft: 8, fontSize: "0.78rem", color: "#5f6368" }}>{c.date}</span>}
                    <p style={{ margin: "4px 0 0", fontSize: "0.84rem", color: "#3c4043" }}>{c.summary}</p>
                  </div>
                  <button
                    type="button"
                    className="page-link-pill"
                    onClick={() => onOpenPdfPage(c.source_file, c.page_number || 1, c.specialty || "Consult")}
                  >
                    📄 {friendlyReportShort(c.source_file)} • p.{c.page_number || 1}
                  </button>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
};
