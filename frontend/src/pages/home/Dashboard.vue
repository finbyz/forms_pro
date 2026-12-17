<template>
    <Dialog v-model="showNameDialog" :options="{ title: 'Build a form' }">
        <template #body-content>
            <div class="flex flex-col gap-3">
                <div class="flex flex-col gap-1">
                    <FormControl
                        v-model="newFormName"
                        type="text"
                        label="Form name"
                        placeholder="e.g. Solar Enquiry Form"
                        :disabled="creating"
                        @keyup.enter="confirmCreateForm"
                    />
                    <p class="text-xs text-ink-gray-5">Any characters work. This is the title of the form.</p>
                    <p v-if="nameError" class="text-xs text-ink-red-4">{{ nameError }}</p>
                </div>
                <div class="flex flex-col gap-1">
                    <label class="text-sm font-medium">Pages</label>
                    <div class="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Pages">
                        <button
                            v-for="choice in pageChoices"
                            :key="choice.value"
                            type="button"
                            role="radio"
                            :aria-checked="pages === choice.value"
                            :data-testid="`pages-${choice.value}`"
                            class="rounded-md border px-3 py-2 text-left text-sm transition-colors"
                            :class="
                                pages === choice.value
                                    ? 'border-outline-gray-4 bg-surface-gray-2 text-ink-gray-9'
                                    : 'border-outline-gray-2 text-ink-gray-6 hover:bg-surface-gray-1'
                            "
                            @click="pages = choice.value"
                        >
                            <span class="block font-medium">{{ choice.label }}</span>
                            <span class="block text-xs text-ink-gray-5">{{ choice.hint }}</span>
                        </button>
                    </div>
                </div>
                <div v-if="user.hasFormsProRole" class="flex flex-col gap-1">
                    <label class="text-sm font-medium">Save the answers in</label>
                    <Combobox
                        v-model="selectedTarget"
                        :options="targetOptions"
                        placeholder="A new list just for this form"
                        :open-on-click="true"
                        :open-on-focus="true"
                    />
                    <p class="text-xs text-ink-gray-5">
                        <template v-if="!selectedTarget">
                            A new list that only this form uses. Search to pick Lead, Contact or another DocType instead.
                        </template>
                        <template v-else>
                            Each answer creates or updates a {{ targetLabel }} record. Map the fields in the builder.
                        </template>
                    </p>
                </div>
                <div class="flex flex-col gap-1">
                    <label class="text-sm font-medium">Folder</label>
                    <Combobox v-model="selectedFolder" :options="folderOptions" placeholder="No folder" />
                </div>
            </div>
        </template>
        <template #actions>
            <Button
                class="w-full"
                variant="solid"
                :loading="creating"
                :disabled="!newFormName.trim() || creating"
                @click="confirmCreateForm"
            >Create</Button>
        </template>
    </Dialog>
    <div class="flex flex-col gap-4 w-full overflow-y-auto">
        <Breadcrumbs :items="breadcrumbItems" />
        <div class="flex flex-col gap-2">
            <h2 class="text-3xl font-bold">Dashboard</h2>
            <p class="text-base">Manage and create forms</p>
        </div>
        <template v-if="user.hasFormsProRole">
            <Button class="w-fit" variant="solid" iconLeft="plus" @click="handleCreateDraftForm">
                Create
            </Button>
        </template>
        <template v-else>
            <p class="text-sm text-ink-gray-5">
                You need the Forms Pro User role to create forms. Ask your administrator.
            </p>
        </template>
        <div class="flex flex-col gap-2">
            <h3 class="font-medium">Recent</h3>
            <p class="text-sm" v-if="teamForms.loading">Loading...</p>
            <p class="text-sm" v-else-if="!teamForms.data || teamForms.data.length === 0">
                No forms created yet
            </p>
            <div
                class="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-5"
                v-else
            >
                <div v-for="form in teamForms.data" :key="form.name">
                    <FormPreviewCard :form="form" />
                </div>
            </div>
        </div>
    </div>
</template>

<script setup lang="ts">
import { useRouter } from "vue-router";
import { ref, watch, computed } from "vue";
import { toast } from "vue-sonner";
import { useUser } from "@/stores/user";
import { errorMessage } from "@/utils/errorMessage";
import {
    Dialog,
    createResource,
    Combobox,
    Breadcrumbs,
    FormControl,
} from "frappe-ui";
import {
    createNewFormWithDoctype,
    createNewForm,
    pickDefaultTarget,
} from "@/utils/form_generator";
import FormPreviewCard from "@/components/dashboard/FormPreviewCard.vue";
const router = useRouter();
const showNameDialog = ref(false);
// Reka-ui's Combobox/Listbox items treat an empty-string value as "cleared" and
// fail to register, so "No folder" needs a real sentinel, not "".
const NO_FOLDER = "__no_folder__";
const selectedFolder = ref<string>(NO_FOLDER);
const newFormName = ref("");
const nameError = ref("");
const pages = ref<"single" | "multi">("single");
const pageChoices = [
    { value: "single", label: "Single page", hint: "All questions on one page" },
    { value: "multi", label: "Multi-page", hint: "Steps with a Next button" },
] as const;
// Empty means "a list of its own": the server makes a new DocType for the form.
// Anything else is an existing DocType such as Lead or Contact. Defaults to
// Lead (or Contact) once the DocType list arrives, so leaving the field alone
// no longer creates a new DocType by accident (Ch.17 FB-10) -- a user who
// genuinely wants a list of their own still has to clear the field.
const selectedTarget = ref<string | null>(null);
const creating = ref(false);
const user = useUser();

const breadcrumbItems = ref([{ label: "Manage" }, { label: "All Forms" }]);

const doctypesList = createResource({
    url: "forms_pro.api.form.get_doctype_list",
});

// Ensure doctypesList.data is always an array to prevent Combobox errors
const targetOptions = computed(() =>
    ((doctypesList.data as string[] | undefined) || []).map((name) => ({ label: name, value: name }))
);
const targetLabel = computed(() => selectedTarget.value);

const foldersList = createResource({
    url: "forms_pro.api.form.get_link_field_options",
    params: { doctype: "FP Form Folder" },
});

// "No folder" is a synthetic option, not a real FP Form Folder record.
// get_link_field_options returns [{value, label}], not plain names.
const folderOptions = computed(() => [
    { label: "No folder", value: NO_FOLDER },
    ...(foldersList.data || []).map((row: { value: string; label: string }) => ({
        label: row.label || row.value,
        value: row.value,
    })),
]);

const folderToSave = () => (selectedFolder.value === NO_FOLDER ? undefined : selectedFolder.value);

// True once a default has been applied for the dialog that is currently (or
// was last) open, so clearing the field back to empty is a real choice.
const targetDefaulted = ref(false);

// Picks Lead, else Contact, as the default target once the list arrives --
// but never overrides a target the user already picked or deliberately
// cleared back to "a list of its own" while the dialog is open.
const applyDefaultTarget = () => {
    if (!showNameDialog.value) return;
    const options = (doctypesList.data as string[] | undefined) || [];
    const picked = pickDefaultTarget(options, selectedTarget.value, targetDefaulted.value);
    if (picked && picked !== selectedTarget.value) {
        selectedTarget.value = picked;
        targetDefaulted.value = true;
    }
};

const handleCreateDraftForm = () => {
    if (!user.currentTeam?.name) {
        toast.error("Error occured while creating form. User has no default team.");
        return;
    }
    newFormName.value = "";
    nameError.value = "";
    pages.value = "single";
    selectedTarget.value = null;
    targetDefaulted.value = false;
    selectedFolder.value = NO_FOLDER;
    if (!foldersList.data?.length) {
        foldersList.fetch();
    }
    if (user.hasFormsProRole) {
        if (!doctypesList.data?.length) {
            doctypesList.fetch();
        } else {
            applyDefaultTarget();
        }
    }
    showNameDialog.value = true;
};

const confirmCreateForm = async () => {
    if (!user.currentTeam?.name) return;
    const name = newFormName.value.trim();
    if (!name) {
        nameError.value = "Please enter a form name.";
        return;
    }
    nameError.value = "";

    creating.value = true;
    try {
        // The title is kept exactly as typed. A DocType of its own gets a
        // cleaned-up name on the server, so no character can break the create.
        const data =
            !selectedTarget.value
                ? await createNewForm(user.currentTeam.name, name, folderToSave(), pages.value)
                : await createNewFormWithDoctype(
                      selectedTarget.value,
                      user.currentTeam.name,
                      name,
                      folderToSave(),
                      pages.value
                  );
        showNameDialog.value = false;
        router.push({ name: "Edit Form", params: { id: data.form_document } });
    } catch (e: any) {
        nameError.value = errorMessage(e, "Could not create the form.");
    } finally {
        creating.value = false;
    }
};

const teamForms = createResource({
    url: "forms_pro.api.team.get_team_forms",
    makeParams() {
        return {
            team_id: user.currentTeam?.name,
        };
    },
    loading: true,
    cache: "teamForms",
});

watch(
    () => user.currentTeam,
    (currentTeam) => {
        if (currentTeam) {
            teamForms.fetch();
        }
    },
    { immediate: true }
);

watch(
    () => user.user,
    (userDoc) => {
        if (userDoc && user.hasFormsProRole) {
            doctypesList.fetch();
        }
    },
    { immediate: true }
);

// The list can take a few seconds the first time (see get_doctype_list); the
// dialog is already open by then, so apply the default once it arrives.
watch(() => doctypesList.data, applyDefaultTarget);

watch(showNameDialog, (open) => {
    if (!open) {
        selectedFolder.value = NO_FOLDER;
    }
});
</script>
