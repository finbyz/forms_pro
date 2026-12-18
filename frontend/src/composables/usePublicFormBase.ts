import { computed, ref } from "vue";
import { createResource } from "frappe-ui";

/**
 * Where visitors open a form: the "Public Form Address" in Forms Pro Settings
 * (for example https://forms.megasol.ch), else this site's own address. Share
 * links and embed codes start with it, so a form is never handed out on the
 * internal ERP address by accident.
 */
const configured = ref("");
let requested = false;

function load() {
    if (requested) return;
    requested = true;
    createResource({
        url: "forms_pro.api.settings.get_public_form_url",
        auto: true,
        onSuccess(url: string) {
            configured.value = (url || "").replace(/\/+$/, "");
        },
        onError() {
            requested = false;
        },
    });
}

export function usePublicFormBase() {
    load();
    return computed(() => configured.value || window.location.origin);
}
