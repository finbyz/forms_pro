/** Keep strategy wording consistent with Lead matching in Settings. */
export function recordStrategyLabel(strategy?: string | null, doctype?: string) {
  // A form saved before the field existed has null or "" here, which means Create New.
  const value = strategy || "Create New";
  if (doctype === "Lead") {
    if (value === "Create New") return "Create or update Lead by email";
    if (value === "Update Existing") return "Update Lead by email (create if new)";
  }
  return value;
}
