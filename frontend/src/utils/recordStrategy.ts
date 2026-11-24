/** Keep strategy wording consistent with Lead matching in Settings. */
export function recordStrategyLabel(strategy = "Create New", doctype?: string) {
  if (doctype === "Lead") {
    if (strategy === "Create New") return "Create or update Lead by email";
    if (strategy === "Update Existing") return "Update Lead by email (create if new)";
  }
  return strategy;
}
