import React from "react";
import { friendlyReportName, triggerFileDownload } from "../utils";

export type DrawerTab = "pdf" | "soap" | "fhir";

interface Props {
  isOpen: boolean;
  activeTab: DrawerTab;
  onSelectTab: (tab: DrawerTab) => void;
  onClose: () => void;
  pdfUrl: string;
  pdfFilename: string;
  pdfPage: number;
  signedPdfUrl: string | null;
  signedBy: string | null;
  fhirBundle: any | null;
}

export const SourceReportDrawer: React.FC<Props> = ({
  isOpen,
  activeTab,
  onSelectTab,
  onClose,
  pdfUrl,
  pdfFilename,
  pdfPage,
  signedPdfUrl,
  signedBy,
  fhirBundle,
}) => {
  if (!isOpen) return null;

  return (
    <aside className="side-drawer">
      <div className="drawer-header">
        <div className="drawer-tabs">
          <button
            type="button"
            className={`d-tab ${activeTab === "pdf" ? "active" : ""}`}
            onClick={() => onSelectTab("pdf")}
          >
            📄 Original Report
          </button>
          <button
            type="button"
            className={`d-tab ${activeTab === "soap" ? "active" : ""}`}
            onClick={() => onSelectTab("soap")}
          >
            🖨 Signed PDF
          </button>
          <button
            type="button"
            className={`d-tab ${activeTab === "fhir" ? "active" : ""}`}
            onClick={() => onSelectTab("fhir")}
          >
            🏥 Hospital Record
          </button>
        </div>
        <button type="button" className="icon-circle-btn" onClick={onClose} title="Close viewer">
          ✕
        </button>
      </div>

      {activeTab === "pdf" && (
        <div className="d-panel active">
          <div className="drawer-subbar">
            <span>
              <strong>{friendlyReportName(pdfFilename)}</strong> • Page {pdfPage}
            </span>
            {pdfUrl && (
              <a href={pdfUrl} target="_blank" rel="noopener noreferrer" className="text-link">
                Open full screen ↗
              </a>
            )}
          </div>
          {/\.(png|jpe?g|webp)(\?|#|$)/i.test(pdfFilename) ? (
            <div style={{ padding: 14, overflow: "auto", flex: 1, background: "#f8f9fa" }}>
              <img
                src={pdfUrl.split("#")[0]}
                alt={pdfFilename}
                style={{ width: "100%", borderRadius: 10, border: "1px solid #dadce0" }}
              />
            </div>
          ) : (
            <iframe
              key={pdfUrl}
              src={pdfUrl || "about:blank"}
              title="Original Clinical Document"
              className="pdf-frame"
            />
          )}
        </div>
      )}

      {activeTab === "soap" && (
        <div className="d-panel active">
          <div className="drawer-subbar">
            <span>
              {signedBy ? `✓ Signed by ${signedBy}` : "Waiting for doctor's approval"}
            </span>
            {signedPdfUrl && (
              <a
                href={`${signedPdfUrl.split("?")[0]}?download=true`}
                className="tonal-btn btn-sm"
                style={{ textDecoration: "none" }}
              >
                ⬇ Download PDF
              </a>
            )}
          </div>
          {signedPdfUrl ? (
            <iframe
              key={signedPdfUrl}
              src={signedPdfUrl}
              title="Signed Black-and-White Hospital Consultation PDF"
              className="pdf-frame"
            />
          ) : (
            <div className="clean-doc-preview">
              Once you click &quot;Approve &amp; Generate Hospital PDF&quot;, your clean black-and-white
              hospital consultation PDF will appear here ready to print or download.
            </div>
          )}
        </div>
      )}

      {activeTab === "fhir" && (
        <div className="d-panel active">
          <div className="drawer-subbar">
            <span>Hospital Record Export (Ready after doctor&apos;s sign-off)</span>
            <button
              type="button"
              className="tonal-btn btn-sm"
              disabled={!fhirBundle || !signedBy}
              onClick={() =>
                fhirBundle &&
                triggerFileDownload(
                  "Hospital_Patient_Record.json",
                  JSON.stringify(fhirBundle, null, 2),
                  "application/fhir+json"
                )
              }
            >
              ⬇ Export Record
            </button>
          </div>
          <div className="clean-doc-preview">
            {fhirBundle
              ? "Standardized hospital record is ready for export once you approve the consultation note."
              : "Hospital export record will be prepared automatically after lab review."}
          </div>
        </div>
      )}
    </aside>
  );
};
