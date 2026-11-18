<script setup lang="ts">
import { computed } from "vue";
import { parseMappingWarnings } from "@/utils/mappingWarnings";

const props = defineProps<{ warnings?: unknown }>();
const entries = computed(() => parseMappingWarnings(props.warnings));
</script>

<template>
  <div v-if="entries.length" role="status" class="rounded-6 border border-outline-gray-2 bg-surface-gray-1 p-3 space-y-2">
    <p class="text-sm font-medium text-ink-gray-8">Mapping warnings</p>
    <ul class="list-disc pl-4 space-y-1 text-xs text-ink-gray-6">
      <li v-for="entry in entries" :key="entry.fieldname">{{ entry.message }}</li>
    </ul>
  </div>
</template>
