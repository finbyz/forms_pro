<script setup lang="ts">
/** Single choice shown as radio buttons (FB-18). Stored like a Select answer. */
import { computed } from "vue";
import { optionLabel } from "@/utils/formI18n";
import type { SelectOption } from "@/utils/selectOptions";

const props = defineProps<{
    options?: (string | SelectOption)[] | null;
    disabled?: boolean;
    inEditMode?: boolean;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    field?: Record<string, any>;
}>();

const model = defineModel<string | null>();

const choices = computed(() =>
    (props.options ?? [])
        .map((o) => (typeof o === "string" ? o : String(o.value)))
        .filter((o) => o !== "")
);
const groupName = computed(() => `fp-radio-${props.field?.fieldname ?? "field"}`);
</script>

<template>
    <div class="flex flex-col gap-1" role="radiogroup" :aria-label="field?.label">
        <label
            v-for="option in choices"
            :key="option"
            class="flex items-center gap-2 min-h-[32px] rounded px-1 cursor-pointer hover:bg-surface-gray-2"
            :class="{ 'opacity-50 cursor-not-allowed': disabled, 'pointer-events-none': inEditMode }"
        >
            <input
                type="radio"
                class="fp-radio h-4 w-4 accent-current"
                :name="groupName"
                :value="option"
                :checked="model === option"
                :disabled="disabled || inEditMode"
                @change="model = option"
            />
            <span class="text-base text-ink-gray-8">{{ optionLabel(field, option) }}</span>
        </label>
        <span v-if="!choices.length" class="text-sm text-ink-gray-5">Add options in the field settings.</span>
    </div>
</template>
