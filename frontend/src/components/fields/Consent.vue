<script setup lang="ts">
/**
 * A consent checkbox whose label can carry a link (FB-18), e.g.
 * "I accept the {link}" with link text "privacy policy". Without "{link}" in
 * the label, the link is added after it.
 */
import { computed, useId } from "vue";
import { ExternalLink } from "@lucide/vue";
import { buildConsentSegments } from "@/utils/fieldSettings";

const props = defineProps<{
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    field: Record<string, any>;
    disabled?: boolean;
    inEditMode?: boolean;
    hasError?: boolean;
}>();

const model = defineModel<boolean>();
const inputId = useId();
const segments = computed(() => buildConsentSegments(props.field));
</script>

<template>
    <div
        class="fp-consent-card rounded-lg border px-3.5 py-3 transition-colors duration-150"
        :class="[
            hasError
                ? 'border-red-400 bg-red-50/40'
                : model
                  ? 'border-outline-gray-4 bg-surface-white shadow-2xs'
                  : 'border-outline-gray-2 bg-surface-gray-1/60 hover:border-outline-gray-3 hover:bg-surface-gray-1',
            { 'opacity-60': disabled && !inEditMode, 'pointer-events-none': inEditMode },
        ]"
    >
        <div class="flex items-start gap-3">
            <div class="relative flex items-center justify-center mt-0.5 shrink-0">
                <input
                    :id="inputId"
                    type="checkbox"
                    class="fp-consent appearance-none h-[18px] w-[18px] rounded-[5px] border border-outline-gray-4 bg-surface-white transition-colors duration-150 cursor-pointer checked:border-ink-gray-9 checked:bg-ink-gray-9 hover:border-outline-gray-5 focus:outline-none focus-visible:ring-2 focus-visible:ring-ink-gray-9/25 focus-visible:ring-offset-1 disabled:cursor-not-allowed disabled:bg-surface-gray-2"
                    :checked="!!model"
                    :disabled="disabled || inEditMode"
                    :aria-label="field?.label || 'Consent'"
                    :aria-invalid="hasError || undefined"
                    @change="model = ($event.target as HTMLInputElement).checked"
                />
                <svg
                    v-if="model"
                    class="fp-consent-check pointer-events-none absolute w-3 h-3 text-white"
                    viewBox="0 0 12 10"
                    fill="none"
                    aria-hidden="true"
                >
                    <path
                        d="M1 5.2L4.2 8.4L11 1.5"
                        stroke="currentColor"
                        stroke-width="2"
                        stroke-linecap="round"
                        stroke-linejoin="round"
                    />
                </svg>
            </div>
            <div class="text-sm sm:text-[15px] leading-relaxed text-ink-gray-8 min-w-0">
                <template v-for="(seg, idx) in segments" :key="idx"
                    ><a
                        v-if="seg.type === 'link'"
                        :href="seg.url"
                        target="_blank"
                        rel="noopener noreferrer"
                        class="fp-consent-link font-medium text-blue-600 hover:text-blue-700 underline underline-offset-2 decoration-blue-600/50 hover:decoration-blue-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/30 rounded-xs transition-colors"
                        >{{ seg.text }}<ExternalLink
                            class="inline-block w-3.5 h-3.5 ml-0.5 -mt-0.5 align-middle opacity-80"
                            aria-hidden="true" /></a
                    ><label
                        v-else
                        :for="inputId"
                        class="select-none"
                        :class="disabled || inEditMode ? 'cursor-default' : 'cursor-pointer'"
                        >{{ seg.text }}</label
                    ></template
                ><span v-if="field?.reqd" class="text-red-500 font-medium ml-0.5" aria-hidden="true">*</span>
            </div>
        </div>
    </div>
</template>
