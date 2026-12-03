/**
 * `Form Field.field_settings`: one JSON column for options only some field
 * types need. Mirrors forms_pro/services/field_settings.py.
 */

export type HelpStyle = {
  color?: string;
  /** "small" | "normal" | "large" or a CSS size like "14px" */
  size?: string;
  /** "inherit" (form font) or a font family name */
  font?: string;
};

export type UploadSettings = {
  file_types?: string[];
  max_size_mb?: number;
  max_files?: number;
};

export type ConsentSettings = {
  link_text?: string;
  link_url?: string;
};

export type ConsentSegment =
  | { type: "text"; text: string }
  | { type: "link"; text: string; url: string };

/**
 * Normalize a URL pasted or typed into a Consent link field or consent notice.
 * Accepts http(s):// URLs, site-relative /paths (not protocol-relative //),
 * and bare web domains like "megasol.ch/privacy" (upgraded to https://).
 * Rejects unsafe schemes (javascript:, data:, vbscript:, etc.).
 */
export function normalizeConsentUrl(raw: unknown): string {
  const cleaned = String(raw ?? "")
    .replace(/[\u200B-\u200D\uFEFF\r\n]+/g, "")
    .trim();
  if (!cleaned || /[\s<>]/.test(cleaned)) return "";

  if (cleaned.startsWith("/")) {
    return cleaned.startsWith("//") ? "" : cleaned;
  }

  if (/^[a-z][a-z0-9+.-]*:/i.test(cleaned)) {
    if (!/^https?:\/\//i.test(cleaned)) return "";
    try {
      const parsed = new URL(cleaned);
      if (parsed.username || parsed.password || !parsed.hostname) return "";
      return cleaned;
    } catch {
      return "";
    }
  }

  try {
    const candidate = `https://${cleaned}`;
    const parsed = new URL(candidate);
    if (
      parsed.username ||
      parsed.password ||
      !parsed.hostname ||
      (!parsed.hostname.includes(".") && parsed.hostname !== "localhost")
    ) {
      return "";
    }
    return candidate;
  } catch {
    return "";
  }
}

export function isValidConsentUrlInput(raw: unknown): boolean {
  const trimmed = String(raw ?? "")
    .replace(/[\u200B-\u200D\uFEFF\r\n]+/g, "")
    .trim();
  return !trimmed || normalizeConsentUrl(trimmed) !== "";
}

const INLINE_URL_RE = /(https?:\/\/[^\s<>]+)/gi;

function pushTextWithInlineLinks(segments: ConsentSegment[], text: string) {
  if (!text) return;
  let lastIndex = 0;
  for (const match of text.matchAll(INLINE_URL_RE)) {
    const start = match.index ?? 0;
    let rawUrl = match[0];
    let trailing = "";
    const punctMatch = /[.,;:!?)]+$/.exec(rawUrl);
    if (punctMatch) {
      trailing = punctMatch[0];
      rawUrl = rawUrl.slice(0, -trailing.length);
    }
    const safeUrl = normalizeConsentUrl(rawUrl);
    if (start > lastIndex) {
      segments.push({ type: "text", text: text.slice(lastIndex, start) });
    }
    if (safeUrl) {
      segments.push({ type: "link", text: rawUrl, url: safeUrl });
    } else {
      segments.push({ type: "text", text: rawUrl });
    }
    if (trailing) {
      segments.push({ type: "text", text: trailing });
    }
    lastIndex = start + match[0].length;
  }
  if (lastIndex < text.length) {
    segments.push({ type: "text", text: text.slice(lastIndex) });
  }
}

/**
 * Split a Consent field's label and consent settings into renderable text/link
 * segments. Replaces `{link}` with the configured link text/URL; without
 * `{link}` in the label, appends the link at the end (FB-18). Also turns any
 * URL pasted directly into the label text into a clickable link.
 */
export function buildConsentSegments(field: Record<string, any> | undefined | null): ConsentSegment[] {
  const consent = parseFieldSettings(field?.field_settings).consent ?? {};
  const linkUrl = normalizeConsentUrl(consent.link_url);
  const rawLinkText = String(field?._consent_link_text || consent.link_text || "").trim();
  const displayLinkText = rawLinkText || (linkUrl ? String(consent.link_url || "").trim() : "");
  const label = String(field?.label ?? "");

  const segments: ConsentSegment[] = [];
  const appendConfiguredLink = () => {
    if (!displayLinkText) return;
    if (linkUrl) {
      segments.push({ type: "link", text: displayLinkText, url: linkUrl });
    } else {
      segments.push({ type: "text", text: displayLinkText });
    }
  };

  if (label.includes("{link}")) {
    const chunks = label.split("{link}");
    chunks.forEach((chunk, index) => {
      pushTextWithInlineLinks(segments, chunk);
      if (index < chunks.length - 1) appendConfiguredLink();
    });
  } else {
    pushTextWithInlineLinks(segments, label);
    if (displayLinkText && (linkUrl || rawLinkText)) {
      if (label && !/\s$/.test(label)) {
        segments.push({ type: "text", text: " " });
      }
      appendConfiguredLink();
    }
  }
  return segments;
}

/** Plain-text label for validation messages on a Consent field. */
export function formatConsentLabel(field: Record<string, any> | undefined | null): string {
  const label = String(field?.label ?? "");
  const consent = parseFieldSettings(field?.field_settings).consent ?? {};
  const linkText = String(
    field?._consent_link_text || consent.link_text || consent.link_url || ""
  ).trim();
  if (!label.includes("{link}")) return label || linkText;
  return label.replaceAll("{link}", linkText).replace(/\s+/g, " ").trim();
}

export type FieldTranslation = {
  label?: string;
  description?: string;
  placeholder?: string;
  /** answer option -> translated text shown to the visitor */
  options?: Record<string, string>;
  link_text?: string;
};

export type FieldSettings = {
  help_style?: HelpStyle;
  upload?: UploadSettings;
  consent?: ConsentSettings;
  value_map?: Record<string, string>;
  update_rule?: "Add" | "Fill if empty" | "Overwrite" | "";
  translations?: Record<string, FieldTranslation>;
};

/** The client's proposal for FB-17. */
export const UPLOAD_TYPE_CHOICES = [
  "pdf",
  "jpg",
  "jpeg",
  "png",
  "heic",
  "dwg",
  "dxf",
  "zip",
  "gif",
  "webp",
  "doc",
  "docx",
  "xls",
  "xlsx",
  "csv",
  "txt",
];
export const DEFAULT_UPLOAD_TYPES = ["pdf", "jpg", "jpeg", "png", "heic", "dwg", "dxf", "zip"];
export const DEFAULT_MAX_SIZE_MB = 50;
export const DEFAULT_MAX_FILES = 10;

export function parseFieldSettings(raw: unknown): FieldSettings {
  if (!raw) return {};
  if (typeof raw === "object") return raw as FieldSettings;
  try {
    const value = JSON.parse(String(raw));
    return value && typeof value === "object" && !Array.isArray(value) ? value : {};
  } catch {
    return {};
  }
}

/** Serialise, dropping empty keys so an untouched field stays `null`. */
export function serializeFieldSettings(settings: FieldSettings): string | null {
  const clean: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(settings)) {
    if (value === undefined || value === null || value === "") continue;
    if (typeof value === "object" && !Array.isArray(value) && Object.keys(value).length === 0) continue;
    clean[key] = value;
  }
  return Object.keys(clean).length ? JSON.stringify(clean) : null;
}

const SIZE_PRESETS: Record<string, string> = {
  small: "0.75rem",
  normal: "0.875rem",
  large: "1rem",
  xlarge: "1.125rem",
};

/** Inline style for a field's help text (FB-16). Only safe CSS values pass. */
export function helpTextStyle(field: { field_settings?: unknown }): Record<string, string> {
  const style = parseFieldSettings(field?.field_settings).help_style || {};
  const css: Record<string, string> = {};
  if (style.color && /^#[0-9a-fA-F]{3,8}$|^[a-zA-Z]{3,20}$/.test(style.color)) css.color = style.color;
  if (style.size) {
    const size = SIZE_PRESETS[style.size] ?? style.size;
    if (/^\d+(\.\d+)?(px|rem|em)$/.test(size)) css.fontSize = size;
  }
  if (style.font && style.font !== "inherit" && /^[\w\s,'"-]{1,80}$/.test(style.font)) {
    css.fontFamily = style.font;
  }
  return css;
}

export function uploadRules(field: { field_settings?: unknown }) {
  const upload = parseFieldSettings(field?.field_settings).upload || {};
  const types = (upload.file_types?.length ? upload.file_types : DEFAULT_UPLOAD_TYPES).map((t) =>
    String(t).toLowerCase().replace(/^\./, "")
  );
  const sizeMb = Math.min(Math.max(Number(upload.max_size_mb) || DEFAULT_MAX_SIZE_MB, 0.1), 100);
  const maxFiles = Math.min(Math.max(Math.trunc(Number(upload.max_files) || DEFAULT_MAX_FILES), 1), 20);
  return { types, maxSize: Math.floor(sizeMb * 1024 * 1024), maxSizeMb: sizeMb, maxFiles };
}

/** The `accept` attribute for a file input. */
export function acceptAttribute(types: string[]): string {
  return types.map((t) => `.${t}`).join(",");
}

/** File URLs held by an Attach answer: one URL or a JSON list. */
export function fileUrls(value: unknown): string[] {
  if (!value) return [];
  if (Array.isArray(value)) return value.filter((v) => typeof v === "string" && v);
  const text = String(value).trim();
  if (text.startsWith("[")) {
    try {
      const parsed = JSON.parse(text);
      return Array.isArray(parsed) ? parsed.filter((v) => typeof v === "string" && v) : [];
    } catch {
      return [text];
    }
  }
  return text ? [text] : [];
}
