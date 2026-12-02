<script setup lang="ts">
/**
 * Settings tab sections added for the Megasol feedback:
 *  - Notification (FB-27): e-mail the team on each submission.
 *  - Consent notice (FB-28): "By submitting this form ..." above Submit.
 *  - Languages (FB-22): languages the form offers and its form-level texts
 *    per language. Field texts are translated in the field panel after
 *    choosing a language in the editor header.
 */
import { computed, ref, watch } from "vue";
import { FormControl } from "frappe-ui";
import { useEditForm } from "@/stores/editForm";
import { LANGUAGE_NAMES, SUPPORTED_LANGUAGES, formLanguages, normaliseLang, type Lang } from "@/utils/formI18n";

const editFormStore = useEditForm();
const form = computed<any>(() => editFormStore.formResource?.doc || {});

function save(key: string, value: unknown) {
    const doc = editFormStore.formResource?.doc;
    if (!doc || doc[key] === value) return;
    doc[key] = value;
    editFormStore.formResource.isDirty = true;
    editFormStore.triggerAutosave();
}

/* FB-27 */
const recipients = ref("");
watch(
    () => form.value.notification_recipients,
    (v) => (recipients.value = v || ""),
    { immediate: true }
);

/* FB-28 */
const consentNotice = ref("");
watch(
    () => form.value.consent_notice,
    (v) => (consentNotice.value = v || ""),
    { immediate: true }
);

/* FB-22 */
const defaultLanguage = computed(() => normaliseLang(form.value.default_language) || "");
const offered = computed(() => formLanguages(form.value));
function setDefaultLanguage(code: string) {
    save("default_language", code);
}
function toggleLanguage(code: Lang, on: boolean) {
    const others = offered.value.filter((c) => c !== defaultLanguage.value && c !== code);
    if (on) others.push(code);
    save("languages", others.join("\n"));
}

const translations = computed<Record<string, Record<string, any>>>(() => {
    try {
        const parsed = JSON.parse(form.value.translations_json || "{}");
        return parsed && typeof parsed === "object" ? parsed : {};
    } catch {
        return {};
    }
});
const translatedLanguages = computed(() => offered.value.filter((c) => c !== defaultLanguage.value));
const FORM_TEXTS = [
    { key: "title", label: "Form title", type: "text" },
    { key: "description", label: "Form description", type: "textarea" },
    { key: "success_title", label: "Thank-you title", type: "text" },
    { key: "success_description", label: "Thank-you text", type: "textarea" },
    { key: "consent_notice", label: "Consent notice", type: "textarea" },
] as const;
function setText(lang: string, key: string, value: string) {
    const next = JSON.parse(JSON.stringify(translations.value));
    next[lang] = { ...(next[lang] || {}), [key]: value || undefined };
    save("translations_json", JSON.stringify(next));
}
const pageBreaks = computed(() =>
    (form.value.fields || []).filter((f: any) => f.fieldtype === "Page Break" && f.fieldname)
);
function setStep(lang: string, fieldname: string, value: string) {
    const next = JSON.parse(JSON.stringify(translations.value));
    const entry = { ...(next[lang] || {}) };
    entry.steps = { ...(entry.steps || {}), [fieldname]: value || undefined };
    next[lang] = entry;
    save("translations_json", JSON.stringify(next));
}
</script>

<template>
    <section class="bg-surface-base rounded-6 border border-outline-gray-1 p-5" data-testid="settings-notification">
        <div class="flex items-center gap-2 mb-5">
            <lucide-bell class="w-4 h-4 text-ink-gray-6" aria-hidden="true" />
            <h3 class="text-base-semibold text-ink-gray-8">Notification</h3>
        </div>
        <div class="space-y-3">
            <label class="flex items-center gap-2 text-sm text-ink-gray-8">
                <input
                    type="checkbox"
                    :checked="!!form.notify_on_submission"
                    @change="save('notify_on_submission', ($event.target as HTMLInputElement).checked ? 1 : 0)"
                />
                E-mail the team on each submission (answers and links to the record)
            </label>
            <template v-if="form.notify_on_submission">
                <FormControl
                    type="textarea"
                    variant="subtle"
                    size="sm"
                    label="Recipients"
                    placeholder="sales@megasol.ch"
                    description="E-mail addresses or user IDs, one per line."
                    v-model="recipients"
                    @blur="save('notification_recipients', recipients)"
                />
                <label class="flex items-center gap-2 text-sm text-ink-gray-8">
                    <input
                        type="checkbox"
                        :checked="!!form.notify_record_owner"
                        @change="save('notify_record_owner', ($event.target as HTMLInputElement).checked ? 1 : 0)"
                    />
                    Also notify the record's owner and assignees
                </label>
            </template>
        </div>
    </section>

    <section class="bg-surface-base rounded-6 border border-outline-gray-1 p-5" data-testid="settings-consent">
        <div class="flex items-center gap-2 mb-5">
            <lucide-shield-check class="w-4 h-4 text-ink-gray-6" aria-hidden="true" />
            <h3 class="text-base-semibold text-ink-gray-8">Consent notice</h3>
        </div>
        <div class="space-y-3">
            <label class="flex items-center gap-2 text-sm text-ink-gray-8">
                <input
                    type="checkbox"
                    :checked="!!form.show_consent_notice"
                    @change="save('show_consent_notice', ($event.target as HTMLInputElement).checked ? 1 : 0)"
                />
                Show "By submitting this form ..." above the Submit button
            </label>
            <FormControl
                v-if="form.show_consent_notice"
                type="textarea"
                variant="subtle"
                size="sm"
                label="Text (optional)"
                placeholder="By submitting this form you accept our {terms} and our {privacy}."
                description="Empty uses the default from Forms Pro Settings. {terms} and {privacy} become links to the URLs set there."
                v-model="consentNotice"
                @blur="save('consent_notice', consentNotice)"
            />
        </div>
    </section>

    <section class="bg-surface-base rounded-6 border border-outline-gray-1 p-5" data-testid="settings-languages">
        <div class="flex items-center gap-2 mb-5">
            <lucide-languages class="w-4 h-4 text-ink-gray-6" aria-hidden="true" />
            <h3 class="text-base-semibold text-ink-gray-8">Languages</h3>
        </div>
        <div class="space-y-4">
            <FormControl
                type="select"
                size="sm"
                label="Language the form is written in"
                :options="[{ label: '(not set)', value: '' }, ...SUPPORTED_LANGUAGES.map((c) => ({ label: LANGUAGE_NAMES[c], value: c }))]"
                :model-value="defaultLanguage"
                @update:model-value="setDefaultLanguage"
            />
            <div v-if="defaultLanguage" class="flex flex-wrap gap-3">
                <span class="text-sm text-ink-gray-6 w-full">Also offer</span>
                <label
                    v-for="code in SUPPORTED_LANGUAGES.filter((c) => c !== defaultLanguage)"
                    :key="code"
                    class="flex items-center gap-1 text-sm"
                >
                    <input
                        type="checkbox"
                        :checked="offered.includes(code)"
                        @change="toggleLanguage(code, ($event.target as HTMLInputElement).checked)"
                    />
                    {{ LANGUAGE_NAMES[code] }}
                </label>
            </div>
            <p class="text-xs text-ink-gray-5">
                Visitors get the language from <code>?lang=</code>, the website's language (embed) or their browser.
                The language is saved on the submission, the Lead and the Contact. Translate field labels, help
                texts and options by choosing the language in the editor header and selecting a field.
            </p>
            <div
                v-for="code in translatedLanguages"
                :key="code"
                class="rounded-lg border border-outline-gray-2 p-3 space-y-2"
            >
                <div class="text-sm font-semibold text-ink-gray-8">{{ LANGUAGE_NAMES[code] }}</div>
                <FormControl
                    v-for="text in FORM_TEXTS"
                    :key="text.key"
                    :type="text.type"
                    size="sm"
                    :label="text.label"
                    :placeholder="String(form[text.key] || '').replace(/<[^>]+>/g, ' ').trim()"
                    :model-value="translations[code]?.[text.key] ?? ''"
                    @blur="setText(code, text.key, ($event.target as HTMLInputElement).value)"
                />
                <FormControl
                    v-for="pb in pageBreaks"
                    :key="pb.fieldname"
                    type="text"
                    size="sm"
                    :label="`Step: ${pb.label || pb.fieldname}`"
                    :model-value="translations[code]?.steps?.[pb.fieldname] ?? ''"
                    @blur="setStep(code, pb.fieldname, ($event.target as HTMLInputElement).value)"
                />
            </div>
        </div>
    </section>
</template>
