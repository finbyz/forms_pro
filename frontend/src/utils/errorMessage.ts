/** Frappe UI keeps user-facing validation text in messages, separate from its API error summary. */
export function errorMessage(error: unknown, fallback: string): string {
  const detail = error as { messages?: unknown; message?: unknown } | null;
  const messages = Array.isArray(detail?.messages)
    ? detail.messages.filter((message): message is string =>
        typeof message === "string" && Boolean(message.trim())
      ).map((message) => message.trim())
    : [];
  if (messages.length) return [...new Set(messages)].join("\n");

  const message = typeof detail?.message === "string" ? detail.message.trim() : "";
  // A URL plus an exception name gives the form author no way to fix the problem.
  return message && !message.startsWith("/api/") ? message : fallback;
}
