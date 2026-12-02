<script setup lang="ts">
import { DotLottieVue } from "@lottiefiles/dotlottie-vue";
import { useSubmissionForm } from "@/stores/submissionForm";
import { computed } from "vue";
import { TextEditor } from "frappe-ui";
import { t } from "@/utils/formI18n";
import { escapeHtml } from "@/utils/escapeHtml";

const submissionFormStore = useSubmissionForm();

const isEmptyHtml = (html: string | null | undefined): boolean => {
    if (!html) return true;
    const textContent = html
        .replace(/<[^>]*>/g, "") // Remove all HTML tags
        .replace(/&nbsp;/g, " ") // Replace &nbsp; with space
        .replace(/\s+/g, " ") // Normalize whitespace
        .trim();

    return textContent.length === 0;
};

const successTitle = computed(() => {
    const title = submissionFormStore.formResource.data?.success_title;
    return title;
});

const successDescription = computed(() => {
    const description = submissionFormStore.formResource.data?.success_description;
    if (!description || isEmptyHtml(description)) {
        // FB-22 / FB-31: the default thank-you text follows the visitor's language.
        return `<p style='text-align: center;'>${escapeHtml(t(submissionFormStore.language, "thank_you"))}</p>`;
    }
    return description;
});
</script>
<template>
    <div class="flex flex-col gap-4 items-center anim-success">
        <DotLottieVue
            src="https://lottie.host/b9ba5ce8-d753-497a-946c-76e0da2ec22d/QcoLWNS7AP.lottie"
            autoplay
            :loop="false"
            :height="150"
            class="h-[150px]"
        />
        <h2 class="text-3xl font-bold text-center">{{ successTitle }}</h2>
        <TextEditor
            :content="successDescription"
            editor-class="h-fit !w-full prose prose-sm prose-gray max-w-none p-5 !px-0 max-w-full max-h-full"
            :editable="false"
        />
    </div>
</template>

<style scoped>
@keyframes fadeUp {
    from {
        opacity: 0;
        transform: translateY(18px);
    }
    to {
        opacity: 1;
        transform: translateY(0);
    }
}

.anim-success {
    animation: fadeUp 0.32s cubic-bezier(0.22, 1, 0.36, 1) forwards;
}
</style>
