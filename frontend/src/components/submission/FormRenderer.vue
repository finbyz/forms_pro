<script setup lang="ts">
import { ErrorMessage, LoadingIndicator, Button } from "frappe-ui";
import { useSubmissionForm } from "@/stores/submissionForm";
import FieldRenderer from "@/components/builder/FieldRenderer.vue";
import { computed } from "vue";
import { shouldFieldBeVisible, shouldFieldBeRequired } from "@/utils/conditionals";
import { useGroupedRows } from "@/composables/useGroupedRows";
import type { FormField } from "@/types/formfield";
import { t } from "@/utils/formI18n";
import { escapeHtml } from "@/utils/escapeHtml";
import { normalizeConsentUrl } from "@/utils/fieldSettings";

const store = useSubmissionForm();

const props = withDefaults(
    defineProps<{
        disabled: boolean;
    }>(),
    {
        disabled: false,
    }
);

const allFields = computed<FormField[]>(() => store.formResource.data?.fields || []);

const stepFields = computed<FormField[]>(() => store.currentStepFields);
const groupedRows = useGroupedRows(stepFields);

const animClass = computed(() => {
    return store.stepDirection === "forward" ? "anim-forward" : "anim-back";
});

function isFieldVisible(field: FormField) {
    return shouldFieldBeVisible(field, store.fields, allFields.value);
}

function rowKey(row: FormField[][], rIdx: number) {
    return `r-${row[0]?.[0]?.row_index ?? rIdx}`;
}

function colKey(col: FormField[], cIdx: number) {
    return `c-${col[0]?.column_index ?? cIdx}`;
}

const lang = computed(() => store.language);

/**
 * FB-28: "By submitting this form you accept our terms and privacy policy",
 * above the Submit button, with links from Forms Pro Settings. The form's own
 * text wins; {terms} and {privacy} become the links.
 */
const consentNotice = computed(() => {
    const data = store.formResource?.data;
    if (!data?.show_consent_notice) return "";
    const text = String(data.consent_notice || data.default_consent_notice || t(lang.value, "consent_notice"));
    const link = (url: string, label: string) => {
        const safe = normalizeConsentUrl(url);
        return safe
            ? `<a href="${escapeHtml(safe)}" target="_blank" rel="noopener noreferrer" class="fp-consent-link font-medium text-blue-600 hover:text-blue-700 underline underline-offset-2">${escapeHtml(label)}</a>`
            : escapeHtml(label);
    };
    return escapeHtml(text)
        .replace("{terms}", link(String(data.terms_url || ""), t(lang.value, "terms")))
        .replace("{privacy}", link(String(data.privacy_url || ""), t(lang.value, "privacy")));
});
</script>
<template>
    <div v-if="store.isLoading">
        <LoadingIndicator class="mx-auto my-auto w-5 h-5" />
    </div>
    <div v-if="store.inFormFillingState" class="flex flex-col overflow-hidden">
        <!-- Fields (enter-only animation on step change) -->
        <div :key="store.currentStepIndex" :class="animClass" class="fp-field-stack flex flex-col gap-4">
            <template v-for="(row, rIdx) in groupedRows" :key="rowKey(row, rIdx)">
                <div
                    v-if="row.some((col) => col.some(isFieldVisible))"
                    class="flex flex-col md:flex-row gap-4"
                    data-form-renderer-component="form-row"
                >
                    <template v-for="(col, cIdx) in row" :key="colKey(col, cIdx)">
                        <div
                            v-if="col.some(isFieldVisible)"
                            class="flex flex-col gap-4 flex-1 min-w-0"
                            data-form-renderer-component="form-column"
                        >
                            <template v-for="field in col" :key="field.fieldname">
                                <div v-if="isFieldVisible(field)">
                                    <FieldRenderer
                                        :disabled="disabled"
                                        v-model="store.fields[field.fieldname]"
                                        :field="{
                                            ...field,
                                            reqd: shouldFieldBeRequired(
                                                field,
                                                store.fields,
                                                allFields
                                            ),
                                        }"
                                        :inEditMode="false"
                                        :error="store.fieldErrors[field.fieldname] || ''"
                                    />
                                </div>
                            </template>
                        </div>
                    </template>
                </div>
            </template>
        </div>

        <!-- Only messages that belong to no field; the rest sit at their field (FB-19). -->
        <div v-if="store.generalErrors.length > 0">
            <hr class="mt-4" />
            <ErrorMessage :message="store.generalErrors.join('\n')" class="mt-4" />
        </div>

        <p
            v-if="consentNotice && store.isLastStep"
            class="fp-consent-notice text-sm text-ink-gray-6 mt-4"
            v-html="consentNotice"
        />

        <!-- Footer: progress pills left, buttons right -->
        <div class="flex items-center justify-between mt-6 pt-4 border-t border-outline-gray-1">
            <!-- Progress pills -->
            <div v-if="store.isMultiStep" class="flex items-center gap-1.5">
                <div
                    v-for="idx in store.totalSteps"
                    :key="idx"
                    class="h-[5px] rounded-full transition-all duration-[280ms] ease-[cubic-bezier(0.4,0,0.2,1)]"
                    :class="{
                        'w-1.5 bg-gray-400': idx - 1 < store.currentStepIndex,
                        'w-5 bg-gray-800': idx - 1 === store.currentStepIndex,
                        'w-1.5 bg-gray-200': idx - 1 > store.currentStepIndex,
                    }"
                />
            </div>
            <div v-else />

            <slot name="actions">
                <div class="flex flex-wrap items-center justify-end gap-2">
                    <Button v-if="store.isMultiStep && !store.isFirstStep" @click="store.prevStep">
                        {{ t(lang, "back") }}
                    </Button>
                    <Button
                        v-if="store.allowIncompleteForms && store.isLastStep"
                        @click="store.saveAsDraft"
                        :loading="store.isLoading || store.isSubmitting"
                        :disabled="store.isSubmitting"
                    >
                        {{ t(lang, "save_draft") }}
                    </Button>
                    <Button
                        v-if="!store.isLastStep"
                        variant="solid"
                        class="fp-primary-action"
                        @click="store.handleNextStep"
                        :loading="store.isLoading || store.isSubmitting"
                        :disabled="store.isSubmitting"
                    >
                        <span class="flex items-center gap-1.5">
                            {{ t(lang, "next") }}
                            <lucide-arrow-right class="w-3 h-3" aria-hidden="true" />
                        </span>
                    </Button>
                    <Button
                        v-else
                        variant="solid"
                        class="fp-primary-action"
                        @click="store.submitForm()"
                        :loading="store.isLoading || store.isSubmitting"
                        :disabled="store.isSubmitting"
                    >
                        {{ t(lang, "submit") }}
                    </Button>
                </div>
            </slot>
        </div>
    </div>
</template>

<style scoped>
@keyframes slideInRight {
    from {
        opacity: 0;
        transform: translateX(22px);
    }
    to {
        opacity: 1;
        transform: translateX(0);
    }
}

@keyframes slideInLeft {
    from {
        opacity: 0;
        transform: translateX(-22px);
    }
    to {
        opacity: 1;
        transform: translateX(0);
    }
}

.anim-forward {
    animation: slideInRight 0.22s cubic-bezier(0.22, 1, 0.36, 1) forwards;
}

.anim-back {
    animation: slideInLeft 0.22s cubic-bezier(0.22, 1, 0.36, 1) forwards;
}
</style>
