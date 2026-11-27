export function friendlyReportName(fname: string): string {
  if (!fname) return "Lab Report";
  const clean = fname.replace(/\.pdf$/i, "").replace(/^\d+_/, "");
  const parts = clean.split("_");
  if (parts.length >= 2) {
    const datePart = parts[0].replace(/([A-Za-z]+)(\d{4})/, "$1 $2");
    const labPart = parts[1].replace(/([a-z])([A-Z])/g, "$1 $2");
    return `${datePart} • ${labPart}`;
  }
  return clean;
}

export function friendlyReportShort(fname: string): string {
  const clean = (fname || "").replace(/\.pdf$/i, "").replace(/^\d+_/, "");
  const first = clean.split("_")[0] || "Report";
  return first.replace(/([A-Za-z]+)(\d{4})/, "$1 $2");
}

export function triggerFileDownload(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
}
