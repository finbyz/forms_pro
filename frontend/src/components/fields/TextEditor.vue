<script setup lang="ts">
import { computed, ref } from "vue";
import { sameHtml } from "@/utils/html_equivalence";
import { attachEndpointFor } from "@/utils/uploadClaim";
import { TextEditor as FrappeTextEditor } from "frappe-ui";

const props = withDefaults(
    defineProps<{
        modelValue?: string | null;
        content?: string | null;
        disabled?: boolean;
        editable?: boolean;
        inEditMode?: boolean;
        placeholder?: string;
        editorClass?: string | string[] | object;
        fixedMenu?: boolean | any[];
        bubbleMenu?: boolean | any[];
        floatingMenu?: boolean | any[];
        starterkitOptions?: any;
        uploadArgs?: Record<string, any>;
        field?: any;
    }>(),
    {
        modelValue: undefined,
        content: null,
        disabled: false,
        editable: undefined,
        inEditMode: false,
        placeholder: "",
        editorClass: undefined,
        // frappe-ui's own default. Defaulting this to `true` put a permanent
        // formatting toolbar on every caller that does not pass the prop --
        // including the form description and the success message, which are
        // rendered to visitors and are not editable at all.
        fixedMenu: false,
        bubbleMenu: false,
        floatingMenu: false,
        starterkitOptions: () => ({}),
        // An image or video added to a rich-text answer is uploaded like any
        // other file, and Frappe's guest allowlist is keyed on the doctype the
        // file is filed under. Without this the upload arrived carrying no
        // doctype at all and was refused -- "Guests are not allowed to upload
        // files for None Doctype" -- so no visitor could add one.
        //
        // On a public form this is overridden below: the upload goes through
        // Forms Pro's own endpoint instead, which stores the file private and
        // hands back a URL that still resolves for the visitor (FB-30).
        uploadArgs: () => ({
            doctype: "FP Form Submission",
            private: false,
            folder: "Home/Attachments",
        }),
        field: undefined,
    }
);

const emit = defineEmits<{
    (e: "update:modelValue", val: string): void;
    (e: "change", val: string): void;
}>();

/**
 * What the editor last produced itself.
 *
 * When a value comes back from the server it is the same content, but with
 * inline styles rewritten. Handing that to the editor makes it replace its
 * document -- the cursor jumps while you are typing -- and then emit its own
 * spelling again, which is saved and rewritten again. If the incoming value is
 * the same content as what the editor already holds, the editor keeps its own.
 */
const lastEmitted = ref<string | null>(null);

const editorContent = computed(() => {
    const incoming =
        props.modelValue !== undefined && props.modelValue !== null
            ? props.modelValue
            : props.content || "";
    if (lastEmitted.value !== null && sameHtml(incoming, lastEmitted.value)) {
        return lastEmitted.value;
    }
    return incoming;
});

const isEditable = computed(() => {
    if (props.disabled) return false;
    if (props.editable !== undefined) return props.editable;
    return true;
});

// Nothing to format in text that cannot be edited: a read-only rendering shows
// the content alone, never a toolbar.
const resolvedFixedMenu = computed(() => (isEditable.value ? props.fixedMenu : false));

const resolvedBubbleMenu = computed(() => {
    if (!isEditable.value) return false;
    // When a fixed top toolbar is enabled, do not show floating bubble menu on text selection
    if (props.fixedMenu) {
        return false;
    }
    return props.bubbleMenu;
});

const resolvedFloatingMenu = computed(() => (isEditable.value ? props.floatingMenu : false));

const resolvedStarterKit = computed(() => {
    return {
        heading: {
            levels: [1, 2, 3, 4, 5, 6],
        },
        ...props.starterkitOptions,
    };
});

const resolvedPlaceholder = computed(() => {
    return props.placeholder || props.field?.placeholder || "Write text here...";
});

const resolvedEditorClass = computed(() => {
    if (props.editorClass) return props.editorClass;
    return "bg-surface-white w-full rounded-b form-description border border-outline-gray-modals min-h-[6rem] p-3 focus:outline-none";
});

// On the public form an image or video dropped into the answer carries the
// form's upload claim, which the server requires of an anonymous upload, and
// goes through Forms Pro's own endpoint: checked, stored private, and handed
// back a URL the visitor can still load (FB-30). Everywhere else -- the
// builder, the form description, the success message -- there is no claim to
// carry, and the upload is the author's own, so it falls back to Frappe's
// `upload_file` with the args above.
const resolvedUploadArgs = computed(() => {
    const endpoint = attachEndpointFor(props.field?.fieldname);
    return endpoint ? { ...props.uploadArgs, private: true, upload_endpoint: endpoint } : props.uploadArgs;
});

function onChange(val: string) {
    lastEmitted.value = val;
    // frappe-ui raises `change` and `update:modelValue` together for a single
    // edit, so only one of them is listened to; both are re-emitted here for
    // parents that bind either.
    emit("update:modelValue", val);
    emit("change", val);
}
</script>

<template>
    <div class="forms-pro-text-editor w-full">
        <!--
            frappe-ui's TextEditor reads its document from `content` only; it has
            no `modelValue` prop. Passing the value as `model-value` left every
            saved description, step description and success message blank.
        -->
        <FrappeTextEditor
            :content="editorContent"
            :editable="isEditable"
            :placeholder="resolvedPlaceholder"
            :editor-class="resolvedEditorClass"
            :fixed-menu="resolvedFixedMenu"
            :bubble-menu="resolvedBubbleMenu"
            :floating-menu="resolvedFloatingMenu"
            :starterkit-options="resolvedStarterKit"
            :upload-args="resolvedUploadArgs"
            @change="onChange"
        />
    </div>
</template>

<style scoped>
.forms-pro-text-editor :deep(.ProseMirror) {
    min-height: 5rem;
}
</style>
