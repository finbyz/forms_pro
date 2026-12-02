<script setup lang="ts">
/**
 * "Subscriptions (opt-in)": one checkbox per mailing type (FB-28). The options
 * are Subscription Topic names; ticked ones are stored in the Compliance
 * Center on submit, with a double opt-in e-mail where the type requires it.
 */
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

const model = defineModel<string[] | string>();

const selected = computed<string[]>(() => {
    const value = model.value;
    if (Array.isArray(value)) return value;
    if (typeof value === "string" && value.startsWith("[")) {
        try {
            return JSON.parse(value);
        } catch {
            return [];
        }
    }
    return [];
});

const choices = computed(() =>
    (props.options ?? [])
        .map((o) => (typeof o === "string" ? o : String(o.value)))
        .filter((o) => o !== "")
);

function toggle(option: string, checked: boolean) {
    const next = selected.value.filter((v) => v !== option);
    if (checked) next.push(option);
    model.value = next;
}
</script>

<template>
    <div class="flex flex-col gap-1">
        <label
            v-for="option in choices"
            :key="option"
            class="flex items-center gap-2 min-h-[32px] rounded px-1 cursor-pointer hover:bg-surface-gray-2"
            :class="{ 'opacity-50 cursor-not-allowed': disabled, 'pointer-events-none': inEditMode }"
        >
            <input
                type="checkbox"
                class="h-4 w-4"
                :checked="selected.includes(option)"
                :disabled="disabled || inEditMode"
                @change="toggle(option, ($event.target as HTMLInputElement).checked)"
            />
            <span class="text-base text-ink-gray-8">{{ optionLabel(field, option) }}</span>
        </label>
        <span v-if="!choices.length" class="text-sm text-ink-gray-5">
            Add one mailing type per line in the field options.
        </span>
    </div>
</template>
