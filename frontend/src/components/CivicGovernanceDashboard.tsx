import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Building2,
  CheckCircle2,
  Download,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
} from "lucide-react";
import { CivicGovernanceMetrics, WardGovernanceRow } from "../types";

interface Props {
  activeFacilityId?: string;
  onSelectFacility?: (facilityId: string) => void;
  onOpenClinicIntake?: (facilityId: string) => void;
}

export const CivicGovernanceDashboard: React.FC<Props> = ({
  activeFacilityId,
  onSelectFacility,
  onOpenClinicIntake,
}) => {
  const [metrics, setMetrics] = useState<CivicGovernanceMetrics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Interactive governance state
  const [zoneFilter, setZoneFilter] = useState<string>("All");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selectedWard, setSelectedWard] = useState<WardGovernanceRow | null>(null);
  const [dispatchedAlerts, setDispatchedAlerts] = useState<Record<string, string>>({});

  const fetchMetrics = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/civic/governance-metrics");
      if (!res.ok) throw new Error("Failed to load BBMP governance telemetry");
      const data: CivicGovernanceMetrics = await res.json();
      setMetrics(data);
      if (data.wards.length > 0 && !selectedWard) {
        setSelectedWard(data.wards[0]);
      } else if (selectedWard) {
        const refreshed = data.wards.find((w) => w.facility_id === selectedWard.facility_id);
        setSelectedWard(refreshed || data.wards[0] || null);
      }
    } catch (err: any) {
      setError(err.message || "Unable to fetch governance metrics");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchMetrics();
  }, []);

  const zones = useMemo(() => {
    if (!metrics) return ["All"];
    const unique = Array.from(new Set(metrics.wards.map((w) => w.zone)));
    return ["All", ...unique];
  }, [metrics]);

  const filteredWards = useMemo(() => {
    if (!metrics) return [];
    return metrics.wards.filter((w) => {
      const matchZone = zoneFilter === "All" || w.zone === zoneFilter;
      const q = searchQuery.trim().toLowerCase();
      const matchSearch =
        !q ||
        w.ward_name.toLowerCase().includes(q) ||
        w.ward_number.toLowerCase().includes(q) ||
        w.facility_name.toLowerCase().includes(q) ||
        w.referral_hub.toLowerCase().includes(q);
      return matchZone && matchSearch;
    });
  }, [metrics, zoneFilter, searchQuery]);

  const exportCsvReport = () => {
    if (!metrics) return;
    const headers = [
      "Ward",
      "Ward Name",
      "Zone",
      "Facility",
      "Referral Hub",
      "OPDs Synthesized",
      "Doctor Signed",
      "Glycemic Drift Flags",
      "Renal CKD Flags",
      "Rx Safety Caught",
      "Repeat Tests Avoided",
      "Kannada Care Plans",
    ];
    const rows = metrics.wards.map((w) => [
      w.ward_number,
      w.ward_name,
      w.zone,
      w.facility_name,
      w.referral_hub,
      w.consults_synthesized,
      w.signed_consults,
      w.glycemic_drift_flags,
      w.renal_ckd_flags,
      w.safety_alerts_intercepted,
      w.repeat_tests_avoided,
      w.kannada_care_plans,
    ]);
    const csv = [headers, ...rows]
      .map((r) => r.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(","))
      .join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `BBMP_ZeroPII_Ward_Telemetry_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const dispatchAdvisory = (key: string) => {
    const stamp = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    setDispatchedAlerts((prev) => ({ ...prev, [key]: stamp }));
  };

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
          <h2 className="civic-title">Interactive Public OPD Reliability &amp; Ward Health Governance</h2>
          <p className="civic-subtitle">
            <ShieldCheck size={14} style={{ verticalAlign: "text-bottom", marginRight: 5, color: "#137333" }} />
            {metrics.privacyCompliance} • Updated {metrics.generatedAt}
          </p>
        </div>

        <div className="civic-header-actions">
          <span className="civic-live-pill">
            <Activity size={13} />
            Live Real Data: {live.liveConsultsProcessed} OPD • {live.liveDoctorSignOffs} Signed
          </span>
          <button type="button" className="ghost-btn" onClick={exportCsvReport} disabled={metrics.wards.length === 0}>
            <Download size={14} style={{ verticalAlign: "text-bottom", marginRight: 5 }} />
            Export Zero-PII CSV
          </button>
          <button type="button" className="tonal-btn" onClick={fetchMetrics} disabled={loading}>
            <RefreshCw size={14} style={{ verticalAlign: "text-bottom", marginRight: 5 }} />
            Refresh
          </button>
        </div>
      </div>

      {/* Top Civic Reliability KPI Grid */}
      <div className="civic-kpi-grid">
        <div className="civic-kpi-card">
          <span className="civic-kpi-label">Real OPDs Synthesized</span>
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

      {/* Interactive BBMP Health Officer Advisories with 1-Click Dispatch */}
      {metrics.governanceAlerts.length > 0 && (
        <div className="civic-section">
          <h3 className="civic-section-title">
            <AlertTriangle size={16} color="#b06000" />
            Actionable BBMP Health Officer Advisories (Interactive Dispatch)
          </h3>
          <div className="civic-alerts-grid">
            {metrics.governanceAlerts.map((al, idx) => {
              const key = `${al.ward}-${idx}`;
              const sentAt = dispatchedAlerts[key];
              return (
                <div key={key} className={`civic-alert-card severity-${al.severity}`}>
                  <div className="civic-alert-top">
                    <span className="civic-ward-badge">{al.ward}</span>
                    <span className="civic-sev-tag">{al.severity.toUpperCase()}</span>
                  </div>
                  <strong>{al.title}</strong>
                  <p>{al.action}</p>
                  <div style={{ marginTop: 10 }}>
                    {sentAt ? (
                      <span className="civic-dispatched-badge">
                        <CheckCircle2 size={13} /> Dispatched to Ward Officer at {sentAt}
                      </span>
                    ) : (
                      <button
                        type="button"
                        className="tonal-btn"
                        style={{ fontSize: 12, padding: "5px 10px" }}
                        onClick={() => dispatchAdvisory(key)}
                      >
                        <Send size={12} style={{ verticalAlign: "text-bottom", marginRight: 5 }} />
                        Dispatch Advisory to Clinic
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Interactive Ward Filter + Table + Drill-Down Inspector */}
      <div className="civic-section">
        <div className="civic-table-toolbar">
          <h3 className="civic-section-title" style={{ margin: 0 }}>
            Bengaluru Ward &amp; Namma Clinic Telemetry
          </h3>
          <div className="civic-filter-controls">
            <div className="civic-search-box">
              <Search size={14} color="#5f6368" />
              <input
                type="text"
                placeholder="Search ward, clinic, or hospital..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
            </div>
            <div className="civic-zone-pills">
              {zones.map((z) => (
                <button
                  key={z}
                  type="button"
                  className={`org-filter-pill ${zoneFilter === z ? "active" : ""}`}
                  onClick={() => setZoneFilter(z)}
                >
                  {z}
                </button>
              ))}
            </div>
          </div>
        </div>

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
              {filteredWards.length === 0 ? (
                <tr>
                  <td colSpan={8} style={{ textAlign: "center", padding: "28px", color: "#5f6368" }}>
                    {metrics.wards.length === 0 ? (
                      <>
                        No consultations processed yet. Upload real patient reports at the{" "}
                        <strong>Reception Desk</strong> to populate live anonymized BBMP ward telemetry.
                      </>
                    ) : (
                      "No wards match your current zone/search filter."
                    )}
                  </td>
                </tr>
              ) : (
                filteredWards.map((w) => {
                  const isSelected =
                    (selectedWard?.facility_id || activeFacilityId) === w.facility_id;
                  return (
                    <tr
                      key={w.facility_id}
                      className={isSelected ? "civic-row-active" : ""}
                      onClick={() => {
                        setSelectedWard(w);
                        if (onSelectFacility) onSelectFacility(w.facility_id);
                      }}
                      style={{ cursor: "pointer" }}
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
                      <td className={w.renal_ckd_flags >= 1 ? "civic-num-warn" : ""}>
                        {w.renal_ckd_flags}
                      </td>
                      <td className={w.safety_alerts_intercepted >= 1 ? "civic-num-alert" : ""}>
                        {w.safety_alerts_intercepted}
                      </td>
                      <td>{w.repeat_tests_avoided}</td>
                      <td>{w.kannada_care_plans}</td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        {/* Interactive Ward Drill-Down Panel */}
        {selectedWard && (
          <div className="civic-drilldown-card">
            <div className="civic-drilldown-top">
              <div>
                <span className="civic-kicker">{selectedWard.zone} Zone • Live Ward Drill-Down</span>
                <h4 style={{ margin: "2px 0 4px", fontSize: 16 }}>
                  {selectedWard.ward_number} ({selectedWard.ward_name}) — {selectedWard.facility_name}
                </h4>
                <span style={{ fontSize: 12.5, color: "#5f6368" }}>
                  Referral Pathway: <strong>{selectedWard.facility_name}</strong> →{" "}
                  <strong>{selectedWard.referral_hub}</strong>
                </span>
              </div>
              {onOpenClinicIntake && (
                <button
                  type="button"
                  className="google-blue-btn"
                  style={{ fontSize: 12.5, padding: "7px 14px" }}
                  onClick={() => onOpenClinicIntake(selectedWard.facility_id)}
                >
                  Open Reception Intake for {selectedWard.ward_number} →
                </button>
              )}
            </div>

            <div className="civic-bars-grid">
              {[
                { label: "Glycemic Drift Alerts", val: selectedWard.glycemic_drift_flags, color: "#1a73e8" },
                { label: "Renal / CKD Flags", val: selectedWard.renal_ckd_flags, color: "#b06000" },
                { label: "Rx Safety Conflicts Caught", val: selectedWard.safety_alerts_intercepted, color: "#c5221f" },
                { label: "Repeat Lab Panels Saved", val: selectedWard.repeat_tests_avoided, color: "#137333" },
              ].map((bar) => {
                const maxVal = Math.max(1, selectedWard.consults_synthesized, bar.val);
                const pct = Math.min(100, Math.round((bar.val / maxVal) * 100));
                return (
                  <div key={bar.label} className="civic-bar-item">
                    <div className="civic-bar-head">
                      <span>{bar.label}</span>
                      <strong>{bar.val}</strong>
                    </div>
                    <div className="civic-bar-track">
                      <div
                        className="civic-bar-fill"
                        style={{ width: `${Math.max(pct, bar.val > 0 ? 12 : 0)}%`, background: bar.color }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
