import React, { useEffect, useState } from "react";
import { Activity, Building2, RefreshCw, ShieldCheck, AlertTriangle } from "lucide-react";
import { CivicGovernanceMetrics } from "../types";

interface Props {
  activeFacilityId?: string;
  onSelectFacility?: (facilityId: string) => void;
}

export const CivicGovernanceDashboard: React.FC<Props> = ({
  activeFacilityId,
  onSelectFacility,
}) => {
  const [metrics, setMetrics] = useState<CivicGovernanceMetrics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchMetrics = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/civic/governance-metrics");
      if (!res.ok) throw new Error("Failed to load BBMP governance telemetry");
      const data = await res.json();
      setMetrics(data);
    } catch (err: any) {
      setError(err.message || "Unable to fetch governance metrics");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchMetrics();
  }, []);

  if (loading && !metrics) {
    return (
      <div className="civic-dashboard-wrap">
        <div className="civic-loading">Loading BBMP Ward Health &amp; Governance Telemetry...</div>
      </div>
    );
  }

  if (error || !metrics) {
    return (
      <div className="civic-dashboard-wrap">
        <div className="civic-error">{error || "No telemetry available."}</div>
      </div>
    );
  }

  const kpi = metrics.summaryKpis;
  const live = metrics.liveTelemetry;

  return (
    <div className="civic-dashboard-wrap">
      <div className="civic-header-row">
        <div>
          <div className="civic-kicker">
            <Building2 size={15} />
            <span>{metrics.city}</span>
          </div>
          <h2 className="civic-title">Public OPD Reliability &amp; Ward Health Governance</h2>
          <p className="civic-subtitle">
            <ShieldCheck size={14} style={{ verticalAlign: "text-bottom", marginRight: 5, color: "#137333" }} />
            {metrics.privacyCompliance} • Updated {metrics.generatedAt}
          </p>
        </div>

        <div className="civic-header-actions">
          <span className="civic-live-pill">
            <Activity size={13} />
            Live Session Sync: {live.liveConsultsProcessed} OPD • {live.liveDoctorSignOffs} Signed
          </span>
          <button type="button" className="tonal-btn" onClick={fetchMetrics} disabled={loading}>
            <RefreshCw size={14} style={{ verticalAlign: "text-bottom", marginRight: 5 }} />
            Refresh
          </button>
        </div>
      </div>

      {/* Top Civic Reliability KPI Grid */}
      <div className="civic-kpi-grid">
        <div className="civic-kpi-card">
          <span className="civic-kpi-label">Public OPDs Synthesized</span>
          <strong className="civic-kpi-value">{kpi.totalConsultsSynthesized}</strong>
          <span className="civic-kpi-sub">
            {kpi.abhaFhirContinuityPct}% Physician-Signed &amp; ABHA/FHIR Ready
          </span>
        </div>

        <div className="civic-kpi-card civic-kpi-alert">
          <span className="civic-kpi-label">Unsafe / Duplicate Rx Intercepted</span>
          <strong className="civic-kpi-value">{kpi.safetyAlertsIntercepted}</strong>
          <span className="civic-kpi-sub">
            {kpi.renalCkdFlags} Renal/CKD • {kpi.glycemicDriftFlags} Glycemic Drifts Flagged
          </span>
        </div>

        <div className="civic-kpi-card civic-kpi-success">
          <span className="civic-kpi-label">Citizen Out-of-Pocket Saved</span>
          <strong className="civic-kpi-value">
            ₹{kpi.estimatedCitizenSavingsInr.toLocaleString("en-IN")}
          </strong>
          <span className="civic-kpi-sub">
            {kpi.repeatTestsAvoided} redundant private/public lab tests avoided
          </span>
        </div>

        <div className="civic-kpi-card">
          <span className="civic-kpi-label">OPD Doctor Time Reclaimed</span>
          <strong className="civic-kpi-value">{kpi.doctorHoursSaved} hrs</strong>
          <span className="civic-kpi-sub">~4 min saved per 30-second pre-visit brief</span>
        </div>

        <div className="civic-kpi-card">
          <span className="civic-kpi-label">Kannada Spoken Care Plans</span>
          <strong className="civic-kpi-value">{kpi.kannadaCarePlansGenerated}</strong>
          <span className="civic-kpi-sub">Accessible audio instructions for citizens &amp; elders</span>
        </div>
      </div>

      {/* Actionable BBMP Governance Alerts */}
      {metrics.governanceAlerts.length > 0 && (
        <div className="civic-section">
          <h3 className="civic-section-title">
            <AlertTriangle size={16} color="#b06000" />
            Actionable BBMP Health Officer Advisories
          </h3>
          <div className="civic-alerts-grid">
            {metrics.governanceAlerts.map((al, idx) => (
              <div key={idx} className={`civic-alert-card severity-${al.severity}`}>
                <div className="civic-alert-top">
                  <span className="civic-ward-badge">{al.ward}</span>
                  <span className="civic-sev-tag">{al.severity.toUpperCase()}</span>
                </div>
                <strong>{al.title}</strong>
                <p>{al.action}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Ward-by-Ward Reliability Table */}
      <div className="civic-section">
        <h3 className="civic-section-title">Bengaluru Ward &amp; Namma Clinic Telemetry</h3>
        <div className="civic-table-wrap">
          <table className="civic-table">
            <thead>
              <tr>
                <th>BBMP Ward &amp; Clinic</th>
                <th>Referral Hub</th>
                <th>OPDs</th>
                <th>Glycemic Drift</th>
                <th>Renal / CKD</th>
                <th>Rx Safety Caught</th>
                <th>Repeat Tests Saved</th>
                <th>Kannada Audio</th>
              </tr>
            </thead>
            <tbody>
              {metrics.wards.map((w) => {
                const isSelected = w.facility_id === activeFacilityId;
                return (
                  <tr
                    key={w.facility_id}
                    className={isSelected ? "civic-row-active" : ""}
                    onClick={() => onSelectFacility && onSelectFacility(w.facility_id)}
                    style={{ cursor: onSelectFacility ? "pointer" : "default" }}
                  >
                    <td>
                      <div className="civic-cell-main">
                        <strong>
                          {w.ward_number} • {w.ward_name}
                        </strong>
                        {w.live_sessions_added > 0 && (
                          <span className="civic-live-delta">+{w.live_sessions_added} Live</span>
                        )}
                      </div>
                      <div className="civic-cell-sub">{w.facility_name}</div>
                    </td>
                    <td>{w.referral_hub}</td>
                    <td>
                      <strong>{w.consults_synthesized}</strong>
                    </td>
                    <td>{w.glycemic_drift_flags}</td>
                    <td className={w.renal_ckd_flags >= 10 ? "civic-num-warn" : ""}>
                      {w.renal_ckd_flags}
                    </td>
                    <td className={w.safety_alerts_intercepted >= 10 ? "civic-num-alert" : ""}>
                      {w.safety_alerts_intercepted}
                    </td>
                    <td>{w.repeat_tests_avoided}</td>
                    <td>{w.kannada_care_plans}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
