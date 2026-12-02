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
