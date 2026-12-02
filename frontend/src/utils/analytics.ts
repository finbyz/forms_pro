/**
 * Google Tag Manager / Google Analytics on the standalone form page (FB-32).
 *
 * The IDs come from Forms Pro Settings. Only strict ID formats are accepted,
 * so a setting can never inject script. Inside an embed nothing is loaded:
 * the host page has its own tags and receives the events by postMessage.
 */
declare global {
  interface Window {
    dataLayer?: unknown[];
    gtag?: (...args: unknown[]) => void;
  }
}

const GTM_ID = /^GTM-[A-Z0-9]{4,12}$/;
const GA_ID = /^G-[A-Z0-9]{4,16}$/;
let loaded = false;

export function pushDataLayer(event: Record<string, unknown>) {
  if (typeof window === "undefined") return;
  window.dataLayer = window.dataLayer || [];
  // With GA only (no GTM) the event goes through gtag, so GA records it.
  if (window.gtag && typeof event.event === "string" && !String(event.event).startsWith("gtm.")) {
    const { event: name, ...params } = event;
    window.gtag("event", name, params);
    return;
  }
  window.dataLayer.push(event);
}

function addScript(src: string) {
  const script = document.createElement("script");
  script.async = true;
  script.src = src;
  document.head.appendChild(script);
}

export function loadAnalytics(ids: { gtm?: string | null; ga?: string | null }): "gtm" | "ga" | null {
  if (loaded || typeof document === "undefined") return null;
  const gtm = String(ids.gtm || "").trim().toUpperCase();
  const ga = String(ids.ga || "").trim().toUpperCase();
  if (GTM_ID.test(gtm)) {
    loaded = true;
    pushDataLayer({ "gtm.start": Date.now(), event: "gtm.js" });
    addScript(`https://www.googletagmanager.com/gtm.js?id=${encodeURIComponent(gtm)}`);
    return "gtm";
  }
  if (GA_ID.test(ga)) {
    loaded = true;
    window.dataLayer = window.dataLayer || [];
    window.gtag = function gtag() {
      // eslint-disable-next-line prefer-rest-params
      window.dataLayer!.push(arguments);
    };
    window.gtag("js", new Date());
    window.gtag("config", ga);
    addScript(`https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(ga)}`);
    return "ga";
  }
  return null;
}

/** For tests. */
export function _resetAnalytics() {
  loaded = false;
}
