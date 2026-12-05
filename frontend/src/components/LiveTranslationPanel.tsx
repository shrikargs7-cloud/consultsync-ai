import React, { useEffect, useRef, useState } from "react";
import { Headphones, Mic, QrCode, Square, Volume2, Wifi, WifiOff, Copy, Check } from "lucide-react";

export interface TranslationTurn {
  id: string;
  speaker: "doctor" | "patient";
  detectedLanguage: string;
  targetLanguage: string;
  originalText: string;
  translatedText: string;
  latencyMs?: number;
  audioDataUrl?: string | null;
}

interface Props {
  sessionId: string;
  role: "doctor" | "patient";
  initialLanguage?: string;
  patientName?: string;
  facilityName?: string;
}

const LANGUAGES = ["Kannada", "Hindi", "Tamil", "Telugu", "Marathi", "Bengali", "English"];

export const LiveTranslationPanel: React.FC<Props> = ({
  sessionId,
  role,
  initialLanguage = "Kannada",
  patientName,
  facilityName,
}) => {
  const [wsConnected, setWsConnected] = useState(false);
  const [doctorConnected, setDoctorConnected] = useState(role === "doctor");
  const [patientConnected, setPatientConnected] = useState(role === "patient");
  const [patientLang, setPatientLang] = useState(initialLanguage);
  const [turns, setTurns] = useState<TranslationTurn[]>([]);
  const [recording, setRecording] = useState(false);
  const [recSeconds, setRecSeconds] = useState(0);
  const [translatingSpeaker, setTranslatingSpeaker] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [showQr, setShowQr] = useState(true);
  const [copied, setCopied] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<number | null>(null);
  const audioPlayerRef = useRef<HTMLAudioElement | null>(null);

  const origin = window.location.origin;
  const patientJoinUrl = `${origin}/?mode=patient&session=${encodeURIComponent(sessionId)}&lang=${encodeURIComponent(patientLang)}`;
  const qrImgUrl = `/api/civic/session-qr/${encodeURIComponent(sessionId)}?lang=${encodeURIComponent(patientLang)}&base_url=${encodeURIComponent(origin)}`;

  useEffect(() => {
    if (!sessionId) return;
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const url = `${proto}//${window.location.host}/ws/translate/${encodeURIComponent(sessionId)}?role=${role}&lang=${encodeURIComponent(patientLang)}`;
    const ws = new WebSocket(url);
    wsRef.current = ws;

    ws.onopen = () => {
      setWsConnected(true);
      setErrorMsg(null);
    };

    ws.onclose = () => {
      setWsConnected(false);
    };

    ws.onerror = () => {
      setErrorMsg("Live translation connection interrupted.");
    };

    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.type === "presence") {
        setDoctorConnected(Boolean(msg.doctorConnected));
        setPatientConnected(Boolean(msg.patientConnected));
        if (msg.patientLanguage) setPatientLang(msg.patientLanguage);
      } else if (msg.type === "history" && Array.isArray(msg.turns)) {
        setTurns(msg.turns);
      } else if (msg.type === "status" && msg.state === "translating") {
        setTranslatingSpeaker(msg.speaker);
      } else if (msg.type === "translation") {
        setTranslatingSpeaker(null);
        const audioDataUrl = msg.audioBase64
          ? `data:${msg.audioMime || "audio/wav"};base64,${msg.audioBase64}`
          : null;
        const entry: TranslationTurn = {
          id: msg.id || `tr-${Date.now()}`,
          speaker: msg.speaker,
          detectedLanguage: msg.detectedLanguage || "",
          targetLanguage: msg.targetLanguage || "",
          originalText: msg.originalText || "",
          translatedText: msg.translatedText || "",
          latencyMs: msg.latencyMs,
          audioDataUrl,
        };
        setTurns((prev) => [...prev, entry]);

        // Auto-play translated audio directly into the listener's headset
        if (msg.speaker !== role && audioDataUrl && audioPlayerRef.current) {
          audioPlayerRef.current.src = audioDataUrl;
          audioPlayerRef.current.play().catch(() => {
            // If mobile Safari blocks autoplay, user can tap the Play button on the bubble
          });
        }
      } else if (msg.type === "error") {
        setTranslatingSpeaker(null);
        setErrorMsg(msg.message || "Translation failed.");
      }
    };

    return () => {
      ws.close();
      wsRef.current = null;
    };
  }, [sessionId, role]);

  const handleLanguageChange = (newLang: string) => {
    setPatientLang(newLang);
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ action: "set_language", language: newLang }));
    }
  };

  const toggleSpeak = async () => {
    setErrorMsg(null);
    if (recording && recorderRef.current) {
      recorderRef.current.stop();
      if (timerRef.current) window.clearInterval(timerRef.current);
      setRecording(false);
      return;
    }

    try {
      // Unlock audio playback on mobile Safari/Chrome during this user gesture
      if (audioPlayerRef.current) {
        audioPlayerRef.current.muted = false;
      }
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const preferredMime = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"].find(
        (m) => typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(m)
      );
      const recorder = preferredMime
        ? new MediaRecorder(stream, { mimeType: preferredMime })
        : new MediaRecorder(stream);
      recorderRef.current = recorder;
      chunksRef.current = [];
      setRecSeconds(0);

      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };

      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const chosenMime = recorder.mimeType || preferredMime || "audio/webm";
        const blob = new Blob(chunksRef.current, { type: chosenMime });
        if (blob.size < 200) {
          setErrorMsg("Recording was too short. Please hold/speak for at least 1 second.");
          return;
        }
        const buf = await blob.arrayBuffer();
        const bytes = new Uint8Array(buf);
        let binary = "";
        for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
        const b64 = btoa(binary);

        if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
          wsRef.current.send(
            JSON.stringify({
              action: "speak",
              mimeType: chosenMime,
              data: b64,
            })
          );
        }
      };

      recorder.start();
      setRecording(true);
      timerRef.current = window.setInterval(() => setRecSeconds((s) => s + 1), 1000);
    } catch {
      setErrorMsg("Microphone access blocked. Make sure you opened the HTTPS link and allowed mic permission.");
    }
  };

  const copyJoinLink = () => {
    navigator.clipboard?.writeText(patientJoinUrl);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  // Dedicated clean full-screen Mobile Patient Headset View
  if (role === "patient") {
    return (
      <div className="patient-mobile-shell">
        <audio ref={audioPlayerRef} style={{ display: "none" }} />
        <div className="patient-mobile-card">
          <div className="patient-mobile-top">
            <div className="civic-kicker">
              <Headphones size={16} />
              <span>ConsultSync Bengaluru • Patient Headset</span>
            </div>
            <span className={`presence-pill ${doctorConnected ? "online" : "waiting"}`}>
              {wsConnected ? <Wifi size={13} /> : <WifiOff size={13} />}
              {doctorConnected ? "Doctor Connected" : "Waiting for Doctor"}
            </span>
          </div>

          <h2 style={{ margin: "6px 0 4px", fontSize: 21, color: "#1f1f1f" }}>
            Live Two-Way Translation
          </h2>
          <p style={{ margin: "0 0 14px", fontSize: 13, color: "#5f6368" }}>
            Wear your headset. Speak in <strong>{patientLang}</strong> — the doctor hears English, and you hear the doctor in <strong>{patientLang}</strong>.
          </p>

          <div className="patient-lang-row">
            <label htmlFor="patient-lang-sel">My Language:</label>
            <select
              id="patient-lang-sel"
              className="clean-select"
              value={patientLang}
              onChange={(e) => handleLanguageChange(e.target.value)}
            >
              {LANGUAGES.map((l) => (
                <option key={l} value={l}>
                  {l}
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            className={`big-headset-mic-btn ${recording ? "recording" : ""}`}
            onClick={toggleSpeak}
            disabled={!wsConnected}
          >
            {recording ? <Square size={28} /> : <Mic size={30} />}
            <span>
              {recording
                ? `Tap to Send (${recSeconds}s)`
                : `Tap to Speak (${patientLang} → Doctor)`}
            </span>
          </button>

          {translatingSpeaker && (
            <div className="translate-status-bar">
              <Volume2 size={15} /> Translating {translatingSpeaker}'s voice live...
            </div>
          )}
          {errorMsg && <div className="translate-error-bar">{errorMsg}</div>}

          <div className="translate-feed patient-feed">
            {turns.length === 0 ? (
              <div className="translate-empty">
                Conversation captions will appear here as you and the doctor speak.
              </div>
            ) : (
              turns.map((t) => (
                <div key={t.id} className={`translate-bubble speaker-${t.speaker}`}>
                  <div className="translate-bubble-meta">
                    <strong>{t.speaker === "patient" ? "You (Patient)" : "Doctor"}</strong>
                    <span>
                      {t.detectedLanguage} → {t.targetLanguage}
                    </span>
                  </div>
                  <div className="translate-main-text">
                    {t.speaker === "doctor" ? t.translatedText : t.originalText}
                  </div>
                  <div className="translate-sub-text">
                    {t.speaker === "doctor" ? `Doctor (EN): ${t.originalText}` : `Sent to Doctor (EN): ${t.translatedText}`}
                  </div>
                  {t.audioDataUrl && (
                    <audio controls src={t.audioDataUrl} style={{ width: "100%", height: 32, marginTop: 6 }} />
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    );
  }

  // Doctor Console Live Two-Way Headset Translation Dock + QR Code
  return (
    <div className="doctor-translate-dock">
      <audio ref={audioPlayerRef} style={{ display: "none" }} />

      <div className="dock-header">
        <div className="dock-title-group">
          <Headphones size={18} color="#1a73e8" />
          <div>
            <strong>Live Two-Way Headset Translation</strong>
            <span className="dock-sub">
              {patientName ? `${patientName} • ` : ""}
              {facilityName || "BBMP Namma Clinic OPD"}
            </span>
          </div>
        </div>

        <div className="dock-controls">
          <span className={`presence-pill ${patientConnected ? "online" : "waiting"}`}>
            {patientConnected ? "Patient Headset Connected" : "Waiting for Patient QR Scan"}
          </span>

          <select
            className="clean-select"
            value={patientLang}
            onChange={(e) => handleLanguageChange(e.target.value)}
            title="Patient Spoken Language"
          >
            {LANGUAGES.map((l) => (
              <option key={l} value={l}>
                Patient: {l}
              </option>
            ))}
          </select>

          <button type="button" className="ghost-btn" onClick={() => setShowQr((s) => !s)}>
            <QrCode size={15} style={{ verticalAlign: "text-bottom", marginRight: 4 }} />
            {showQr ? "Hide QR" : "Patient QR"}
          </button>

          <button
            type="button"
            className={`google-blue-btn ${recording ? "recording-btn" : ""}`}
            onClick={toggleSpeak}
            disabled={!wsConnected}
          >
            {recording ? <Square size={14} style={{ marginRight: 5 }} /> : <Mic size={15} style={{ marginRight: 5 }} />}
            {recording ? `Stop & Send (${recSeconds}s)` : `Doctor Speak (EN → ${patientLang})`}
          </button>
        </div>
      </div>

      <div className="dock-body">
        {showQr && (
          <div className="dock-qr-box">
            <img src={qrImgUrl} alt="Scan to join Patient Headset Translation" width={136} height={136} />
            <div className="dock-qr-caption">
              <strong>Scan on Patient Phone</strong>
              <span>Opens 1-tap {patientLang} headset view</span>
              <div style={{ display: "flex", gap: 6, marginTop: 6, justifyContent: "center" }}>
                <button type="button" className="ghost-btn" style={{ fontSize: 11.5, padding: "4px 8px" }} onClick={copyJoinLink}>
                  {copied ? <Check size={12} /> : <Copy size={12} />} {copied ? "Copied" : "Copy Link"}
                </button>
                <a
                  href={patientJoinUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="ghost-btn"
                  style={{ fontSize: 11.5, padding: "4px 8px", textDecoration: "none" }}
                >
                  Open Tab ↗
                </a>
              </div>
            </div>
          </div>
        )}

        <div className="dock-transcript-col">
          {translatingSpeaker && (
            <div className="translate-status-bar">
              <Volume2 size={14} /> Translating {translatingSpeaker}'s voice and streaming to headset...
            </div>
          )}
          {errorMsg && <div className="translate-error-bar">{errorMsg}</div>}

          <div className="translate-feed doctor-feed">
            {turns.length === 0 ? (
              <div className="translate-empty">
                Scan the QR code on the patient's phone (or click <strong>Open Tab ↗</strong> to test), put on headsets, and speak. Patient speech plays in English on the Doctor's headset; Doctor speech plays in {patientLang} on the Patient's headset.
              </div>
            ) : (
              turns.map((t) => (
                <div key={t.id} className={`translate-bubble speaker-${t.speaker}`}>
                  <div className="translate-bubble-meta">
                    <strong>{t.speaker === "doctor" ? "Doctor (You)" : "Patient"}</strong>
                    <span>
                      {t.detectedLanguage} → {t.targetLanguage}
                      {t.latencyMs ? ` • ${(t.latencyMs / 1000).toFixed(1)}s` : ""}
                    </span>
                  </div>
                  <div className="translate-main-text">
                    {t.speaker === "patient" ? t.translatedText : t.originalText}
                  </div>
                  <div className="translate-sub-text">
                    {t.speaker === "patient"
                      ? `Patient (${t.detectedLanguage}): ${t.originalText}`
                      : `Played to Patient (${t.targetLanguage}): ${t.translatedText}`}
                  </div>
                  {t.audioDataUrl && (
                    <audio controls src={t.audioDataUrl} style={{ width: "100%", height: 30, marginTop: 6 }} />
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
