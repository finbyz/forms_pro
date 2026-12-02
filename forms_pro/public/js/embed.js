// Legacy loader: <div data-forms-pro="<route>" data-forms-pro-domain="https://..."></div>
// New embeds use the snippet from the Share & Embed tab
// (forms_pro.api.v1.public.get_embed_script). This one is kept for pages that
// still include it, and passes the same tracking as the new loader (FB-25):
// page URL, referrer, UTM parameters, GCLID and language.
(function () {
    function trackingParams() {
        var params = new URLSearchParams();
        params.set("embed", "1");
        if (window.location && window.location.href) params.set("page_url", window.location.href);
        if (document.referrer) params.set("referrer", document.referrer);
        if (window.location && window.location.search) {
            new URLSearchParams(window.location.search).forEach(function (value, key) {
                var lower = key.toLowerCase();
                if (lower.indexOf("utm_") === 0 || lower === "gclid" || lower === "lang") params.set(lower, value);
            });
        }
        var lang = (document.documentElement && document.documentElement.lang) || "";
        if (lang && !params.has("lang")) params.set("lang", lang.slice(0, 2).toLowerCase());
        return params;
    }

    function init() {
        var elements = document.querySelectorAll("[data-forms-pro]");

        elements.forEach(function (el) {
            if (el.dataset.formsProLoaded) return;
            el.dataset.formsProLoaded = "true";

            var route = el.getAttribute("data-forms-pro");
            var domain = (el.getAttribute("data-forms-pro-domain") || window.location.origin).replace(/\/+$/, "");
            var params = trackingParams();
            if (el.getAttribute("data-lang")) params.set("lang", el.getAttribute("data-lang"));

            var iframe = document.createElement("iframe");
            iframe.src = domain + "/forms/p/" + route.split("/").map(encodeURIComponent).join("/") + "?" + params.toString();
            iframe.style.width = "100%";
            iframe.style.border = "none";
            iframe.style.height = "600px";
            iframe.setAttribute("title", "Form");

            el.appendChild(iframe);

            window.addEventListener("message", function (event) {
                if (event.source !== iframe.contentWindow) return;
                var data = event.data;
                // The form posts an object; very old builds posted a JSON string.
                if (typeof data === "string") {
                    try {
                        data = JSON.parse(data);
                    } catch (e) {
                        return;
                    }
                }
                if (!data || data.source !== "forms-pro") return;
                if (data.event === "formspro:resize" && data.height) {
                    iframe.style.height = data.height + "px";
                    iframe.scrolling = "no";
                } else if (data.event === "formspro:view") {
                    window.dataLayer = window.dataLayer || [];
                    window.dataLayer.push({ event: "formspro_form_view", form_name: data.form, form_route: data.route });
                } else if (data.event === "formspro:submitted") {
                    document.dispatchEvent(new CustomEvent("formspro:submitted", { detail: data }));
                    window.dispatchEvent(new CustomEvent("forms-pro-submitted", { detail: data }));
                    window.dataLayer = window.dataLayer || [];
                    window.dataLayer.push({
                        event: "formspro_form_submit",
                        form_name: data.form,
                        form_route: data.route,
                        submission_id: data.submission_id,
                    });
                }
            });
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
