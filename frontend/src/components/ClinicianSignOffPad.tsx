import React, { useEffect, useRef, useState } from "react";
import { ApprovalProposal, CivicContext } from "../types";

interface Props {
  sessionId: string;
  proposal: ApprovalProposal;
  civicContext?: CivicContext | null;
  onOpenPdfPage: (filename: string, page: number, context: string) => void;
  onApproved: (pdfExportUrl: string, signedBy: string) => void;
}

interface OrderItem {
  label: string;
  reason: string;
  isCustom?: boolean;
}

const AutoGrowTextarea: React.FC<{
  value: string;
  onChange: (val: string) => void;
  placeholder?: string;
}> = ({ value, onChange, placeholder }) => {
  const ref = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.max(el.scrollHeight + 4, 72)}px`;
  }, [value]);

  return (
    <textarea
      ref={ref}
      className="autogrow-textarea"
      value={value}
      placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
    />
  );
};

export const ClinicianSignOffPad: React.FC<Props> = ({
  sessionId,
  proposal,
  civicContext,
  onOpenPdfPage,
  onApproved,
}) => {
  const [orderList, setOrderList] = useState<OrderItem[]>(() =>
    (proposal.recommendedOrders || []).map((o) => ({
      label: o.label,
      reason: o.reason,
    }))
  );
  const [selectedOrders, setSelectedOrders] = useState<Record<string, boolean>>(() =>
    Object.fromEntries((proposal.recommendedOrders || []).map((o) => [o.label, true]))
  );
  const [customOrderInput, setCustomOrderInput] = useState("");

  const [subjective, setSubjective] = useState(proposal.soapNote.subjective || "");
  const [objective, setObjective] = useState(proposal.soapNote.objective || "");
  const [assessment, setAssessment] = useState(proposal.soapNote.assessment || "");
  const [plan, setPlan] = useState(proposal.soapNote.plan || "");
  const [hospitalName, setHospitalName] = useState(
    civicContext?.facility_name || "BBMP Namma Clinic — Rajarajeshwari Nagar"
  );
  useEffect(() => {
    if (civicContext?.facility_name) {
      setHospitalName(civicContext.facility_name);
    }
  }, [civicContext?.facility_name]);
  const [doctorName, setDoctorName] = useState("");
  const [doctorReg, setDoctorReg] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [signedBy, setSignedBy] = useState<string | null>(null);
  const [pdfUrl, setPdfUrl] = useState<string | null>(null);
  const [auditSummary, setAuditSummary] = useState<{
    signedAt: string;
    editedFields: string[];
    removedOrders: string[];
  } | null>(null);
  const [feedback, setFeedback] = useState<{ text: string; isError: boolean } | null>(null);
  const [patientLang, setPatientLang] = useState<string>(
    proposal.detectedLanguage && proposal.detectedLanguage !== "None provided"
      ? proposal.detectedLanguage
      : "Kannada"
  );
  const [generatingAudio, setGeneratingAudio] = useState(false);
  const [takehomeAudio, setTakehomeAudio] = useState<{
    language: string;
    scriptText: string;
    audioUrl: string | null;
  } | null>(null);

  const handleGeneratePatientVoice = async () => {
    setGeneratingAudio(true);
    try {
      const approvedOrders = Object.entries(selectedOrders)
        .filter(([, checked]) => checked)
        .map(([label]) => label);
      const res = await fetch("/api/agent/patient-audio", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          target_language: patientLang,
          approved_orders: approvedOrders,
          soap_note: { subjective, objective, assessment, plan },
        }),
      });
      const out = await res.json();
      if (!res.ok) throw new Error(out.detail || "Could not generate patient voice summary");
      setTakehomeAudio({
        language: out.language,
        scriptText: out.scriptText,
        audioUrl: out.audioUrl ? `${out.audioUrl}?t=${Date.now()}` : null,
      });
    } catch (err: any) {
      setFeedback({ text: err.message, isError: true });
    } finally {
      setGeneratingAudio(false);
    }
  };

  const handleAddCustomOrder = () => {
    const clean = customOrderInput.trim();
    if (!clean) return;
    if (!orderList.some((o) => o.label.toLowerCase() === clean.toLowerCase())) {
      setOrderList((prev) => [
        ...prev,
        { label: clean, reason: "Added by attending doctor", isCustom: true },
      ]);
    }
    setSelectedOrders((prev) => ({ ...prev, [clean]: true }));
    setCustomOrderInput("");
  };

  const handleApprove = async () => {
    if (!doctorName.trim() || !confirmed) {
      setFeedback({
        text: "Please enter the reviewing doctor's name and tick the confirmation box first.",
        isError: true,
      });
      return;
    }

    const approvedOrders = orderList
      .filter((o) => selectedOrders[o.label])
      .map((o) => o.label);

    const res = await fetch("/api/agent/approve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        hospital_name: hospitalName.trim() || "ConsultSync Outpatient Medical Center",
        clinician_name: doctorName.trim(),
        clinician_reg_id: doctorReg.trim(),
        attested: true,
        approved_orders: approvedOrders,
        soap_note: { subjective, objective, assessment, plan },
      }),
    });

    const out = await res.json();
    if (!res.ok) {
      setFeedback({ text: out.detail || "Could not generate consultation PDF.", isError: true });
      return;
    }

    const stampedUrl = `${out.pdfExportUrl}?t=${Date.now()}`;
    setSignedBy(out.signedBy);
    setPdfUrl(out.pdfExportUrl);
    if (out.auditTrail) {
      setAuditSummary({
        signedAt: out.auditTrail.signedAt,
        editedFields: out.auditTrail.editedSoapFields || [],
        removedOrders: out.auditTrail.removedOrders || [],
      });
    }
    setFeedback({
      text: "Approved! Your clean black-and-white hospital consultation PDF is ready.",
      isError: false,
    });
    onApproved(stampedUrl, out.signedBy);
  };

  const chrono = proposal.chronologicalHistory || [];
  const suggestions = proposal.possibleSuggestions || [];

  return (
    <div className={`clean-card review-pad-card ${signedBy ? "signed" : ""}`}>
      <div className="card-title-row">
        <span className="card-kicker">📝 Medical History, Clinical Verdict &amp; Doctor's Sign-Off</span>
        <span className={`soft-badge ${signedBy ? "badge-green" : "badge-amber"}`}>
          {signedBy ? `✓ Approved by ${signedBy}` : "Doctor Makes Primary Decision"}
        </span>
      </div>

      {/* Chronological Medical History */}
      {chrono.length > 0 && (
        <div className="pad-section">
          <div className="section-subtitle">Chronological Medical History (Oldest → Latest)</div>
          <div className="chrono-list">
            {chrono.map((item, idx) => (
              <div className="chrono-row" key={idx}>
                <span className="chrono-date">{item.date}</span>
                <span className="chrono-cat">{item.category}</span>
                <span className="chrono-text">{item.event}</span>
                {item.pdf_filename && (
                  <button
                    type="button"
                    className="page-link-pill"
                    onClick={() =>
                      onOpenPdfPage(item.pdf_filename, item.page_number || 1, item.category)
                    }
                  >
                    p.{item.page_number || 1}
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Final Pre-Visit Verdict */}
      <div className="pad-section">
        <div className="section-subtitle">Pre-Visit Clinical Verdict</div>
        <div className="headline-banner">{proposal.finalVerdict || proposal.headline}</div>
      </div>

      {/* Possible Suggestions */}
      {suggestions.length > 0 && (
        <div className="pad-section">
          <div className="section-subtitle">
            Possible Suggestions for Doctor&apos;s Consideration (To Avoid Unnecessary Tests / Bills)
          </div>
          <ul className="suggestions-ul">
            {suggestions.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Guideline References */}
      {(proposal.guidelinePrompts || []).length > 0 && (
        <div className="clinical-guidance-list">
          {proposal.guidelinePrompts.map((gp, idx) => (
            <div className="guidance-row" key={idx}>
              <div className="guidance-row-top">
                <span className="guidance-source">{gp.guideline_body}</span>
                <button
                  type="button"
                  className="page-link-pill"
                  onClick={() => onOpenPdfPage(gp.pdf_filename, gp.page_number, gp.guideline_body)}
                >
                  📄 View Report • Page {gp.page_number}
                </button>
              </div>
              <strong style={{ display: "block", fontSize: "0.9rem", marginBottom: 2 }}>
                {gp.prompt_text}
              </strong>
              <span style={{ fontSize: "0.82rem", color: "#444746" }}>{gp.rationale}</span>
            </div>
          ))}
        </div>
      )}

      {/* Optional Follow-Up Tests + Custom Doctor Input */}
      <div className="pad-section">
        <div className="section-subtitle">
          Optional Follow-Up Tests &amp; Orders (Select ONLY what is necessary, or add your own)
        </div>
        <div className="clean-orders-grid">
          {orderList.map((o) => (
            <label
              className={`clean-order-item ${o.isCustom ? "custom-order-item" : ""}`}
              key={o.label}
            >
              <input
                type="checkbox"
                checked={!!selectedOrders[o.label]}
                onChange={(e) =>
                  setSelectedOrders((prev) => ({ ...prev, [o.label]: e.target.checked }))
                }
              />
              <div>
                <strong>{o.label}</strong>
                <div style={{ fontSize: "0.78rem", color: "#747775" }}>{o.reason}</div>
              </div>
            </label>
          ))}
        </div>

        <div className="custom-order-bar">
          <input
            type="text"
            value={customOrderInput}
            placeholder="Add custom follow-up test, medication, or doctor's instruction..."
            onChange={(e) => setCustomOrderInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                handleAddCustomOrder();
              }
            }}
          />
          <button
            type="button"
            className="tonal-btn"
            disabled={!customOrderInput.trim()}
            onClick={handleAddCustomOrder}
          >
            + Add Order
          </button>
        </div>
      </div>

      {/* Spacious, Auto-Expanding Consultation Note (Zero Cramped Scrollboxes!) */}
      <div className="pad-section">
        <div className="section-subtitle">
          Doctor&apos;s Primary Assessment &amp; Consultation Note (Editable)
        </div>
        <div className="clean-soap-stack">
          <div className="soap-field-card">
            <label>Patient History / Symptoms</label>
            <AutoGrowTextarea value={subjective} onChange={setSubjective} />
          </div>
          <div className="soap-field-card">
            <label>Key Findings</label>
            <AutoGrowTextarea value={objective} onChange={setObjective} />
          </div>
          <div className="soap-field-card">
            <label>Doctor&apos;s Clinical Impression</label>
            <AutoGrowTextarea value={assessment} onChange={setAssessment} />
          </div>
          <div className="soap-field-card">
            <label>Doctor&apos;s Primary Plan</label>
            <AutoGrowTextarea value={plan} onChange={setPlan} />
          </div>
        </div>
      </div>

      <div className="doctor-sign-inputs-3">
        <input
          type="text"
          placeholder="Hospital / Clinic Name"
          value={hospitalName}
          onChange={(e) => setHospitalName(e.target.value)}
        />
        <input
          type="text"
          placeholder="Reviewing Doctor's Name (e.g., Dr. A. Mehta)"
          value={doctorName}
          onChange={(e) => setDoctorName(e.target.value)}
        />
        <input
          type="text"
          placeholder="Registration No. (optional)"
          value={doctorReg}
          onChange={(e) => setDoctorReg(e.target.value)}
        />
      </div>

      <label className="confirm-check-line">
        <input
          type="checkbox"
          checked={confirmed}
          onChange={(e) => setConfirmed(e.target.checked)}
        />
        <span>
          I have reviewed the patient&apos;s chronological medical history and approve this primary clinical plan.
        </span>
      </label>

      <div className="sign-btn-row">
        <button type="button" className="google-blue-btn" onClick={handleApprove}>
          ✓ Approve &amp; Generate Hospital PDF
        </button>
        {pdfUrl && (
          <a
            href={`${pdfUrl}?download=true`}
            className="ghost-btn"
            style={{ textDecoration: "none" }}
          >
            📄 Download B&amp;W Consultation PDF
          </a>
        )}
        {feedback && (
          <span
            style={{
              fontSize: "0.84rem",
              color: feedback.isError ? "#c5221f" : "#137333",
              fontWeight: 500,
            }}
          >
            {feedback.text}
          </span>
        )}
      </div>

      {signedBy && auditSummary && (
        <div
          style={{
            marginTop: 12,
            padding: "8px 12px",
            borderRadius: 10,
            background: "#f1f3f4",
            fontSize: "0.78rem",
            color: "#3c4043",
          }}
        >
          <strong>Sign-Off Audit Trail:</strong> Signed by {signedBy} at {auditSummary.signedAt} •{" "}
          {auditSummary.editedFields.length > 0
            ? `Doctor edited SOAP fields: ${auditSummary.editedFields.join(", ")}`
            : "AI draft accepted as-is"}
          {auditSummary.removedOrders.length > 0
            ? ` • Deselected ${auditSummary.removedOrders.length} suggested order(s)`
            : ""}
        </div>
      )}

      {signedBy && (
        <div className="patient-voice-out-box">
          <div className="patient-voice-out-head">
            <strong>🔊 Send Spoken Take-Home Care Plan to Patient</strong>
            <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <select
                className="clean-select"
                style={{ width: "auto" }}
                value={patientLang}
                onChange={(e) => setPatientLang(e.target.value)}
              >
                <option value="Hindi">Hindi</option>
                <option value="Tamil">Tamil</option>
                <option value="Telugu">Telugu</option>
                <option value="Marathi">Marathi</option>
                <option value="Bengali">Bengali</option>
                <option value="Kannada">Kannada</option>
                <option value="English">English</option>
              </select>
              <button
                type="button"
                className="tonal-btn"
                disabled={generatingAudio}
                onClick={handleGeneratePatientVoice}
              >
                {generatingAudio ? "Generating Audio..." : `🎙 Generate ${patientLang} Voice Summary`}
              </button>
            </div>
          </div>
          {takehomeAudio && (
            <div style={{ marginTop: 10 }}>
              <p style={{ margin: "0 0 8px", fontSize: "0.86rem", color: "#202124" }}>
                “{takehomeAudio.scriptText}”
              </p>
              {takehomeAudio.audioUrl && (
                <audio controls src={takehomeAudio.audioUrl} style={{ width: "100%", height: 36 }} />
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
