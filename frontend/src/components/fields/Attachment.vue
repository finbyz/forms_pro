<script setup lang="ts">
/**
 * File upload field (FB-17, FB-30).
 *
 * - Allowed file types, size per file and number of files come from the
 *   field's settings (default: PDF, JPG, PNG, HEIC, DWG, DXF, ZIP; 50 MB; 10).
 * - The browser checks type and size first; the server checks them again,
 *   refuses executables (also inside ZIP files) and damaged PDFs, and stores
 *   the file private. The visitor sees the file name, not a download link.
 * - One file keeps the old answer shape (a URL); several are a JSON list.
 *
 * Whether a file is attached is read from the model, never from local state:
 * moving between steps unmounts this component.
 */
import { ErrorMessage, FileUploader } from "frappe-ui";
import { computed, ref } from "vue";
import { attachEndpointFor } from "@/utils/uploadClaim";
import { acceptAttribute, fileUrls, uploadRules } from "@/utils/fieldSettings";
import { t } from "@/utils/formI18n";
import { useSubmissionForm } from "@/stores/submissionForm";

const props = defineProps({
    field: {
        type: Object,
        required: true,
    },
    disabled: {
        type: Boolean,
        default: false,
    },
    inEditMode: {
        type: Boolean,
        default: false,
    },
});

const value = defineModel<string>();
const store = useSubmissionForm();
const lang = computed(() => store.language);

const rules = computed(() => uploadRules(props.field));
const files = computed(() => fileUrls(value.value));
const canAddMore = computed(() => files.value.length < rules.value.maxFiles);
const accept = computed(() => acceptAttribute(rules.value.types));
const hint = computed(() =>
    t(
        lang.value,
        "upload_hint",
        rules.value.types.map((x) => x.toUpperCase()).join(", "),
        rules.value.maxSizeMb,
        rules.value.maxFiles
    )
);

/** Sizes of files uploaded in this visit, keyed by URL (not recoverable after a reload). */
const sizes = ref<Record<string, number>>({});

function store_(urls: string[]) {
    value.value = urls.length === 0 ? "" : rules.value.maxFiles === 1 ? urls[0] : JSON.stringify(urls);
}

function validateFile(file: File): string | null {
    const ext = (file.name.split(".").pop() || "").toLowerCase();
    if (!file.name.includes(".") || !rules.value.types.includes(ext)) {
        return t(lang.value, "file_type", file.name, rules.value.types.map((x) => x.toUpperCase()).join(", "));
    }
    if (file.size > rules.value.maxSize) {
        return t(lang.value, "file_size", file.name, rules.value.maxSizeMb);
    }
    if (!canAddMore.value) {
        return t(lang.value, "file_count", rules.value.maxFiles);
    }
    return null;
}

function handleSuccess(file: { file_url?: string; file_size?: number }) {
    if (!file?.file_url) return;
    sizes.value[file.file_url] = file.file_size ?? 0;
    store_([...files.value.filter((u) => u !== file.file_url), file.file_url]);
}

function remove(url: string) {
    store_(files.value.filter((u) => u !== url));
}

/** The name the visitor chose: the random prefix the server adds is dropped. */
function displayName(url: string) {
    let name = url.split("/").pop() || url;
    try {
        name = decodeURIComponent(name);
    } catch {
        /* keep as is */
    }
    return name.replace(/^[A-Za-z0-9]{10}-/, "");
}

function formatFileSize(size: number) {
    if (size < 1024) return `${size} B`;
    if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
    return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

const uploadArgs = computed(() => ({
    upload_endpoint: attachEndpointFor(props.field?.fieldname),
    private: true,
}));
</script>
<template>
    <div class="flex gap-2 flex-col mt-2">
        <div
            v-for="url in files"
            :key="url"
            class="px-3 py-2 bg-white border rounded-md flex items-center justify-between gap-2"
        >
            <div class="flex flex-col min-w-0">
                <span class="text-sm font-medium truncate">{{ displayName(url) }}</span>
                <span v-if="sizes[url]" class="text-xs text-gray-500">{{ formatFileSize(sizes[url]) }}</span>
            </div>
            <Button
                v-if="!disabled"
                theme="red"
                variant="ghost"
                icon="trash"
                :tooltip="t(lang, 'remove')"
                :aria-label="t(lang, 'remove')"
                @click="remove(url)"
            />
        </div>
        <FileUploader
            v-if="canAddMore && !disabled"
            :upload-args="uploadArgs"
            :file-types="accept"
            :validate-file="validateFile"
            @success="handleSuccess"
        >
            <!-- @vue-ignore -->
            <template #default="{ uploading, progress, error, openFileSelector }">
                <div class="flex flex-col gap-1 items-start">
                    <Button
                        @click="openFileSelector()"
                        :loading="uploading"
                        :disabled="inEditMode || !uploadArgs.upload_endpoint"
                    >
                        {{
                            uploading
                                ? t(lang, "uploading", progress)
                                : files.length
                                  ? t(lang, "upload_more")
                                  : t(lang, "upload")
                        }}
                    </Button>
                    <small class="text-gray-500">{{ hint }}</small>
                    <ErrorMessage :message="error" />
                </div>
            </template>
        </FileUploader>
    </div>
</template>
