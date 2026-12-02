<script setup lang="ts">
/**
 * Shown when the route in the address bar matches no form, or the form was
 * archived (FB-08). An archived form gets one short line in the visitor's
 * language instead of "this link does not match any form".
 */
import { t } from "@/utils/formI18n";

withDefaults(defineProps<{ archived?: boolean; lang?: string }>(), { archived: false, lang: "en" });
</script>

<template>
    <div class="flex flex-col items-center justify-center gap-2 text-center text-ink-gray-8">
        <template v-if="archived">
            <lucide-archive class="w-10 h-10 text-ink-gray-5" aria-hidden="true" />
            <p class="max-w-md text-lg text-ink-gray-7" data-testid="form-archived">{{ t(lang, "archived") }}</p>
        </template>
        <template v-else>
            <lucide-file-question class="w-10 h-10 text-ink-gray-5" aria-hidden="true" />
            <h1 class="text-2xl font-bold">{{ t(lang, "not_found_title") }}</h1>
            <p class="max-w-md text-base text-ink-gray-6">
                This link does not match any form. It may have been removed, or the address
                may be mistyped - check the link and try again.
            </p>
        </template>
    </div>
</template>
