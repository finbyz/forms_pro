<script setup lang="ts">
/**
 * An explanation text block between fields (FB-15). The text is the field's
 * description; its colour, size and font follow the help text style (FB-16).
 */
import { computed } from "vue";
import { helpTextStyle } from "@/utils/fieldSettings";

const props = defineProps<{
    field: { description?: string; field_settings?: unknown };
    inEditMode: boolean;
}>();

const emit = defineEmits<{
    "update:description": [value: string];
}>();

const style = computed(() => helpTextStyle(props.field));
</script>

<template>
    <textarea
        v-if="inEditMode"
        :value="field.description"
        rows="3"
        class="fp-paragraph w-full bg-transparent border-none outline-none focus:ring-0 px-0 py-1 text-base text-ink-gray-7 resize-y"
        :style="style"
        placeholder="Paragraph text"
        aria-label="Paragraph text"
        @input="emit('update:description', ($event.target as HTMLTextAreaElement).value)"
    />
    <p v-else class="fp-paragraph text-base text-ink-gray-7 whitespace-pre-line" :style="style">
        {{ field.description }}
    </p>
</template>
