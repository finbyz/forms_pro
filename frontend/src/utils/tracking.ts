export interface TrackingMetadata {
  source_url?: string;
  referrer?: string;
  utm_source?: string;
  utm_medium?: string;
  utm_campaign?: string;
  utm_term?: string;
  utm_content?: string;
  gclid?: string;
  /** FB-22: the language the form was shown in. */
  language?: string;
}

export interface TrackingSourceInput {
  search: string;
  href: string;
  referrer?: string;
  isEmbedded?: boolean;
}

const UTM_AND_CLICK_KEYS = [
  "utm_source",
  "utm_medium",
  "utm_campaign",
  "utm_term",
  "utm_content",
  "gclid",
] as const;

function toLowerParamMap(search: string): Map<string, string> {
  const map = new Map<string, string>();
  if (!search) return map;
  const params = new URLSearchParams(search);
  params.forEach((value, key) => {
    const normalizedKey = key.toLowerCase();
    const trimmed = value.trim();
    if (trimmed && !map.has(normalizedKey)) {
      map.set(normalizedKey, trimmed);
    }
  });
  return map;
}

function safeHttpUrl(raw: string | null | undefined): string {
  const value = (raw || "").trim();
  if (!value) return "";
  try {
    const parsed = new URL(value);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return "";
    }
    return parsed.href;
  } catch {
    return "";
  }
}

/**
 * Extract page URL, referrer, UTM parameters, and GCLID for a submission.
 *
 * When embedded in an iframe, the host loader forwards the host page URL,
 * referrer, and UTM/GCLID query parameters onto the iframe's URL so the form
 * receives the visitor's real landing context across origins.
 */
export function extractTrackingMetadata(
  input: TrackingSourceInput
): TrackingMetadata {
  const queryMap = toLowerParamMap(input.search || "");
  const isEmbedded = Boolean(input.isEmbedded || queryMap.get("embed") === "1");

  const passedPageUrl = safeHttpUrl(
    queryMap.get("page_url") || queryMap.get("source_url")
  );
  const pageUrlQueryMap = passedPageUrl
    ? toLowerParamMap(new URL(passedPageUrl).search)
    : new Map<string, string>();

  const hostReferrer = safeHttpUrl(input.referrer);
  const passedReferrer = safeHttpUrl(queryMap.get("referrer"));

  const sourceUrl =
    passedPageUrl ||
    (isEmbedded ? hostReferrer : "") ||
    safeHttpUrl(input.href);

  // When embedded via our loader script (which passes page_url), an empty
  // `referrer` param means the host page had no upstream referrer; falling back
  // to document.referrer inside the iframe would only record the host itself.
  const referrer =
    passedReferrer || (isEmbedded && passedPageUrl ? "" : hostReferrer);

  const result: TrackingMetadata = {};
  if (sourceUrl) result.source_url = sourceUrl;
  if (referrer) result.referrer = referrer;

  for (const key of UTM_AND_CLICK_KEYS) {
    const val = queryMap.get(key) || pageUrlQueryMap.get(key) || "";
    if (val) {
      result[key] = val;
    }
  }

  return result;
}
