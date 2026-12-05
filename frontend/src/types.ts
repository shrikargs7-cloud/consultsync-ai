export interface PdfFileMeta {
  filename: string;
  sizeKb: number;
  url: string;
}

export interface PatientMeta {
  name: string;
  age: number;
  sex: string;
  abha_id: string;
  department?: string;
}

export interface CivicContext {
  facility_id: string;
  facility_name: string;
  ward_number: string;
  ward_name: string;
  zone: string;
  facility_type: string;
  referral_hub: string;
}

export interface WardGovernanceRow {
  facility_id: string;
  ward_number: string;
  ward_name: string;
  zone: string;
  facility_name: string;
  referral_hub: string;
  consults_synthesized: number;
  signed_consults: number;
  glycemic_drift_flags: number;
  renal_ckd_flags: number;
  safety_alerts_intercepted: number;
  repeat_tests_avoided: number;
  kannada_care_plans: number;
  minutes_saved: number;
  live_sessions_added: number;
}

export interface CivicGovernanceMetrics {
  generatedAt: string;
  city: string;
  privacyCompliance: string;
  liveTelemetry: {
    liveConsultsProcessed: number;
    liveDoctorSignOffs: number;
    liveSafetyAlertsIntercepted: number;
    liveKannadaCarePlans: number;
  };
  summaryKpis: {
    totalConsultsSynthesized: number;
    doctorSignedConsults: number;
    safetyAlertsIntercepted: number;
    glycemicDriftFlags: number;
    renalCkdFlags: number;
    repeatTestsAvoided: number;
    estimatedCitizenSavingsInr: number;
    kannadaCarePlansGenerated: number;
    doctorHoursSaved: number;
    abhaFhirContinuityPct: number;
  };
  wards: WardGovernanceRow[];
  governanceAlerts: {
    severity: string;
    ward: string;
    title: string;
    action: string;
  }[];
}

export interface TrajectoryPoint {
  canonical_key: string;
  display_name: string;
  loinc_code: string;
  date: string;
  month_label: string;
  value: number;
  unit: string;
  raw_value: number;
  raw_unit: string;
  unit_converted: boolean;
  conversion_note: string;
  status: "normal" | "high" | "low";
  lab_name: string;
  pdf_filename: string;
  page_number: number;
  citation_label: string;
}

export interface TrajectoryAlert {
  canonical_key: string;
  display_name: string;
  loinc_code: string;
  standard_unit: string;
  ref_label: string;
  ref_low: number | null;
  ref_high: number | null;
  first_value: number;
  latest_value: number;
  abs_change: number;
  pct_change: number;
  months_span: number;
  badge_text: string;
  severity: "critical" | "warning" | "info";
  is_drift_alert: boolean;
  latest_citation: string;
  latest_pdf: string;
  latest_page: number;
  narrative: string;
  points: TrajectoryPoint[];
}

export interface VoiceIntake {
  detected_language: string;
  native_transcript: string;
  english_clinical_summary: string;
  reported_symptoms: string[];
  medication_adherence_note: string;
}

export interface DecisionGate {
  model: string;
  latency_ms: number;
  is_valid_clinical_record_prob: number;
  has_silent_organ_drift_prob: number;
  workflow_route: string;
  route_confidence: number;
  priority_score: number;
  priority_max_scale: number;
  escalated_to_carbon: boolean;
}

export interface GuidelinePrompt {
  guideline_body: string;
  prompt_text: string;
  rationale: string;
  pdf_filename: string;
  page_number: number;
}

export interface RecommendedOrder {
  label: string;
  reason: string;
}

export interface ChronologicalEvent {
  date: string;
  category: string;
  event: string;
  pdf_filename: string;
  page_number: number;
}

export interface VerificationBadge {
  verified: boolean;
  model: string;
  latencyMs: number;
  sourceGroundedProb: number;
  nonDiagnosticProb: number;
  badgeLabel: string;
}

export interface SafetyAlert {
  rule_id?: string;
  alert_type: string;
  tier?: "contraindicated" | "review_dose" | "monitor";
  severity: "critical" | "warning";
  guideline_source?: string;
  title: string;
  detail: string;
  citations: string[];
  source_file: string;
  page_number: number;
}

export interface NeedsVerificationDoc {
  filename: string;
  doc_type: string;
  legibility_prob: number;
  reason: string;
}

export interface CompiledMedicalHistory {
  conditions: { condition: string; first_documented: string; source_file: string; page_number: number; citation: string }[];
  allergies: { allergen: string; source_file: string; page_number: number }[];
  procedures: { procedure: string; date: string; source_file: string; page_number: number; citation: string }[];
  medications: {
    drug_name: string;
    dosage: string;
    frequency: string;
    status: string;
    date: string;
    prescriber: string;
    dose_changed?: boolean;
    dose_history?: string[];
    source_file: string;
    page_number: number;
    citation: string;
  }[];
  safety_alerts: SafetyAlert[];
  top_safety_alerts?: SafetyAlert[];
  needs_verification_docs?: NeedsVerificationDoc[];
  imaging_reports: {
    date: string;
    modality: string;
    body_site: string;
    key_findings: string[];
    impression: string;
    source_file: string;
    page_number: number;
    citation: string;
  }[];
  consultations: {
    date: string;
    encounter_type: string;
    provider: string;
    specialty: string;
    summary: string;
    source_file: string;
    page_number: number;
    citation: string;
  }[];
}

export interface ApprovalProposal {
  proposalId: string;
  headline: string;
  chronologicalHistory?: ChronologicalEvent[];
  finalVerdict?: string;
  possibleSuggestions?: string[];
  guidelinePrompts: GuidelinePrompt[];
  recommendedOrders: RecommendedOrder[];
  soapNote: {
    subjective: string;
    objective: string;
    assessment: string;
    plan: string;
  };
  patient: PatientMeta;
  pdfBaseUrl: string;
  detectedLanguage?: string;
  verificationBadge?: VerificationBadge;
}

export interface ToolStepState {
  id: string;
  name: string;
  friendlyLabel: string;
  subagentLabel: string;
  status: "running" | "done";
  latencyMs?: number;
}

export interface InlineWidget {
  widgetType:
    | "voice_card"
    | "decisions_card"
    | "trajectory_card"
    | "sandbox_card"
    | "literature_card"
    | "approval_gate_card";
  data: any;
}

export interface AgentTurn {
  runId: string;
  userPrompt: string;
  statusText: string;
  steps: ToolStepState[];
  widgets: InlineWidget[];
  assistantText: string;
  reasoningChunks: string[];
  interruptedForSignoff: boolean;
  totalLatencyMs?: number;
}
