<script setup lang="ts">
/**
 * A field's help text, in the colour, size and font set for that field (FB-16).
 * Empty help text renders nothing, so it leaves no gap under the input.
 */
import { computed } from "vue";
import { helpTextStyle } from "@/utils/fieldSettings";

const props = defineProps<{
    field: { description?: string; field_settings?: unknown };
}>();

const style = computed(() => helpTextStyle(props.field));
</script>

<template>
    <small v-if="field.description" class="fp-help-text text-gray-500 whitespace-pre-line" :style="style">{{
        field.description
    }}</small>
</template>
