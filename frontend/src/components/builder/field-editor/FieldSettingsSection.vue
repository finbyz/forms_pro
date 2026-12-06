<script setup lang="ts">
/**
 * Field options kept in `field_settings` (one JSON column):
 *  - General tab: help text style (FB-16), consent link (FB-18), upload rules
 *    (FB-17), translations for the language picked in the header (FB-22).
 *  - Logic tab: answer -> target value map (FB-12) and the update rule for
 *    existing records (FB-23).
 */
import { computed, ref, watch } from "vue";
import { FormControl, createResource } from "frappe-ui";
import { useEditForm } from "@/stores/editForm";
import {
    DEFAULT_MAX_FILES,
    DEFAULT_MAX_SIZE_MB,
    DEFAULT_UPLOAD_TYPES,
    UPLOAD_TYPE_CHOICES,
    isValidConsentUrlInput,
    normalizeConsentUrl,
    parseFieldSettings,
    serializeFieldSettings,
    type FieldSettings,
} from "@/utils/fieldSettings";
import { topicNames } from "@/utils/subscriptionTopics";
import { LANGUAGE_NAMES, normaliseLang } from "@/utils/formI18n";

const props = defineProps<{ tab: string }>();
const editFormStore = useEditForm();

const field = computed<any>(() => editFormStore.selectedField);
const fieldtype = computed(() => String(field.value?.fieldtype ?? ""));
const settings = computed<FieldSettings>(() => parseFieldSettings(field.value?.field_settings));

function update(mutator: (s: FieldSettings) => void) {
    if (!field.value) return;
    const next = JSON.parse(JSON.stringify(settings.value)) as FieldSettings;
    mutator(next);
    field.value.field_settings = serializeFieldSettings(next);
}

const DISPLAY_ONLY = new Set(["Heading 1", "Heading 2", "Heading 3", "Page Break"]);
const CHOICE_TYPES = new Set(["Select", "Radio", "Multiselect"]);
const showsHelp = computed(() => !DISPLAY_ONLY.has(fieldtype.value));
const options = computed(() =>
    String(field.value?.options ?? "")
        .split("\n")
        .map((o) => o.trim())
        .filter(Boolean)
);

/* FB-16 help text style */
const SIZE_CHOICES = [
    { label: "Default", value: "" },
    { label: "Small", value: "small" },
    { label: "Normal", value: "normal" },
    { label: "Large", value: "large" },
    { label: "Extra large", value: "xlarge" },
];
const FONT_CHOICES = [
    { label: "Form font", value: "" },
    { label: "Inter", value: "Inter" },
    { label: "Roboto", value: "Roboto" },
    { label: "Arial", value: "Arial, sans-serif" },
    { label: "Georgia", value: "Georgia, serif" },
    { label: "Monospace", value: "monospace" },
];
function setHelp(key: "color" | "size" | "font", value: string) {
    update((s) => {
        s.help_style = { ...(s.help_style || {}), [key]: value || undefined };
        if (!s.help_style[key]) delete s.help_style[key];
    });
}

/* FB-18 consent link */
function setConsent(key: "link_text" | "link_url", value: string) {
    update((s) => {
        s.consent = { ...(s.consent || {}), [key]: value };
    });
}
const consentLinkUrlRaw = computed(() => String(settings.value.consent?.link_url ?? ""));
const consentPreviewUrl = computed(() => normalizeConsentUrl(consentLinkUrlRaw.value));
const consentUrlInvalid = computed(
    () => Boolean(consentLinkUrlRaw.value.trim()) && !isValidConsentUrlInput(consentLinkUrlRaw.value)
);
function normalizeConsentUrlOnBlur() {
    const raw = consentLinkUrlRaw.value;
    const normalized = normalizeConsentUrl(raw);
    if (normalized && normalized !== raw) {
        setConsent("link_url", normalized);
    } else if (raw !== raw.trim()) {
        setConsent("link_url", raw.trim());
    }
}
function onConsentUrlPaste(event: ClipboardEvent) {
    const input = event.target as HTMLInputElement | null;
    const pasted = event.clipboardData?.getData("text");
    if (!input || !pasted) return;
    const replacesAll =
        (input.selectionStart ?? 0) === 0 && (input.selectionEnd ?? 0) === input.value.length;
    if (!replacesAll) return;
    const normalized = normalizeConsentUrl(pasted);
    if (normalized && normalized !== pasted) {
        event.preventDefault();
        setConsent("link_url", normalized);
    }
}

/* FB-17 upload rules */
const uploadTypes = computed(() => settings.value.upload?.file_types ?? DEFAULT_UPLOAD_TYPES);
function toggleType(type: string, on: boolean) {
    update((s) => {
        const current = new Set(s.upload?.file_types ?? DEFAULT_UPLOAD_TYPES);
        if (on) current.add(type);
        else current.delete(type);
        s.upload = { ...(s.upload || {}), file_types: [...current] };
    });
}
function setUpload(key: "max_size_mb" | "max_files", value: string) {
    update((s) => {
        const num = Number(value);
        s.upload = { ...(s.upload || {}), [key]: Number.isFinite(num) && num > 0 ? num : undefined };
    });
}

/* FB-12 answer -> target value map */
const targetChoices = computed<string[]>(() => {
    const target = field.value?.target_field;
    if (!target) return [];
    const df = (editFormStore.doctypeFields || []).find((f: any) => f.fieldname === target);
    const raw = df?.form_options ?? df?.options ?? "";
    return String(raw)
        .split("\n")
        .map((o: string) => o.trim())
        .filter(Boolean);
});
function setValueMap(option: string, value: string) {
    update((s) => {
        s.value_map = { ...(s.value_map || {}) };
        if (value) s.value_map[option] = value;
        else delete s.value_map[option];
    });
}

/* FB-23 update rule */
const UPDATE_RULES = [
    { label: "Default (multi-value: Add, single value: Fill only if empty)", value: "" },
    { label: "Add (multi-value fields)", value: "Add" },
    { label: "Fill only if empty", value: "Fill if empty" },
    { label: "Always overwrite", value: "Overwrite" },
];

/* FB-22 translations for the language picked in the editor header */
const editLanguage = computed(() => normaliseLang(editFormStore.editLanguage));
const isTranslating = computed(
    () =>
        !!editLanguage.value &&
        editLanguage.value !== normaliseLang(editFormStore.formData?.default_language)
);
const translation = computed(() => settings.value.translations?.[editLanguage.value!] ?? {});
function setTranslation(key: "label" | "description" | "placeholder" | "link_text", value: string) {
    update((s) => {
        const lang = editLanguage.value!;
        s.translations = { ...(s.translations || {}) };
        s.translations[lang] = { ...(s.translations[lang] || {}), [key]: value || undefined };
    });
}
function setOptionTranslation(option: string, value: string) {
    update((s) => {
        const lang = editLanguage.value!;
        s.translations = { ...(s.translations || {}) };
        const entry = { ...(s.translations[lang] || {}) };
        entry.options = { ...(entry.options || {}) };
        if (value) entry.options[option] = value;
        else delete entry.options[option];
        s.translations[lang] = entry;
    });
}

/* FB-28: offer the active mailing types for a Subscriptions field */
const topics = ref<string[]>([]);
watch(
    fieldtype,
    (type) => {
        if (type !== "Subscriptions" || topics.value.length) return;
        createResource({
            url: "frappe.client.get_list",
            params: {
                doctype: "Subscription Topic",
                filters: { disabled: 0, category: "Mailing Type" },
                pluck: "name",
                limit_page_length: 100,
            },
            auto: true,
            onSuccess: (data: unknown) => (topics.value = topicNames(data)),
            onError: () => (topics.value = []),
        });
    },
    { immediate: true }
);
function toggleTopic(topic: string, on: boolean) {
    if (!field.value) return;
    const current = options.value.filter((o) => o !== topic);
    if (on) current.push(topic);
    field.value.options = current.join("\n");
}
</script>

<template>
    <div v-if="field" class="flex flex-col gap-4">
        <template v-if="props.tab === 'General'">
            <!-- FB-22 translations -->
            <div
                v-if="isTranslating"
                class="flex flex-col gap-2 rounded-lg border border-outline-gray-2 p-3"
                data-testid="field-translation"
            >
                <div class="text-sm font-semibold text-ink-gray-8">
                    {{ LANGUAGE_NAMES[editLanguage!] || editLanguage }} translation
                </div>
                <FormControl
                    v-if="!['Paragraph', 'Page Break'].includes(fieldtype)"
                    type="text"
                    label="Label"
                    :placeholder="field.label"
                    :model-value="translation.label ?? ''"
                    @update:model-value="setTranslation('label', $event)"
                />
                <FormControl
                    type="textarea"
                    :label="fieldtype === 'Paragraph' ? 'Text' : 'Help text'"
                    :placeholder="field.description"
                    :model-value="translation.description ?? ''"
                    @update:model-value="setTranslation('description', $event)"
                />
                <FormControl
                    v-if="!DISPLAY_ONLY.has(fieldtype) && fieldtype !== 'Paragraph'"
                    type="text"
                    label="Placeholder"
                    :placeholder="field.placeholder"
                    :model-value="translation.placeholder ?? ''"
                    @update:model-value="setTranslation('placeholder', $event)"
                />
                <FormControl
                    v-if="fieldtype === 'Consent'"
                    type="text"
                    label="Link text"
                    :model-value="translation.link_text ?? ''"
                    @update:model-value="setTranslation('link_text', $event)"
                />
                <template v-if="CHOICE_TYPES.has(fieldtype) || fieldtype === 'Subscriptions'">
                    <div class="text-xs text-ink-gray-6">Options</div>
                    <FormControl
                        v-for="option in options"
                        :key="option"
                        type="text"
                        :label="option"
                        :model-value="translation.options?.[option] ?? ''"
                        @update:model-value="setOptionTranslation(option, $event)"
                    />
                </template>
            </div>

            <!-- FB-28 mailing types -->
            <div v-if="fieldtype === 'Subscriptions'" class="flex flex-col gap-1">
                <div class="text-sm font-medium text-ink-gray-8">Mailing types offered</div>
                <label v-for="topic in topics" :key="topic" class="flex items-center gap-2 text-sm">
                    <input
                        type="checkbox"
                        :checked="options.includes(topic)"
                        @change="toggleTopic(topic, ($event.target as HTMLInputElement).checked)"
                    />
                    {{ topic }}
                </label>
                <p class="text-xs text-ink-gray-5">
                    Ticked types are stored in the Compliance Center on submit. A double opt-in e-mail is
                    sent for types that require it (Subscription Topic "Double Opt-in").
                </p>
            </div>

            <!-- FB-18 consent link -->
            <div v-if="fieldtype === 'Consent'" class="flex flex-col gap-2.5" data-testid="consent-settings">
                <FormControl
                    type="text"
                    label="Link text"
                    placeholder="privacy policy"
                    description="Put {link} in the label where the link goes (or leave out {link} to add it at the end)."
                    :model-value="settings.consent?.link_text ?? ''"
                    @update:model-value="setConsent('link_text', $event)"
                />
                <div class="flex flex-col gap-1">
                    <div class="flex items-center justify-between gap-2">
                        <label class="text-xs font-medium text-ink-gray-6">Link URL</label>
                        <a
                            v-if="consentPreviewUrl"
                            :href="consentPreviewUrl"
                            target="_blank"
                            rel="noopener noreferrer"
                            class="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:text-blue-700 hover:underline"
                        >
                            Test link ↗
                        </a>
                    </div>
                    <FormControl
                        type="text"
                        placeholder="https://example.com/privacy"
                        :model-value="consentLinkUrlRaw"
                        @update:model-value="setConsent('link_url', $event)"
                        @paste="onConsentUrlPaste"
                        @blur="normalizeConsentUrlOnBlur"
                    />
                    <p v-if="consentUrlInvalid" class="text-xs text-red-600">
                        Enter a valid web address (e.g. https://example.com/privacy or /privacy).
                    </p>
                    <p v-else class="text-xs text-ink-gray-5">
                        Paste a full URL (https://...) or site path (/privacy).
                    </p>
                </div>
            </div>

            <!-- FB-17 upload rules -->
            <div v-if="fieldtype === 'Attach'" class="flex flex-col gap-2" data-testid="upload-settings">
                <div class="text-sm font-medium text-ink-gray-8">Allowed file types</div>
                <div class="grid grid-cols-3 gap-1">
                    <label v-for="type in UPLOAD_TYPE_CHOICES" :key="type" class="flex items-center gap-1 text-sm">
                        <input
                            type="checkbox"
                            :checked="uploadTypes.includes(type)"
                            @change="toggleType(type, ($event.target as HTMLInputElement).checked)"
                        />
                        {{ type.toUpperCase() }}
                    </label>
                </div>
                <FormControl
                    type="number"
                    label="Max size per file (MB)"
                    :placeholder="String(DEFAULT_MAX_SIZE_MB)"
                    :model-value="settings.upload?.max_size_mb ?? ''"
                    @update:model-value="setUpload('max_size_mb', $event)"
                />
                <FormControl
                    type="number"
                    label="Max number of files"
                    :placeholder="String(DEFAULT_MAX_FILES)"
                    :model-value="settings.upload?.max_files ?? ''"
                    @update:model-value="setUpload('max_files', $event)"
                />
                <p class="text-xs text-ink-gray-5">Limits: 100 MB per file and 20 files. The site's own maximum file size also applies.</p>
            </div>

            <!-- FB-16 help text style -->
            <div v-if="showsHelp" class="flex flex-col gap-2" data-testid="help-style">
                <div class="text-sm font-medium text-ink-gray-8">
                    {{ fieldtype === "Paragraph" ? "Text style" : "Help text style" }}
                </div>
                <div class="flex items-center gap-2">
                    <input
                        type="color"
                        class="h-8 w-10 rounded border border-outline-gray-2"
                        :value="settings.help_style?.color || '#6b7280'"
                        aria-label="Help text colour"
                        @input="setHelp('color', ($event.target as HTMLInputElement).value)"
                    />
                    <button
                        v-if="settings.help_style?.color"
                        type="button"
                        class="text-xs text-ink-gray-6 underline"
                        @click="setHelp('color', '')"
                    >
                        Reset colour
                    </button>
                </div>
                <FormControl
                    type="select"
                    label="Size"
                    :options="SIZE_CHOICES"
                    :model-value="settings.help_style?.size ?? ''"
                    @update:model-value="setHelp('size', $event)"
                />
                <FormControl
                    type="select"
                    label="Font"
                    :options="FONT_CHOICES"
                    :model-value="settings.help_style?.font ?? ''"
                    @update:model-value="setHelp('font', $event)"
                />
            </div>
        </template>

        <template v-if="props.tab === 'Logic' && field.target_field">
            <!-- FB-12 answer -> target value -->
            <div v-if="CHOICE_TYPES.has(fieldtype) && options.length" class="flex flex-col gap-2" data-testid="value-map">
                <div class="text-sm font-medium text-ink-gray-8">Map answers to target values</div>
                <p class="text-xs text-ink-gray-5">
                    Each answer is stored as the chosen value in {{ field.target_field }}. Leave empty to store
                    the answer as it is.
                </p>
                <FormControl
                    v-for="option in options"
                    :key="option"
                    :type="targetChoices.length ? 'select' : 'text'"
                    :label="option"
                    :options="targetChoices.length ? [{ label: '(as answered)', value: '' }, ...targetChoices.map((c) => ({ label: c, value: c }))] : undefined"
                    :model-value="settings.value_map?.[option] ?? ''"
                    @update:model-value="setValueMap(option, $event)"
                />
            </div>

            <!-- FB-23 update rule -->
            <FormControl
                type="select"
                label="When the record already exists"
                :options="UPDATE_RULES"
                :model-value="settings.update_rule ?? ''"
                @update:model-value="update((s) => (s.update_rule = $event || undefined))"
            />
        </template>
    </div>
</template>
