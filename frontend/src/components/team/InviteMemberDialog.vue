<script setup lang="ts">
import { ref, computed, watch } from "vue";
import * as z from "zod";
import {
    Dialog,
    FormControl,
    ErrorMessage,
    Button,
    Avatar as FrappeAvatar,
    createResource,
} from "frappe-ui";
import { useTeam } from "@/stores/team";
import { toast } from "vue-sonner";

const props = defineProps<{
    teamId?: string;
    formId?: string;
}>();

const emit = defineEmits<{
    (e: "update:modelValue", val: boolean): void;
    (e: "members-added", data?: any): void;
}>();

const team = useTeam();
const open = defineModel<boolean>({ required: true, default: false });

const effectiveTeamId = computed(() => props.teamId || team.targetTeamId);
const isAddingUser = ref(false);

const activeMode = ref<"existing" | "invite" | "team">("existing");
const selectedExistingUser = ref<string>("");
const selectedTeamId = ref<string>("");
const selectedTeamMemberEmails = ref<string[]>([]);
const grantFormAccess = ref(true);

const availableUsersResource = createResource({
    url: "forms_pro.api.team.get_users_for_team_addition",
    auto: false,
    makeParams() {
        return {
            team_id: effectiveTeamId.value,
        };
    },
});

const availableTeamsResource = createResource({
    url: "forms_pro.api.team.get_teams_for_team_addition",
    auto: false,
    makeParams() {
        return {
            team_id: effectiveTeamId.value,
        };
    },
});

watch(
    () => [open.value, effectiveTeamId.value] as const,
    ([isOpen, id]) => {
        if (isOpen && id) {
            availableUsersResource.fetch({ team_id: id });
            availableTeamsResource.fetch({ team_id: id });
        }
    },
    { immediate: true }
);

const existingUserOptions = computed(() => {
    const data = availableUsersResource.data;
    if (!Array.isArray(data)) return [];
    return data.map((u: any) => ({
        label: `${u.label} (${u.email})`,
        value: u.email,
    }));
});

const availableTeams = computed(() => {
    const data = availableTeamsResource.data;
    if (!Array.isArray(data)) return [];
    return data;
});

const selectedTeamObj = computed(() => {
    if (!selectedTeamId.value) return null;
    return availableTeams.value.find((t: any) => t.name === selectedTeamId.value) || null;
});

watch(selectedTeamObj, (newTeam) => {
    if (newTeam && Array.isArray(newTeam.members)) {
        selectedTeamMemberEmails.value = newTeam.members
            .filter((m: any) => !m.is_existing)
            .map((m: any) => m.email);
    } else {
        selectedTeamMemberEmails.value = [];
    }
});

async function addSelectedExistingUser() {
    if (!selectedExistingUser.value || !effectiveTeamId.value) return;
    isAddingUser.value = true;
    try {
        await team.addMemberToTeam(selectedExistingUser.value, effectiveTeamId.value);
        selectedExistingUser.value = "";
        emit("members-added");
        open.value = false;
    } catch (err) {
        console.error(err);
    } finally {
        isAddingUser.value = false;
    }
}

async function addSelectedTeam() {
    if (!selectedTeamId.value || !effectiveTeamId.value) return;
    isAddingUser.value = true;
    try {
        const res = await team.addTeamToTeam(
            selectedTeamId.value,
            effectiveTeamId.value,
            selectedTeamMemberEmails.value,
            props.formId,
            Boolean(props.formId && grantFormAccess.value)
        );
        selectedTeamId.value = "";
        selectedTeamMemberEmails.value = [];
        emit("members-added", res);
        open.value = false;
    } catch (err) {
        console.error(err);
    } finally {
        isAddingUser.value = false;
    }
}

const inviteEmails = ref<string[]>([]);
const emailInput = ref("");
const emailInputError = ref<string>("");

const emailSchema = z.email();

function addInviteEmail() {
    const trimmed = emailInput.value.trim();
    if (!trimmed) return;
    const result = emailSchema.safeParse(trimmed);
    if (!result.success) {
        emailInputError.value = result.error.issues.map((issue) => issue.message).join(", ");
        return;
    }
    if (inviteEmails.value.includes(result.data)) {
        emailInputError.value = "Email already added";
        return;
    }
    inviteEmails.value.push(result.data);
    emailInput.value = "";
    emailInputError.value = "";
}

function removeInviteEmail(email: string) {
    inviteEmails.value = inviteEmails.value.filter((e) => e !== email);
}

function sendInvitationEmails() {
    if (!effectiveTeamId.value) return;
    isAddingUser.value = true;
    createResource({
        url: "forms_pro.api.team.invite_team_members",
        method: "POST",
        makeParams() {
            return {
                team_id: effectiveTeamId.value,
                emails: inviteEmails.value,
            };
        },
        onSuccess: () => {
            toast.success("Invitations sent successfully");
            emit("members-added");
            open.value = false;
            inviteEmails.value = [];
            isAddingUser.value = false;
        },
        onError: (error: Error) => {
            toast.error("Failed to send invitations", {
                description: error.message,
            });
            isAddingUser.value = false;
        },
    }).submit();
}

const dialogActions = computed(() => [
    {
        label:
            activeMode.value === "existing"
                ? isAddingUser.value
                    ? "Adding..."
                    : "Add User to Team"
                : activeMode.value === "invite"
                    ? isAddingUser.value
                        ? "Sending..."
                        : "Send Invitations"
                    : isAddingUser.value
                        ? "Adding..."
                        : "Add Team",
        disabled:
            isAddingUser.value ||
            (activeMode.value === "existing"
                ? !selectedExistingUser.value
                : activeMode.value === "invite"
                    ? inviteEmails.value.length === 0
                    : !selectedTeamId.value || selectedTeamMemberEmails.value.length === 0),
        variant: "solid" as const,
        onClick: () => {
            if (activeMode.value === "existing") {
                addSelectedExistingUser();
            } else if (activeMode.value === "invite") {
                sendInvitationEmails();
            } else {
                addSelectedTeam();
            }
        },
    },
]);
</script>
<template>
    <Dialog
        v-model="open"
        :options="{
            title: 'Add Members to Team',
            size: 'lg',
            actions: dialogActions,
        }"
    >
        <template #body-content>
            <div class="flex flex-col gap-4">
                <!-- Mode Switcher -->
                <div class="flex gap-2 p-1 bg-surface-gray-2 rounded-lg w-fit">
                    <button
                        type="button"
                        class="px-3 py-1 text-sm font-medium rounded-md transition-colors"
                        :class="
                            activeMode === 'existing'
                                ? 'bg-surface-white text-ink-gray-9 shadow-sm'
                                : 'text-ink-gray-5 hover:text-ink-gray-8'
                        "
                        @click="activeMode = 'existing'"
                    >
                        Select System User
                    </button>
                    <button
                        type="button"
                        class="px-3 py-1 text-sm font-medium rounded-md transition-colors"
                        :class="
                            activeMode === 'invite'
                                ? 'bg-surface-white text-ink-gray-9 shadow-sm'
                                : 'text-ink-gray-5 hover:text-ink-gray-8'
                        "
                        @click="activeMode = 'invite'"
                    >
                        Invite by Email
                    </button>
                    <button
                        type="button"
                        class="px-3 py-1 text-sm font-medium rounded-md transition-colors"
                        :class="
                            activeMode === 'team'
                                ? 'bg-surface-white text-ink-gray-9 shadow-sm'
                                : 'text-ink-gray-5 hover:text-ink-gray-8'
                        "
                        @click="activeMode = 'team'"
                    >
                        Add Team
                    </button>
                </div>

                <!-- Existing User Mode -->
                <div v-if="activeMode === 'existing'" class="flex flex-col gap-2">
                    <label class="text-sm font-medium text-ink-gray-7">Select an existing system user</label>
                    <select
                        v-model="selectedExistingUser"
                        class="w-full px-3 py-2 border rounded-md text-sm bg-surface-white focus:outline-none focus:ring-1 focus:ring-primary-500"
                    >
                        <option value="" disabled>Select a user to add...</option>
                        <option
                            v-for="opt in existingUserOptions"
                            :key="opt.value"
                            :value="opt.value"
                        >
                            {{ opt.label }}
                        </option>
                    </select>
                    <p v-if="existingUserOptions.length === 0" class="text-xs text-ink-gray-5 italic">
                        No other system users found, or all users are already in this team. Use "Invite by Email" to invite external users.
                    </p>
                </div>

                <!-- Invite Mode -->
                <div v-else-if="activeMode === 'invite'" class="flex flex-col gap-3">
                    <div class="flex items-center gap-2">
                        <FormControl
                            v-model="emailInput"
                            label="Invite by Email"
                            type="email"
                            variant="outline"
                            class="flex-1"
                            @keydown.enter.prevent="addInviteEmail"
                            description="Enter email and press Enter"
                        />
                        <Button size="sm" icon-left="plus" @click="addInviteEmail"> Add </Button>
                    </div>
                    <ErrorMessage :message="emailInputError" />
                    <ul v-if="inviteEmails.length" class="flex flex-col gap-2">
                        <span class="text-base font-medium text-ink-gray-8">Recipients</span>
                        <li v-for="email in inviteEmails" :key="email" class="flex items-center gap-2">
                            <FrappeAvatar :label="email" size="sm" />
                            <span class="text-sm text-ink-gray-6 flex-1">{{ email }}</span>
                            <Button
                                icon="trash"
                                variant="subtle"
                                size="sm"
                                @click="removeInviteEmail(email)"
                            />
                        </li>
                    </ul>
                </div>

                <!-- Add Team Mode -->
                <div v-else-if="activeMode === 'team'" class="flex flex-col gap-3">
                    <div class="flex flex-col gap-2">
                        <label class="text-sm font-medium text-ink-gray-7">Select an existing team</label>
                        <select
                            v-model="selectedTeamId"
                            class="w-full px-3 py-2 border rounded-md text-sm bg-surface-white focus:outline-none focus:ring-1 focus:ring-primary-500"
                        >
                            <option value="" disabled>Select a team to add...</option>
                            <option
                                v-for="t in availableTeams"
                                :key="t.name"
                                :value="t.name"
                            >
                                {{ t.team_name }} ({{ t.new_members_count }} new of {{ t.total_members }} member{{ t.total_members === 1 ? '' : 's' }})
                            </option>
                        </select>
                        <p v-if="availableTeams.length === 0 && !availableTeamsResource.loading" class="text-xs text-ink-gray-5 italic">
                            No other teams found in the system.
                        </p>
                    </div>

                    <!-- Selected Team Members Preview -->
                    <div v-if="selectedTeamObj" class="flex flex-col gap-2 pt-1">
                        <div class="flex items-center justify-between text-xs text-ink-gray-6">
                            <span class="font-medium text-ink-gray-8">Team Members ({{ selectedTeamObj.total_members }})</span>
                            <span v-if="selectedTeamObj.new_members_count > 0" class="text-emerald-700 font-medium">
                                {{ selectedTeamMemberEmails.length }} of {{ selectedTeamObj.new_members_count }} new members selected
                            </span>
                        </div>

                        <div v-if="selectedTeamObj.total_members === 0" class="p-3 bg-surface-gray-1 border border-outline-gray-2 rounded-lg text-xs text-ink-gray-5 text-center">
                            This team has no members.
                        </div>

                        <div v-else-if="selectedTeamObj.new_members_count === 0" class="p-3 bg-surface-gray-1 border border-outline-gray-2 rounded-lg text-xs text-ink-gray-5 text-center">
                            All members from this team are already in the current team.
                        </div>

                        <ul v-else class="flex flex-col gap-1.5 max-h-48 overflow-y-auto border border-outline-gray-2 rounded-lg p-2 bg-surface-gray-1">
                            <li
                                v-for="m in selectedTeamObj.members"
                                :key="m.email"
                                class="flex items-center justify-between gap-2 p-1.5 rounded-md hover:bg-surface-white transition-colors"
                            >
                                <div class="flex items-center gap-2 min-w-0">
                                    <input
                                        v-if="!m.is_existing"
                                        type="checkbox"
                                        :value="m.email"
                                        v-model="selectedTeamMemberEmails"
                                        class="rounded text-primary-600 focus:ring-primary-500 h-4 w-4"
                                    />
                                    <FrappeAvatar :label="m.full_name || m.email" size="sm" />
                                    <div class="min-w-0">
                                        <p class="text-sm font-medium text-ink-gray-8 truncate">{{ m.full_name }}</p>
                                        <p class="text-xs text-ink-gray-5 truncate">{{ m.email }}</p>
                                    </div>
                                </div>
                                <div>
                                    <span v-if="m.is_existing" class="text-xs text-ink-gray-4 px-2 py-0.5 rounded bg-surface-gray-2">
                                        Already added
                                    </span>
                                    <span v-else class="text-xs text-primary-700 bg-primary-50 px-2 py-0.5 rounded font-medium">
                                        {{ m.role || 'Member' }}
                                    </span>
                                </div>
                            </li>
                        </ul>

                        <!-- Option to grant form access if in form context -->
                        <div v-if="props.formId && selectedTeamObj.new_members_count > 0" class="flex items-center gap-2 pt-2 border-t border-outline-gray-2">
                            <input
                                id="grantFormAccessCheckbox"
                                type="checkbox"
                                v-model="grantFormAccess"
                                class="rounded text-primary-600 focus:ring-primary-500 h-4 w-4"
                            />
                            <label for="grantFormAccessCheckbox" class="text-xs font-medium text-ink-gray-7 cursor-pointer">
                                Also grant view, edit & share access to this form
                            </label>
                        </div>
                    </div>
                </div>
            </div>
        </template>
    </Dialog>
</template>
