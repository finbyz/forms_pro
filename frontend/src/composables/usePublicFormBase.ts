import { computed, ref } from "vue";
import { createResource } from "frappe-ui";

/**
 * Where visitors open a form: the "Public Form Address" in Forms Pro Settings
 * (for example https://forms.megasol.ch), else this site's own address. Share
 * links and embed codes start with it, so a form is never handed out on the
 * internal ERP address by accident.
 *
 * `loading` is true until the address has been read. Copy and share actions
 * stay disabled until then. If the read fails, the site's own address is used
 * and the next caller reads it again.
 */
const configured = ref("");
const loaded = ref(false);
let requested = false;

function load() {
    if (requested) return;
    requested = true;
    createResource({
        url: "forms_pro.api.settings.get_public_form_url",
        auto: true,
        onSuccess(url: string) {
            configured.value = (url || "").replace(/\/+$/, "");
            loaded.value = true;
        },
        onError() {
            requested = false;
            loaded.value = true;
        },
    });
}

export function usePublicFormBase() {
    load();
    return {
        publicBase: computed(() => configured.value || window.location.origin),
        loading: computed(() => !loaded.value),
    };
}
