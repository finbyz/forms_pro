<script setup lang="ts">
import { useRoute } from "vue-router";
import { useSubmissionForm } from "@/stores/submissionForm";
import FormHeader from "@/components/submission/FormHeader.vue";
import FormRenderer from "@/components/submission/FormRenderer.vue";
import FormNotFoundState from "@/components/submission/FormNotFoundState.vue";
import StepIndicator from "@/components/submission/StepIndicator.vue";
import { LoadingIndicator } from "frappe-ui";
import PageHeader from "@/components/submission/PageHeader.vue";
import SuccessSection from "@/components/submission/SuccessSection.vue";
import BuiltByBadge from "@/components/submission/BuiltByBadge.vue";
import { applyTheme } from "@/utils/formTheme";
import { loadFormStylesheet } from "@/utils/formStylesheet";
import { loadAnalytics, pushDataLayer } from "@/utils/analytics";
import { formLanguages, LANGUAGE_NAMES, type Lang } from "@/utils/formI18n";

const route = useRoute();
const submissionFormStore = useSubmissionForm();
submissionFormStore.initialize(route.params.route as string);

import { computed, onMounted, onUnmounted, ref, watch } from "vue";

const watermark = computed(() => submissionFormStore.formResource?.data?.watermark);
const stylesheetFailed = ref(false);
watch(
    () => submissionFormStore.formResource?.data?.stylesheet_url,
    (url, _previous, onCleanup) => {
        stylesheetFailed.value = false;
        onCleanup(loadFormStylesheet(url, () => { stylesheetFailed.value = true; }));
    },
    { immediate: true }
);

// The published theme, applied only when the form actually carries one.
const themeRoot = ref<HTMLElement | null>(null);
watch(
    () => [themeRoot.value, submissionFormStore.formResource?.data?.theme_overrides_json] as const,
    ([el, raw]) => applyTheme(el as HTMLElement | null, raw),
    { immediate: true }
);


/**
 * Messages to the embedding page.
 *
 * The host loader only acts on messages carrying `source: "forms-pro"` and
 * reads the name off `event`. This page was sending neither -- no `source` at
 * all, and `type` instead of `event` -- so every message was ignored: the
 * iframe never auto-resized and the `formspro_form_submit` dataLayer event was
 * never pushed, which is why it could not be found in GTM.
 */
function postToHost(event: string, data: Record<string, unknown> = {}) {
    if (window === window.parent) return;
    window.parent.postMessage({ source: "forms-pro", event, ...data }, "*");
}

/**
 * Inside an iframe the page must be exactly as tall as its content.
 *
 * `min-h-svh` makes the page at least as tall as the viewport, and inside an
 * iframe the viewport *is* the frame. So once the host sized the frame to the
 * form, the page could never report anything smaller: the frame only ever grew,
 * and a short step after a long one sat above a band of empty space.
 */
const isEmbedded = window !== window.parent;

// Embed integration: Resize observer
let resizeObserver: ResizeObserver | null = null;
onMounted(() => {
    if (isEmbedded) {
        // Measure the page itself, not the body: the body stretches to the frame.
        resizeObserver = new ResizeObserver(() => {
            const height = themeRoot.value?.scrollHeight ?? document.body.scrollHeight;
            postToHost("formspro:resize", { height });
        });
        resizeObserver.observe(themeRoot.value ?? document.body);
    }
});

onUnmounted(() => {
    if (resizeObserver) {
        resizeObserver.disconnect();
    }
});

// FB-32: on the standalone page (not in a frame) the form loads the site's
// GTM container or GA tag itself and pushes the same events the embed does.
// Inside an embed the host page owns analytics and gets the events by message.
const formTitle = () => submissionFormStore.formResource?.data?.title ?? route.params.route;
watch(
    () => submissionFormStore.formResource?.data?.name,
    (name) => {
        if (!name) return;
        const data = submissionFormStore.formResource.data;
        if (isEmbedded) {
            postToHost("formspro:view", { form: formTitle(), route: route.params.route });
            return;
        }
        loadAnalytics({ gtm: data.gtm_container_id, ga: data.ga_measurement_id });
        pushDataLayer({ event: "formspro_form_view", form_name: formTitle(), form_route: route.params.route });
    },
    { immediate: true }
);

// Embed integration: Submission success event
watch(() => submissionFormStore.inSuccessState, (isSuccess) => {
    if (!isSuccess) return;
    const detail = {
        // Field names the host loader reads when pushing to the dataLayer.
        form: formTitle(),
        submission_id: submissionFormStore.lastSubmissionId,
        route: route.params.route,
    };
    postToHost("formspro:submitted", detail);
    if (!isEmbedded) {
        pushDataLayer({
            event: "formspro_form_submit",
            form_name: detail.form,
            form_route: detail.route,
            submission_id: detail.submission_id,
        });
    }
});

// FB-22: offer the form's languages when it has more than one.
const languages = computed<Lang[]>(() => formLanguages(submissionFormStore.formResource?.data ?? null));

</script>
<template>
    <div
        ref="themeRoot"
        class="fp-public-form p-4 sm:p-8 bg-surface-gray-1 space-y-8 sm:space-y-16"
        :class="{ 'min-h-svh': !isEmbedded }"
    >
        <PageHeader />
        <p v-if="stylesheetFailed" role="status" class="form-container-simple text-sm text-ink-gray-5">
            Some form styling could not be loaded. You can still submit your response.
        </p>

        <!-- No such form: checked first, or a failed lookup reads as "still loading" -->
        <FormNotFoundState
            v-if="submissionFormStore.loadFailed"
            class="form-container-simple py-24"
            :archived="submissionFormStore.isArchived"
            :lang="submissionFormStore.language"
        />

        <!-- Loading State: shown while form metadata is being retrieved -->
        <div
            v-else-if="submissionFormStore.isLoading || submissionFormStore.formIsPublished === null"
            class="form-container-simple flex items-center justify-center py-24 min-h-[300px]"
        >
            <LoadingIndicator class="w-8 h-8 text-ink-gray-4" />
        </div>

        <!-- Unpublished State: strictly shown only when confirmed unpublished -->
        <FormUnpublishedState
            v-else-if="submissionFormStore.formIsPublished === false"
            class="form-container-simple"
        />
        <div v-else>
            <div class="px-4 sm:px-8 my-6">
                <StepIndicator
                    v-if="
                        submissionFormStore.isMultiStep && submissionFormStore.inFormFillingState
                    "
                    :steps="submissionFormStore.steps"
                    :currentIndex="submissionFormStore.currentStepIndex"
                    :values="submissionFormStore.fields"
                    :allFields="submissionFormStore.allFormFields"
                    class="mb-4"
                    @go-to="submissionFormStore.goToStep"
                />
            </div>
            <div class="form-container-simple overflow-hidden mb-6">
                <div class="space-y-4" v-if="submissionFormStore.inFormFillingState">
                    <div
                        v-if="languages.length > 1"
                        class="flex flex-row flex-wrap justify-end gap-1"
                        role="group"
                        aria-label="Language"
                    >
                        <button
                            v-for="code in languages"
                            :key="code"
                            type="button"
                            class="px-2 py-1 text-sm rounded"
                            :class="code === submissionFormStore.language ? 'font-semibold text-ink-gray-9 underline' : 'text-ink-gray-6'"
                            :aria-pressed="code === submissionFormStore.language"
                            :title="LANGUAGE_NAMES[code]"
                            @click="submissionFormStore.setLanguage(code)"
                        >
                            {{ code.toUpperCase() }}
                        </button>
                    </div>
                    <FormHeader />
                    <FormRenderer :disabled="false" />
                </div>
                <SuccessSection v-if="submissionFormStore.inSuccessState" />
            </div>
        </div>

        <BuiltByBadge v-if="watermark?.enabled" :label="watermark.label" :href="watermark.url" />
    </div>
</template>
