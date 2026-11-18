export function safeWebUrl(raw: unknown): string {
  if (typeof raw !== "string" || !raw.trim()) return "";
  try {
    const url = new URL(raw.trim());
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return "";
    return url.href;
  } catch {
    return "";
  }
}

export function loadFormStylesheet(raw: unknown, onError?: () => void): () => void {
  const url = safeWebUrl(raw);
  if (!url) return () => {};
  const link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = url;
  link.dataset.formsProStylesheet = "true";
  link.onerror = () => onError?.();
  document.head.appendChild(link);
  return () => {
    link.onerror = null;
    link.remove();
  };
}
