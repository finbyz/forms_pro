<script setup lang="ts">
import { computed } from "vue";
import { useEditForm } from "@/stores/editForm";
import ShareEmbedSection from "@/components/form/manage/ShareEmbedSection.vue";

const editFormStore = useEditForm();

const formRoute = computed(
    () => editFormStore.formData?.route ?? editFormStore.originalFormData?.route ?? ""
);
const isPublished = computed(() => Boolean(editFormStore.isPublished));
</script>

<template>
    <div class="flex flex-col h-full bg-surface-base">
        <div class="flex items-center justify-between px-5 py-4 border-b border-outline-gray-1 bg-surface-base">
            <div>
                <h2 class="text-lg-semibold text-ink-gray-9">Share & Embed</h2>
                <p class="text-sm text-ink-gray-5 mt-0.5">
                    Share the public form link or embed it on an allowed website
                </p>
            </div>
        </div>

        <div class="flex-1 overflow-y-auto">
            <div class="mx-auto max-w-3xl pb-10 px-5 py-5">
                <ShareEmbedSection :form-route="formRoute" :published="isPublished" />
            </div>
        </div>
    </div>
</template>
