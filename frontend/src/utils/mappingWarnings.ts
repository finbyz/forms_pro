export type MappingWarning = { fieldname: string; label: string; message: string };

export function parseMappingWarnings(raw: unknown): MappingWarning[] {
  try {
    const parsed = typeof raw === "string" ? JSON.parse(raw) : raw;
    return Array.isArray(parsed) ? parsed.filter((warning) => typeof warning?.message === "string") : [];
  } catch {
    return [];
  }
}
