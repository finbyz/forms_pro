<script setup lang="ts">
import { Button, Dropdown, Tooltip, createResource } from "frappe-ui";
import { useEditForm } from "@/stores/editForm";
import { useRouter } from "vue-router";
import { computed, ref, onMounted, onBeforeUnmount } from "vue";
import { toast } from "vue-sonner";
import Logo from "@/assets/Logo.vue";
import PreviewDialog from "@/components/builder/PreviewDialog.vue";
import { formLanguages, LANGUAGE_NAMES } from "@/utils/formI18n";

const router = useRouter();
const editFormStore = useEditForm();
const showPreview = ref(false);

const props = defineProps<{ activeTab: string }>();
const emit = defineEmits<{ (e: "update:activeTab", value: string): void }>();

const SUBMISSION_ROUTE_NAME = "Form Submission Page";
const TABS = ["Build", "Design", "Settings", "Share & Embed", "Versions", "Analytics"] as const;

const tabIndex = computed({
    get: () => {
        const i = TABS.indexOf(props.activeTab as (typeof TABS)[number]);
        return i === -1 ? 0 : i;
    },
    set: (idx) => emit("update:activeTab", TABS[idx])
});

/**
 * Inside the Desk "forms-pro-designer" page (Megasol Marketing) the editor runs in
 * a same-origin iframe. Leaving the editor must then return to the Forms list of the
 * sidebar it was opened from, not to the Forms Pro pages inside the frame.
 * Returns true when the Desk handled the navigation.
 */
function leaveToDeskList(): boolean {
    try {
        if (window.parent === window) return false;
        const parentFrappe = (window.parent as any).frappe;
        const designer = parentFrappe?.container?.page?.forms_designer;
        if (!parentFrappe || !designer) return false;
        parentFrappe.set_route(designer.listHref || "/desk/List/Form/List");
        return true;
    } catch {
        return false; // cross-origin or no Desk: stay inside Forms Pro
    }
}

function goBack() {
    if (leaveToDeskList()) return;
    router.replace({ name: "Dashboard" });
}

function goToFormsHome(name: "Dashboard" | "Home") {
    if (leaveToDeskList()) return;
    router.push({ name });
}

const isSaving = computed(() => editFormStore.isSaving);
const isDirty = computed(() => editFormStore.isUnsaved);
const isPublished = computed(() => editFormStore.isPublished);

// Saving only touches the draft now - visitors keep seeing the published
// snapshot until "Update published form" is pressed.
const hasUnpublishedChanges = computed(() => editFormStore.hasUnpublishedChanges);
const isPublishing = ref(false);

/**
 * One status, one action.
 *
 * The draft saves itself, so save state is reported as a quiet phrase rather
 * than a button - a "Save" button you never need to press is just noise. The
 * publish button only appears when pressing it would actually do something;
 * when the live form already matches the draft there is nothing to say beyond
 * "Published".
 */
const saveStatus = computed(() => {
    if (isSaving.value) return "Saving…";
    if (isDirty.value) return "Unsaved";
    return "Saved";
});

const saveTooltip = computed(() => {
    if (isSaving.value) return "Saving your draft…";
    if (isDirty.value) return "Your draft saves automatically - ⌘S to save now";
    return "All changes saved to your draft";
});

const needsPublish = computed(
    () => !isPublished.value || hasUnpublishedChanges.value
);

const publishLabel = computed(() =>
    isPublished.value ? "Publish changes" : "Publish"
);

const publishTooltip = computed(() => {
    if (!isPublished.value) return "Make this form publicly available";
    return "Visitors still see the previous version - press to push your changes live";
});

async function onPublish() {
    if (isPublishing.value) return;
    if (isPublished.value && !hasUnpublishedChanges.value) return;
    isPublishing.value = true;
    try {
        await editFormStore.publish();
    } catch {
        // store surfaces the error
    } finally {
        isPublishing.value = false;
    }
}

async function onUnpublish() {
    if (isPublishing.value) return;
    isPublishing.value = true;
    try {
        await editFormStore.unpublish();
    } catch {
        // store surfaces the error
    } finally {
        isPublishing.value = false;
    }
}

async function onSave() {
    if (!isDirty.value || isSaving.value) return;
    try {
        await editFormStore.save();
    } catch {
        // store surfaces the error
    }
}

// The draft autosaves, but ⌘S / Ctrl+S is muscle memory - honour it rather
// than letting the browser open a save-page dialog over the builder.
function onSaveShortcut(e: KeyboardEvent) {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        onSave();
    }
}
onMounted(() => window.addEventListener("keydown", onSaveShortcut));
onBeforeUnmount(() => window.removeEventListener("keydown", onSaveShortcut));

const openFormSubmissionPage = () => {
    const route = editFormStore.originalFormData?.route;
    if (!route) return;
    const routeRecord = router.getRoutes().find((r) => r.name === SUBMISSION_ROUTE_NAME);
    if (!routeRecord) return;
    const path = routeRecord.path.replace(/:\w+\(.*?\)/, route);
    window.open(router.resolve(path).href, "_blank");
};

const duplicating = ref(false);
const archiving = ref(false);

async function duplicateForm() {
    const name = editFormStore.originalFormData?.name;
    if (!name) return;
    duplicating.value = true;
    try {
        const res = await createResource({
            url: "forms_pro.api.v1.builder.data.duplicate_form",
            method: "POST",
            makeParams() {
                return { form_name: name };
            },
        }).submit();
        const newName = res?.name;
        const newTitle = res?.title;
        if (newName) {
            toast.success(`"${newTitle}" created.`);
            router.push({ name: "Edit Form", params: { id: newName } });
        }
    } catch {
        toast.error("Duplication failed.");
    } finally {
        duplicating.value = false;
    }
}

async function archiveForm() {
    const name = editFormStore.originalFormData?.name;
    if (!name || !confirm("Archive this form? It will be hidden from public routes.")) return;
    archiving.value = true;
    try {
        await createResource({
            url: "forms_pro.api.v1.builder.data.archive_form",
            method: "POST",
            makeParams() {
                return { form_name: name };
            },
        }).submit();
        toast.warning("Form archived.");
        goToFormsHome("Home");
    } catch {
        toast.error("Archive failed.");
    } finally {
        archiving.value = false;
    }
}

const isArchived = computed(() => editFormStore.originalFormData?.status === "Archived");

/** FB-08: an archived form comes back as a Draft; publish it to reopen it. */
async function restoreForm() {
    const name = editFormStore.originalFormData?.name;
    if (!name) return;
    try {
        await createResource({
            url: "forms_pro.api.v1.builder.data.restore_form",
            method: "POST",
            makeParams() {
                return { form_name: name };
            },
        }).submit();
        await (editFormStore as any).formResource?.reload?.();
        toast.success("Form restored as a draft. Publish it to accept answers again.");
    } catch {
        toast.error("Restore failed.");
    }
}

async function onDeleteForm() {
    const name = editFormStore.originalFormData?.name;
    if (!name) return;
    const title = editFormStore.formData?.title || name;
    if (!window.confirm(`Delete "${title}" permanently? This cannot be undone.`)) return;
    try {
        await createResource({
            url: "forms_pro.api.v1.builder.data.delete_form",
            method: "POST",
            makeParams() {
                return { form_name: name };
            },
        }).submit();
        toast.success("Form deleted.");
        goBack();
    } catch (err: any) {
        const msg = err?.messages?.[0] || err?.message || "Delete failed.";
        toast.error(msg);
    }
}

/**
 * FB-22: the language being edited. The form's own language edits the form;
 * any other language edits that language's translations (field panel and
 * Settings > Languages).
 */
const editLanguages = computed(() => formLanguages(editFormStore.formData as any));
const SWITCH_LANGUAGES = ["de", "fr", "it", "en"] as const;

function isLanguageActive(code: string): boolean {
    const primary = editLanguages.value[0] || "en";
    const current = editFormStore.editLanguage || primary;
    return current === code;
}

function selectEditorLanguage(code: string) {
    const primary = editLanguages.value[0] || "en";
    if (code === primary) {
        editFormStore.editLanguage = "";
        return;
    }
    const fd = editFormStore.formData as any;
    if (!editLanguages.value.includes(code)) {
        const list = Array.isArray(fd.languages) ? fd.languages : [];
        if (!list.some((r: any) => (typeof r === "string" ? r : r?.language) === code)) {
            fd.languages = [...list, { language: code }];
        }
    }
    editFormStore.editLanguage = code;
}

// Unpublish lives here rather than in the header: it is rare and destructive,
// and sitting next to Publish it was mostly a chance to hit the wrong one.
const moreDropdownOptions = computed(() => [
    ...(editFormStore.originalFormData?.route
        ? [{ label: "Open live form", icon: "external-link", onClick: openFormSubmissionPage }]
        : []),
    {
        label: "Duplicate",
        icon: "copy",
        onClick: duplicateForm,
    },
    ...(isPublished.value
        ? [{ label: "Unpublish", icon: "cloud-off", theme: "red", onClick: onUnpublish }]
        : []),
    isArchived.value
        ? { label: "Restore", icon: "rotate-ccw", onClick: restoreForm }
        : { label: "Archive", icon: "archive", theme: "red", onClick: archiveForm },
    // delete_form needs the "delete" ptype specifically, stricter than the
    // "write" this builder is already gated on - a write-only user would
    // otherwise see a Delete option that the server then refuses.
    ...(editFormStore.formData?.permissions?.delete
        ? [{ label: "Delete form", icon: "trash-2", theme: "red", onClick: onDeleteForm }]
        : []),
]);
</script>

<template>
    <header class="bg-surface-base border-b border-outline-gray-1 sticky top-0 z-20 shrink-0" data-form-builder-component="form-builder-header">
        <!--
            Three parts, with the outer two sharing the leftover width equally
            (`flex-1 basis-0`) so the tabs sit in the middle of the header
            rather than the middle of whatever space is left. `justify-between`
            alone moved them rightwards as the form name grew, which is why a
            long title pushed the tabs off centre.
        -->
        <div class="flex items-center px-4 sm:px-6 h-14 gap-3">
            <!-- Left: Back, Logo, Form Title -->
            <div class="flex flex-1 basis-0 items-center gap-3 min-w-0">
                <!-- Back -->
                <Tooltip text="Back to form overview" placement="bottom">
                    <Button
                        variant="ghost"
                        size="sm"
                        icon="arrow-left"
                        aria-label="Back to form overview"
                        class="-ml-2 shrink-0"
                        @click="goBack"
                    />
                </Tooltip>

                <!-- Logo -->
                <button
                    class="flex items-center shrink-0 hover:bg-surface-gray-2 active:bg-surface-gray-3 transition-base rounded-4 px-2 py-1.5 focus-visible:outline-none focus-visible:focus-ring"
                    aria-label="All forms"
                    @click="goToFormsHome('Dashboard')"
                >
                    <Logo />
                </button>

                <!-- Vertical divider -->
                <div class="h-5 w-px bg-outline-gray-1 shrink-0" aria-hidden="true" />

                <!-- Form title + status + route -->
                <div class="flex items-center gap-2 min-w-0">
                    <!--
                        The form's name, edited here. The heading on the canvas
                        belongs to the step being edited, so in a multi-step
                        form this is the only place the form itself is named.
                    -->
                    <input
                        v-if="editFormStore.formData"
                        v-model="editFormStore.formData.title"
                        type="text"
                        aria-label="Form name"
                        placeholder="Untitled Form"
                        :title="editFormStore.formData.title || 'Untitled Form'"
                        class="form-name-input text-sm-semibold text-ink-gray-9 bg-transparent border border-transparent rounded px-1 py-0.5 -mx-1 truncate min-w-[4ch] max-w-[120px] md:max-w-[200px] lg:max-w-[260px] hover:border-outline-gray-2 focus:border-outline-gray-3 focus:bg-surface-white focus:outline-none focus:ring-0 placeholder:text-ink-gray-4"
                        @keydown.enter="($event.target as HTMLInputElement).blur()"
                    />
                    <Tooltip
                        v-if="editFormStore.originalFormData?.route"
                        text="Open live form"
                        placement="bottom"
                    >
                        <button
                            type="button"
                            class="hidden xl:inline-flex max-w-[160px] items-center rounded px-1.5 py-0.5 text-xs text-ink-gray-5 transition-colors hover:bg-surface-gray-2 hover:text-ink-gray-7 focus-visible:outline-none focus-visible:focus-ring"
                            @click="openFormSubmissionPage"
                        >
                            <span class="truncate">/{{ editFormStore.originalFormData?.route }}</span>
                        </button>
                    </Tooltip>
                </div>
            </div>

            <!-- Center: Studio Navigation Tabs (Centered segmented control with clean Frappe friendly radius curves) -->
            <nav class="hidden sm:flex items-center p-1 bg-surface-gray-2 rounded-xl border border-outline-gray-1/80 shrink-0 shadow-2xs">
                <button
                    v-for="(t, idx) in TABS"
                    :key="t"
                    type="button"
                    @click="tabIndex = idx"
                    class="px-3.5 py-1.5 text-xs font-medium rounded-lg transition-all duration-150 whitespace-nowrap"
                    :class="
                        tabIndex === idx
                            ? 'bg-surface-white text-ink-gray-9 shadow-xs font-semibold border border-outline-gray-2/40'
                            : 'text-ink-gray-6 hover:text-ink-gray-9 hover:bg-surface-white/60'
                    "
                >
                    {{ t }}
                </button>
            </nav>

            <!-- Right side actions -->
            <div class="flex flex-1 basis-0 items-center justify-end gap-2 min-w-0">
                <span
                    v-if="isArchived"
                    class="text-xs font-medium px-2 py-0.5 rounded bg-surface-amber-2 text-ink-amber-8"
                    data-testid="archived-badge"
                >Archived</span>
                <div
                    class="inline-flex items-center rounded border border-outline-gray-2 bg-surface-gray-1 p-0.5"
                    role="group"
                    aria-label="Language being edited"
                    data-testid="editor-language"
                >
                    <button
                        v-for="code in SWITCH_LANGUAGES"
                        :key="code"
                        type="button"
                        :title="LANGUAGE_NAMES[code] || code.toUpperCase()"
                        class="px-2 py-0.5 text-xs font-medium rounded transition-colors"
                        :class="
                            isLanguageActive(code)
                                ? 'bg-surface-white text-ink-gray-9 shadow-sm'
                                : 'text-ink-gray-5 hover:text-ink-gray-8'
                        "
                        @click="selectEditorLanguage(code)"
                    >
                        {{ code.toUpperCase() }}
                    </button>
                </div>
                <Tooltip text="Preview" placement="bottom">
                    <Button variant="ghost" size="sm" icon="play" @click="showPreview = true" />
                </Tooltip>
                <Dropdown
                    :button="{
                        icon: 'more-horizontal',
                        variant: 'ghost',
                        size: 'sm',
                    }"
                    placement="right"
                    :options="moreDropdownOptions"
                />
                <div class="h-5 w-px bg-outline-gray-1 mx-1 shrink-0" aria-hidden="true" />

                <!-- Draft state: one quiet phrase, never a button -->
                <Tooltip :text="saveTooltip" placement="bottom">
                    <span
                        class="hidden md:inline-flex items-center gap-1.5 shrink-0 text-xs tabular-nums transition-colors"
                        :class="isDirty || isSaving ? 'text-ink-gray-5' : 'text-ink-gray-4'"
                        aria-live="polite"
                    >
                        <span
                            class="size-1.5 rounded-full transition-colors"
                            :class="isSaving ? 'bg-gray-400 animate-pulse' : isDirty ? 'bg-amber-500' : 'bg-green-600'"
                            aria-hidden="true"
                        />
                        {{ saveStatus }}
                    </span>
                </Tooltip>

                <!-- Publish: shown only when pressing it would change something -->
                <Tooltip v-if="needsPublish" :text="publishTooltip" placement="bottom">
                    <Button
                        variant="solid"
                        theme="gray"
                        size="sm"
                        :loading="isPublishing"
                        :label="publishLabel"
                        @click="onPublish"
                    />
                </Tooltip>
                <span
                    v-else
                    class="inline-flex items-center gap-1.5 shrink-0 rounded bg-surface-green-2 px-2 py-1 text-xs font-medium text-ink-green-3"
                >
                    <span class="size-1.5 rounded-full bg-green-600" aria-hidden="true" />
                    Published
                </span>
            </div>
        </div>
    </header>
    <PreviewDialog :show="showPreview" @close="showPreview = false" />
</template>

<style scoped>
/* As wide as the name, within the max-width above. */
.form-name-input {
    field-sizing: content;
}
</style>
