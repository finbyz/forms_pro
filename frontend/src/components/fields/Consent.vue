<script setup lang="ts">
/**
 * A consent checkbox whose label can carry a link (FB-18), e.g.
 * "I accept the {link}" with link text "privacy policy". Without "{link}" in
 * the label, the link is added after it.
 */
import { computed } from "vue";
import { parseFieldSettings } from "@/utils/fieldSettings";

const props = defineProps<{
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    field: Record<string, any>;
    disabled?: boolean;
    inEditMode?: boolean;
}>();

const model = defineModel<boolean>();

const consent = computed(() => parseFieldSettings(props.field?.field_settings).consent ?? {});
const linkText = computed(() => props.field?._consent_link_text || consent.value.link_text || "");
const linkUrl = computed(() => {
    const url = String(consent.value.link_url || "").trim();
    return /^https?:\/\//i.test(url) ? url : "";
});

/** The label split around "{link}", so the link sits where the author put it. */
const parts = computed(() => {
    const label = String(props.field?.label ?? "");
    const at = label.indexOf("{link}");
    if (at === -1) return { before: label, after: "", inline: false };
    return { before: label.slice(0, at), after: label.slice(at + 6), inline: true };
});
</script>

<template>
    <label class="flex items-start gap-2 cursor-pointer" :class="{ 'pointer-events-none': inEditMode }">
        <input
            type="checkbox"
            class="fp-consent mt-1 h-4 w-4 shrink-0"
            :checked="!!model"
            :disabled="disabled || inEditMode"
            @change="model = ($event.target as HTMLInputElement).checked"
        />
        <span class="text-base text-ink-gray-8">
            {{ parts.before
            }}<template v-if="linkText"
                ><template v-if="!parts.inline">&nbsp;</template
                ><a
                    v-if="linkUrl"
                    :href="linkUrl"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="underline"
                    @click.stop
                    >{{ linkText }}</a
                ><span v-else>{{ linkText }}</span></template
            >{{ parts.after }}
            <span v-if="field.reqd" class="text-red-500" aria-hidden="true">*</span>
        </span>
    </label>
</template>
