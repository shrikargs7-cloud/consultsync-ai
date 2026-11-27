import React, { useEffect, useRef, useState } from "react";
import { FileText, Mic, Plus, Send, Settings, Sparkles, UploadCloud } from "lucide-react";
import { AgentTurn, InlineWidget, PatientMeta, PdfFileMeta } from "./types";
import { friendlyReportName, friendlyReportShort } from "./utils";
import { BiomarkerTrendsCard } from "./components/BiomarkerTrendsCard";
import { ClinicianSignOffPad } from "./components/ClinicianSignOffPad";
import { MedicalHistoryCard } from "./components/MedicalHistoryCard";
import { DrawerTab, SourceReportDrawer } from "./components/SourceReportDrawer";

export const App: React.FC = () => {
  const [sessionId, setSessionId] = useState("");
  const [pdfBaseUrl, setPdfBaseUrl] = useState("");
  const [patient, setPatient] = useState<PatientMeta>({
    name: "",
    age: 0,
    sex: "",
    abha_id: "",
  });
  const [pdfs, setPdfs] = useState<PdfFileMeta[]>([]);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [modelChoice, setModelChoice] = useState<"neon" | "carbon">("neon");

  const [turns, setTurns] = useState<AgentTurn[]>([]);
  const [inputText, setInputText] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [uploading, setUploading] = useState(false);

  // Selected files in welcome intake box before submitting
  const [stagedPdfs, setStagedPdfs] = useState<File[]>([]);
  const [stagedAudio, setStagedAudio] = useState<File | null>(null);

  // Drawer & Artifact state
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("pdf");
  const [activePdfUrl, setActivePdfUrl] = useState("");
  const [activePdfName, setActivePdfName] = useState("");
  const [activePdfPage, setActivePdfPage] = useState(1);
  const [fhirBundle, setFhirBundle] = useState<any | null>(null);
  const [signedPdfUrl, setSignedPdfUrl] = useState<string | null>(null);
  const [signedBy, setSignedBy] = useState<string | null>(null);

  // Add-reports modal & WebSocket live mic
  const [uploadModalOpen, setUploadModalOpen] = useState(false);
  const [recording, setRecording] = useState(false);
  const [micSeconds, setMicSeconds] = useState(0);

  const chatScrollRef = useRef<HTMLDivElement | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const micIntervalRef = useRef<number | null>(null);

  useEffect(() => {
    startNewConsultation();
  }, []);

  useEffect(() => {
    if (chatScrollRef.current) {
      chatScrollRef.current.scrollTop = chatScrollRef.current.scrollHeight;
    }
  }, [turns]);

  const startNewConsultation = async () => {
    const res = await fetch("/api/agent/session", { method: "POST" });
    const ws = await res.json();
    applyWorkspace(ws);
    setTurns([]);
    setStagedPdfs([]);
    setStagedAudio(null);
    setSignedPdfUrl(null);
    setSignedBy(null);
    setFhirBundle(null);
    setDrawerOpen(false);
  };

  const applyWorkspace = (ws: any) => {
    setSessionId(ws.sessionId);
    setPdfBaseUrl(ws.pdfBaseUrl);
    setPdfs(ws.pdfs || []);
    if (ws.patient) setPatient(ws.patient);
    setAudioUrl(ws.hasAudio ? `${ws.audioUrl}?t=${Date.now()}` : null);
  };

  const openPdfPage = (filename: string, page: number, _ctx?: string) => {
    const url = `${pdfBaseUrl}/${encodeURIComponent(filename)}#page=${page || 1}&view=FitH`;
    setActivePdfName(filename);
    setActivePdfPage(page || 1);
    setActivePdfUrl(url);
    setDrawerTab("pdf");
    setDrawerOpen(true);
  };

  const uploadFilesToSession = async (
    targetSessionId: string,
    pdfFiles: File[],
    audioFile: File | null
  ) => {
    const fd = new FormData();
    fd.append("session_id", targetSessionId);
    pdfFiles.forEach((f) => fd.append("pdfs", f));
    if (audioFile) fd.append("audio", audioFile);

    const res = await fetch("/api/agent/attach", { method: "POST", body: fd });
    const ws = await res.json();
    if (!res.ok) {
      throw new Error(ws.detail || "Failed to attach files");
    }
    applyWorkspace(ws);
    return ws.sessionId as string;
  };

  const handleHeroStart = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!stagedPdfs.length && !stagedAudio && !pdfs.length && !audioUrl) return;
    setUploading(true);
    try {
      let activeSid = sessionId;
      if (stagedPdfs.length > 0 || stagedAudio) {
        activeSid = await uploadFilesToSession(sessionId, stagedPdfs, stagedAudio);
        setStagedPdfs([]);
        setStagedAudio(null);
      }
      await sendMessage(
        "Compile a structured 30-second brief medical history from all uploaded clinical documents (labs, prescriptions, imaging scans, past consults) and any patient voice note, check cross-document drug/renal safety alerts and long-term trends, and draft follow-up orders and a SOAP note for my review.",
        activeSid
      );
    } catch (err: any) {
      alert(err.message);
    } finally {
      setUploading(false);
    }
  };

  const handleLoadSamplePacket = async () => {
    setUploading(true);
    try {
      const res = await fetch(
        `/api/agent/load-sample-packet?session_id=${encodeURIComponent(sessionId)}`,
        { method: "POST" }
      );
      const ws = await res.json();
      if (!res.ok) throw new Error(ws.detail || "Failed to load sample packet");
      applyWorkspace(ws);
      await sendMessage(
        "Compile a structured 30-second brief medical history from all uploaded clinical records (labs, prescription, and USG scan), highlight any cross-document medication or renal safety alerts and longitudinal biomarker trends, and draft follow-up orders and a SOAP note for my review.",
        ws.sessionId
      );
    } catch (err: any) {
      alert(err.message);
    } finally {
      setUploading(false);
    }
  };

  const sendMessage = async (text: string, overrideSessionId?: string) => {
    const clean = text.trim();
    const sid = overrideSessionId || sessionId;
    if (!clean || streaming || !sid) return;
    setStreaming(true);

    const tempRunId = `local-${Date.now()}`;
    setTurns((prev) => [
      ...prev,
      {
        runId: tempRunId,
        userPrompt: clean,
        statusText: "Reviewing patient chart...",
        steps: [],
        widgets: [],
        assistantText: "",
        reasoningChunks: [],
        interruptedForSignoff: false,
      },
    ]);

    const updateTurn = (mutator: (t: AgentTurn) => AgentTurn) => {
      setTurns((prev) => prev.map((t, idx) => (idx === prev.length - 1 ? mutator(t) : t)));
    };

    try {
      const res = await fetch("/api/agui/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sid,
          message: clean,
          model_choice: modelChoice,
        }),
      });

      if (!res.ok || !res.body) {
        throw new Error(await res.text());
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const chunks = buffer.split("\n\n");
        buffer = chunks.pop() || "";

        for (const chunk of chunks) {
          const line = chunk.split("\n").find((l) => l.startsWith("data:"));
          if (!line) continue;
          const ev = JSON.parse(line.slice(5).trim());
          handleAgUiEvent(ev, updateTurn);
        }
      }
    } catch (err: any) {
      updateTurn((t) => ({
        ...t,
        statusText: "Issue encountered",
        assistantText: `Sorry, something went wrong while reviewing the chart: ${err.message}`,
      }));
    } finally {
      setStreaming(false);
    }
  };

  const handleAgUiEvent = (ev: any, updateTurn: (fn: (t: AgentTurn) => AgentTurn) => void) => {
    switch (ev.type) {
      case "REASONING_MESSAGE_CHUNK":
        updateTurn((t) => ({
          ...t,
          reasoningChunks: [...t.reasoningChunks, ev.delta || ""],
        }));
        break;

      case "TOOL_CALL_START": {
        const friendlyLabel = ev.metadata?.friendlyLabel || "Reviewing clinical data";
        const subagentLabel = ev.metadata?.subagentLabel || "";
        updateTurn((t) => ({
          ...t,
          statusText: `${friendlyLabel}...`,
          steps: [
            ...t.steps,
            {
              id: ev.toolCallId,
              name: ev.toolCallName,
              friendlyLabel,
              subagentLabel,
              status: "running",
            },
          ],
        }));
        break;
      }

      case "TOOL_CALL_END": {
        const latencyMs = ev.metadata?.latencyMs;
        updateTurn((t) => ({
          ...t,
          steps: t.steps.map((s) =>
            s.id === ev.toolCallId ? { ...s, status: "done", latencyMs } : s
          ),
        }));
        break;
      }

      case "CUSTOM":
        if (ev.name === "ui_widget" && ev.value) {
          updateTurn((t) => ({
            ...t,
            widgets: [...t.widgets, ev.value as InlineWidget],
          }));
        }
        break;

      case "STATE_SNAPSHOT":
        if (ev.snapshot) {
          if (ev.snapshot.patient) setPatient(ev.snapshot.patient);
          if (ev.snapshot.fhirBundle) setFhirBundle(ev.snapshot.fhirBundle);
          if (ev.snapshot.pdfBaseUrl) setPdfBaseUrl(ev.snapshot.pdfBaseUrl);
        }
        break;

      case "TEXT_MESSAGE_CONTENT":
        updateTurn((t) => ({
          ...t,
          assistantText: t.assistantText + (ev.delta || ""),
        }));
        break;

      case "RUN_FINISHED":
        updateTurn((t) => ({
          ...t,
          statusText:
            ev.outcome?.type === "interrupt" ? "Ready for Doctor's Sign-Off" : "Ready",
          interruptedForSignoff: ev.outcome?.type === "interrupt",
          totalLatencyMs: ev.metadata?.totalLatencyMs,
        }));
        break;

      case "RUN_ERROR":
        updateTurn((t) => ({
          ...t,
          statusText: "Issue encountered",
          assistantText: ev.message || "Unexpected error",
        }));
        break;
    }
  };

  // Real-time WebSocket Voice Intake
  const toggleLiveVoiceWs = async () => {
    if (recording && mediaRecorderRef.current) {
      mediaRecorderRef.current.stop();
      if (micIntervalRef.current) window.clearInterval(micIntervalRef.current);
      setRecording(false);
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      const ws = new WebSocket(`${proto}//${window.location.host}/ws/voice-intake/${sessionId}`);

      ws.onmessage = (e) => {
        const msg = JSON.parse(e.data);
        if (msg.status === "completed") {
          ws.close();
          setAudioUrl(`/api/audio/${sessionId}?t=${Date.now()}`);
          if (pdfs.length > 0 || turns.length > 0) {
            sendMessage(
              "I just recorded a live patient symptom voice note. Please translate it, correlate with any uploaded lab PDFs, and update the pre-visit summary."
            );
          }
        }
      };

      await new Promise<void>((resolve, reject) => {
        ws.onopen = () => resolve();
        ws.onerror = () => reject(new Error("WebSocket connection failed"));
      });

      const recorder = new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;
      setMicSeconds(0);

      recorder.ondataavailable = async (ev) => {
        if (ev.data.size > 0 && ws.readyState === WebSocket.OPEN) {
          const buf = await ev.data.arrayBuffer();
          const bytes = new Uint8Array(buf);
          let binary = "";
          bytes.forEach((b) => (binary += String.fromCharCode(b)));
          ws.send(
            JSON.stringify({
              action: "chunk",
              mimeType: recorder.mimeType || "audio/webm",
              data: btoa(binary),
            })
          );
        }
      };

      recorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ action: "commit" }));
        }
      };

      recorder.start(500);
      setRecording(true);
      micIntervalRef.current = window.setInterval(() => {
        setMicSeconds((s) => s + 1);
      }, 1000);
    } catch (err: any) {
      alert("Microphone access unavailable: " + err.message);
    }
  };

  const handleModalAttach = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const formEl = e.currentTarget;
    const pdfInput = formEl.querySelector<HTMLInputElement>("#upload-pdfs");
    const audInput = formEl.querySelector<HTMLInputElement>("#upload-audio");
    const selectedPdfs = pdfInput?.files ? Array.from(pdfInput.files) : [];
    const selectedAud = audInput?.files?.[0] || null;
    if (!selectedPdfs.length && !selectedAud) return;

    setUploading(true);
    try {
      const sid = await uploadFilesToSession(sessionId, selectedPdfs, selectedAud);
      setUploadModalOpen(false);
      await sendMessage(
        "Please review all uploaded lab reports and any voice note, standardize units, check multi-visit trends, and prepare a 30-second pre-visit summary and draft consultation note.",
        sid
      );
    } catch (err: any) {
      alert(err.message);
    } finally {
      setUploading(false);
    }
  };

  const patientDisplay = patient.name
    ? `Patient: ${patient.name}${patient.age ? `, ${patient.age}${String(patient.sex || "").charAt(0)}` : ""}`
    : "New Consultation";

  const hasReadyFiles = stagedPdfs.length > 0 || stagedAudio !== null || pdfs.length > 0 || audioUrl !== null;

  return (
    <div className="app-root">
      {/* Clean Google App Bar */}
      <header className="appbar">
        <div className="appbar-left">
          <Sparkles size={22} color="#1a73e8" />
          <span className="app-title">ConsultSync</span>
          <span className="patient-pill">{patientDisplay}</span>
        </div>

        <div className="appbar-right">
          {pdfs.length > 0 && (
            <button
              type="button"
              className="ghost-btn"
              onClick={() => openPdfPage(pdfs[pdfs.length - 1].filename, 1)}
            >
              <FileText size={15} style={{ verticalAlign: "text-bottom", marginRight: 5 }} />
              {pdfs.length} Lab Report{pdfs.length === 1 ? "" : "s"}
              {audioUrl ? " + Voice" : ""}
            </button>
          )}

          <button type="button" className="ghost-btn" onClick={() => setUploadModalOpen(true)}>
            + Add Reports
          </button>

          <button type="button" className="tonal-btn" onClick={startNewConsultation}>
            New Patient
          </button>

          <details className="settings-popover">
            <summary className="icon-circle-btn" title="Review Options">
              <Settings size={18} />
            </summary>
            <div className="popover-menu">
              <div className="popover-label">Review Depth</div>
              <select
                className="clean-select"
                value={modelChoice}
                onChange={(e) => setModelChoice(e.target.value as "neon" | "carbon")}
              >
                <option value="neon">Standard Review (Recommended)</option>
                <option value="carbon">Thorough Complex Case Review</option>
              </select>
              <hr />
              <button
                type="button"
                className="menu-item-btn"
                onClick={() => {
                  setDrawerTab("fhir");
                  setDrawerOpen(true);
                }}
              >
                Hospital Record Export
              </button>
            </div>
          </details>
        </div>
      </header>

      {/* Main Split Workspace */}
      <div className="main-layout">
        <main className="conversation-col">
          <div className="chat-scroll" ref={chatScrollRef}>
            {turns.length === 0 && (
              <div className="hero-greeting">
                <h1 className="hello-gradient">Hello, Doctor.</h1>
                <p className="hello-sub">
                  Upload a patient's diagnostic lab PDFs (from any lab chain or unit standard) and
                  optionally record a spoken symptom note in Hindi, regional languages, or English.
                </p>

                {/* Clean End-to-End Real Patient Intake Card */}
                <form className="intake-upload-card" onSubmit={handleHeroStart}>
                  <div className="intake-grid">
                    <label className="upload-drop-tile">
                      <UploadCloud size={26} color="#1a73e8" />
                      <strong>Select Clinical Records (Labs, Rx, Scans, Consults)</strong>
                      <span>
                        {stagedPdfs.length > 0
                          ? `${stagedPdfs.length} file(s) ready: ${stagedPdfs.map((f) => f.name).join(", ")}`
                          : "Multi-year Lab PDFs, Prescription photos, USG/CT/MRI scans & Past Consults"}
                      </span>
                      <input
                        type="file"
                        accept="application/pdf,image/jpeg,image/png,image/webp"
                        multiple
                        hidden
                        onChange={(e) =>
                          setStagedPdfs(e.target.files ? Array.from(e.target.files) : [])
                        }
                      />
                    </label>

                    <div className="voice-intake-tile">
                      <strong>Patient Symptom Voice Note (Optional)</strong>
                      <span>Record live over microphone or attach an audio file</span>
                      <div className="voice-tile-actions">
                        <button
                          type="button"
                          className={`tonal-btn ${recording ? "recording-btn" : ""}`}
                          onClick={toggleLiveVoiceWs}
                        >
                          <Mic size={15} style={{ verticalAlign: "text-bottom", marginRight: 5 }} />
                          {recording ? `Stop Recording (${micSeconds}s)` : "Record Voice"}
                        </button>
                        <label className="ghost-btn" style={{ cursor: "pointer" }}>
                          {stagedAudio ? `✓ ${stagedAudio.name}` : "Attach Audio"}
                          <input
                            type="file"
                            accept="audio/*"
                            hidden
                            onChange={(e) => setStagedAudio(e.target.files?.[0] || null)}
                          />
                        </label>
                      </div>
                      {audioUrl && (
                        <audio
                          controls
                          src={audioUrl}
                          style={{ width: "100%", height: 34, marginTop: 8 }}
                        />
                      )}
                    </div>
                  </div>

                  <div className="intake-submit-row" style={{ display: "flex", gap: 10, flexWrap: "wrap", justifyContent: "center" }}>
                    <button
                      type="submit"
                      className="google-blue-btn"
                      disabled={!hasReadyFiles || uploading || streaming}
                    >
                      {uploading
                        ? "Uploading Patient Records..."
                        : "Start 30-Second Pre-Visit Review"}
                    </button>
                    <button
                      type="button"
                      className="tonal-btn"
                      disabled={uploading || streaming}
                      onClick={handleLoadSamplePacket}
                    >
                      ✨ Try Sample Multi-Record Patient (Labs + Rx + Scan)
                    </button>
                    <a
                      href="/api/sample-packet.zip"
                      className="ghost-btn"
                      style={{ textDecoration: "none", display: "inline-flex", alignItems: "center" }}
                    >
                      ⬇ Sample .zip
                    </a>
                  </div>
                </form>

                {pdfs.length > 0 && (
                  <>
                    <div className="suggestion-grid" style={{ marginTop: 20 }}>
                      <button
                        type="button"
                        className="suggestion-card primary-suggestion"
                        onClick={() =>
                          sendMessage(
                            "Prepare a 30-second pre-visit summary from all uploaded lab PDFs and any voice note, check clinical priority, and draft follow-up orders and a SOAP note."
                          )
                        }
                      >
                        <span className="s-icon">📋</span>
                        <strong>Prepare 30-second pre-visit summary</strong>
                        <span>Standardize units across labs, check slopes &amp; draft note</span>
                      </button>

                      <button
                        type="button"
                        className="suggestion-card"
                        onClick={() =>
                          sendMessage(
                            "Please independently double-check all lab unit conversions and kidney function calculations."
                          )
                        }
                      >
                        <span className="s-icon">✅</span>
                        <strong>Double-check lab calculations</strong>
                        <span>Verify all lab unit conversions and kidney numbers</span>
                      </button>
                    </div>

                    <div className="attached-strip-wrap">
                      <span className="strip-label">
                        Uploaded Reports (tap any to inspect original PDF):
                      </span>
                      <div className="attached-strip">
                        {pdfs.map((f) => (
                          <button
                            key={f.filename}
                            type="button"
                            className="report-chip"
                            onClick={() => openPdfPage(f.filename, 1)}
                          >
                            📄 {friendlyReportName(f.filename)}
                          </button>
                        ))}
                      </div>
                    </div>
                  </>
                )}
              </div>
            )}

            {/* Streamed Conversation Turns */}
            {turns.map((turn) => (
              <React.Fragment key={turn.runId}>
                <div className="msg-user-row">
                  <div className="msg-user-bubble">{turn.userPrompt}</div>
                </div>

                <div className="msg-agent-block">
                  <div className="agent-header-line">
                    <Sparkles size={16} color="#1a73e8" />
                    <span>ConsultSync Assistant</span>
                    <span style={{ fontWeight: 400, color: "#747775" }}>• {turn.statusText}</span>
                  </div>

                  {turn.steps.length > 0 && (
                    <div className="progress-box">
                      {turn.steps.map((st) => (
                        <span
                          key={st.id}
                          className={`step-pill ${st.status === "done" ? "done" : ""}`}
                        >
                          {st.status === "running" ? (
                            <span className="mini-spin" />
                          ) : (
                            <span>✓</span>
                          )}
                          {st.friendlyLabel}
                        </span>
                      ))}
                    </div>
                  )}

                  {turn.widgets.map((w, idx) => (
                    <WidgetRenderer
                      key={idx}
                      widget={w}
                      sessionId={sessionId}
                      onOpenPdfPage={openPdfPage}
                      onApproved={(pdfExportUrl, doc) => {
                        setSignedPdfUrl(pdfExportUrl);
                        setSignedBy(doc);
                        setDrawerTab("soap");
                        setDrawerOpen(true);
                      }}
                    />
                  ))}

                  {turn.assistantText && (
                    <ProseWithPagePills text={turn.assistantText} onOpenPdfPage={openPdfPage} />
                  )}
                </div>
              </React.Fragment>
            ))}
          </div>

          {/* Google Pill Prompt Bar */}
          <footer className="prompt-footer">
            <div className="prompt-container">
              <form
                className="google-pill-bar"
                onSubmit={(e) => {
                  e.preventDefault();
                  const val = inputText;
                  setInputText("");
                  sendMessage(val);
                }}
              >
                <button
                  type="button"
                  className="circle-action"
                  title="Attach lab PDFs or voice note"
                  onClick={() => setUploadModalOpen(true)}
                >
                  <Plus size={20} />
                </button>
                <input
                  type="text"
                  value={inputText}
                  onChange={(e) => setInputText(e.target.value)}
                  placeholder="Ask anything about the uploaded labs, trends, or medications..."
                />
                <button
                  type="button"
                  className={`circle-action ${recording ? "recording" : ""}`}
                  title="Record patient voice note"
                  onClick={toggleLiveVoiceWs}
                >
                  <Mic size={19} />
                </button>
                <button
                  type="submit"
                  className="send-circle"
                  disabled={streaming || !inputText.trim()}
                  title="Send"
                >
                  <Send size={17} />
                </button>
              </form>

              {recording && (
                <div className="mic-pill">
                  <span className="pulse-red" />
                  <span>Listening ({micSeconds}s)... Tap mic again when done</span>
                </div>
              )}

              <p className="clinical-disclaimer">
                Clinical decision support for doctors • Always verify original lab pages before
                signing off
              </p>
            </div>
          </footer>
        </main>

        {/* Slide-Over Original PDF & EHR Drawer */}
        <SourceReportDrawer
          isOpen={drawerOpen}
          activeTab={drawerTab}
          onSelectTab={setDrawerTab}
          onClose={() => setDrawerOpen(false)}
          pdfUrl={activePdfUrl}
          pdfFilename={activePdfName}
          pdfPage={activePdfPage}
          signedPdfUrl={signedPdfUrl}
          signedBy={signedBy}
          fhirBundle={fhirBundle}
        />
      </div>

      {/* Add Reports Modal */}
      {uploadModalOpen && (
        <div className="modal-overlay">
          <div className="google-dialog">
            <div className="dialog-top">
              <h3>Attach Patient Reports</h3>
              <button
                type="button"
                className="icon-circle-btn"
                onClick={() => setUploadModalOpen(false)}
              >
                ✕
              </button>
            </div>
            <p className="dialog-sub">
              Add diagnostic lab report PDFs or a patient voice recording to this consultation.
            </p>
            <form className="dialog-form" onSubmit={handleModalAttach}>
              <label className="clean-file-box">
                <strong>📄 Choose Clinical Documents (Lab PDFs, Rx Photos, Scans, Consults)</strong>
                <input id="upload-pdfs" type="file" accept="application/pdf,image/jpeg,image/png,image/webp" multiple />
              </label>
              <label className="clean-file-box">
                <strong>🎙 Patient Voice Note (Optional — Hindi, Regional, or English)</strong>
                <input id="upload-audio" type="file" accept="audio/*" />
              </label>
              <div className="dialog-actions">
                <button
                  type="button"
                  className="ghost-btn"
                  onClick={() => setUploadModalOpen(false)}
                >
                  Cancel
                </button>
                <button type="submit" className="google-blue-btn" disabled={uploading}>
                  {uploading ? "Uploading..." : "Upload & Review"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

const WidgetRenderer: React.FC<{
  widget: InlineWidget;
  sessionId: string;
  onOpenPdfPage: (f: string, p: number, ctx?: string) => void;
  onApproved: (md: string, doc: string) => void;
}> = ({ widget, sessionId, onOpenPdfPage, onApproved }) => {
  const { widgetType, data } = widget;

  if (widgetType === "voice_card") {
    return (
      <div className="clean-card">
        <div className="card-title-row">
          <span className="card-kicker">
            🎙 What the Patient Reported ({data.detected_language || "Voice"} → English)
          </span>
          <span className="soft-badge badge-amber">
            {data.medication_adherence_note || "Symptom intake"}
          </span>
        </div>
        <p className="patient-quote">“{data.english_clinical_summary}”</p>
        {data.native_transcript && (
          <p className="patient-original">Spoken: “{data.native_transcript}”</p>
        )}
      </div>
    );
  }

  if (widgetType === "decisions_card") {
    const isHigh = data.priority_score >= 1.8 || data.has_silent_organ_drift_prob > 0.7;
    return (
      <div className="clean-card" style={{ padding: "14px 20px" }}>
        <div className="card-title-row" style={{ marginBottom: 0 }}>
          <span className={`soft-badge ${isHigh ? "badge-red" : "badge-green"}`}>
            {isHigh
              ? "Attention Needed: Gradual Change in Lab Values Detected"
              : "Routine Stable Follow-Up"}
          </span>
          <span style={{ fontSize: "0.82rem", color: "#5f6368", fontWeight: 500 }}>
            {isHigh ? "Recommended for closer review today" : "Within expected range"}
          </span>
        </div>
      </div>
    );
  }

  if (widgetType === "trajectory_card") {
    const trajectories = data.normalized?.trajectories || [];
    return (
      <>
        {data.medicalHistory && (
          <MedicalHistoryCard history={data.medicalHistory} onOpenPdfPage={onOpenPdfPage} />
        )}
        {trajectories.length > 0 && (
          <BiomarkerTrendsCard trajectories={trajectories} onOpenPdfPage={onOpenPdfPage} />
        )}
      </>
    );
  }

  if (widgetType === "literature_card") {
    return (
      <div className="clean-card">
        <div className="card-title-row">
          <span className="card-kicker">📚 Clinical Guideline Reference (KDIGO / ADA / ICMR)</span>
          <span className="soft-badge badge-blue">{data.model || "Gemini 4 Neon"}</span>
        </div>
        <div style={{ fontSize: "0.84rem", fontWeight: 600, marginBottom: 8, color: "#1a73e8" }}>
          Query: {data.query}
        </div>
        <ProseWithPagePills text={String(data.answer || "")} onOpenPdfPage={onOpenPdfPage} />
      </div>
    );
  }

  if (widgetType === "sandbox_card") {
    const reportText = String(data.audit_report || "").replace(/<br\s*\/?>/gi, "\n");
    const failed = /\bFAIL\b/.test(reportText) && !/0\s*FAIL/i.test(reportText);
    return (
      <div className="clean-card">
        <div className="card-title-row">
          <span className="card-kicker">✅ Lab Calculation Check</span>
          <span className={`soft-badge ${failed ? "badge-amber" : "badge-green"}`}>
            {failed ? "Review Discrepancy" : "All Calculations Verified"}
          </span>
        </div>
        <ProseWithPagePills text={reportText} onOpenPdfPage={onOpenPdfPage} />
      </div>
    );
  }

  if (widgetType === "approval_gate_card") {
    return (
      <ClinicianSignOffPad
        sessionId={sessionId}
        proposal={data}
        onOpenPdfPage={onOpenPdfPage}
        onApproved={onApproved}
      />
    );
  }

  return null;
};

const ProseWithPagePills: React.FC<{
  text: string;
  onOpenPdfPage: (f: string, p: number, ctx?: string) => void;
}> = ({ text, onOpenPdfPage }) => {
  const paragraphs = text.split(/\n{2,}/);
  const regex = /\[([^\[\]]+?\.(?:pdf|jpg|jpeg|png|webp))[,\s]+p\.?\s*(\d+)\]/gi;

  const renderLine = (line: string, lineKey: number) => {
    const parts: React.ReactNode[] = [];
    let lastIndex = 0;
    let match: RegExpExecArray | null;
    regex.lastIndex = 0;

    while ((match = regex.exec(line)) !== null) {
      if (match.index > lastIndex) {
        parts.push(renderBold(line.slice(lastIndex, match.index), `${lineKey}-${lastIndex}`));
      }
      const fname = match[1].trim();
      const pg = Number(match[2]);
      parts.push(
        <button
          key={`${lineKey}-cite-${match.index}`}
          type="button"
          className="page-link-pill"
          style={{ margin: "0 3px" }}
          onClick={() => onOpenPdfPage(fname, pg, "Cited lab page")}
        >
          📄 {friendlyReportShort(fname)} • Page {pg}
        </button>
      );
      lastIndex = regex.lastIndex;
    }

    if (lastIndex < line.length) {
      parts.push(renderBold(line.slice(lastIndex), `${lineKey}-end`));
    }
    return parts;
  };

  const renderBold = (segment: string, keyPrefix: string) => {
    const subParts = segment.split(/\*\*(.+?)\*\*/g);
    return subParts.map((sp, i) =>
      i % 2 === 1 ? <strong key={`${keyPrefix}-b-${i}`}>{sp}</strong> : sp
    );
  };

  return (
    <div className="clean-prose">
      {paragraphs.map((para, pIdx) => (
        <p key={pIdx}>
          {para.split("\n").map((ln, lIdx, arr) => (
            <React.Fragment key={lIdx}>
              {renderLine(ln, lIdx)}
              {lIdx < arr.length - 1 && <br />}
            </React.Fragment>
          ))}
        </p>
      ))}
    </div>
  );
};
