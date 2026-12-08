<script setup lang="ts">
import { computed, ref } from "vue";
import { useTeam, type TeamMember } from "@/stores/team";
import { ListView, Checkbox, Tooltip, Button } from "frappe-ui";
import Avatar from "@/components/ui/Avatar.vue";
import InviteMemberDialog from "./InviteMemberDialog.vue";
import RemoveMemberDialog from "./RemoveMemberDialog.vue";
import { useRouteData } from "@/composables/useRouteData";

type TeamForManage = { my_role?: string; is_owner?: boolean };

const teamStore = useTeam();
const openInviteMemberDialog = ref<boolean>(false);
const openRemoveMemberDialog = ref<boolean>(false);
const memberToRemove = ref<TeamMember | null>(null);

// get_team_for_manage sends my_role precisely so the screen can hide admin
// controls from members - previously fetched and discarded.
const { data: teamManageData } = useRouteData<TeamForManage>();
const isTeamAdmin = computed(() => teamManageData.value?.my_role === "Admin");

const columns = computed(() => [
    {
        label: "Name",
        key: "full_name",
        width: 3,
    },
    {
        label: "Can Add Members?",
        key: "can_edit_team",
        width: 3,
    },
    {
        label: "Actions",
        key: "actions",
        width: 1,
    },
]);

function handleMemberRemoval(row: TeamMember) {
    memberToRemove.value = row;
    openRemoveMemberDialog.value = true;
}
</script>
<template>
    <InviteMemberDialog v-model="openInviteMemberDialog" />
    <RemoveMemberDialog v-model="openRemoveMemberDialog" v-model:member="memberToRemove" />
    <div class="flex flex-col gap-2">
        <div class="flex justify-between items-center">
            <h3 class="font-medium">Team Members</h3>
            <Button
                v-if="isTeamAdmin"
                icon-left="plus"
                label="Add / Invite Member"
                variant="outline"
                @click="openInviteMemberDialog = true"
            />
        </div>
        <ListView
            :selectable="false"
            :columns="columns"
            :rows="teamStore.teamMembers"
            :options="{
                selectable: false,
                emptyState: {
                    title: 'No Team Members Added',
                    description: isTeamAdmin
                        ? 'Add team members to your team to get started'
                        : 'This team has no other members yet',
                    button: isTeamAdmin
                        ? {
                            label: 'Add / Invite Member',
                            variant: 'solid',
                            onClick: () => {
                                openInviteMemberDialog = true;
                            },
                        }
                        : undefined,
                },
            }"
            row-key="email"
        >
            <!-- @vue-expect-error -->
            <template #cell="{ item, row, column }">
                <Checkbox
                    v-if="column.key === 'can_edit_team'"
                    :disabled="!isTeamAdmin || row.is_owner"
                    :model-value="row.can_edit_team"
                    @update:model-value="
                        () => {
                            teamStore.toggleEditPermissionForMember(row.email);
                        }
                    "
                />
                <div v-else-if="column.key === 'actions'">
                    <Tooltip v-if="row.is_owner" text="Owner cannot be removed from the team">
                        <span class="text-sm text-ink-gray-5 italic">Owner</span>
                    </Tooltip>
                    <Button
                        v-else-if="isTeamAdmin"
                        size="sm"
                        variant="ghost"
                        icon="trash"
                        :label="`Remove ${row.full_name} from the team`"
                        @click="handleMemberRemoval(row)"
                    />
                </div>
                <div class="flex items-center gap-2" v-else>
                    <Avatar :userId="row.email" />
                    <span class="text-base">{{ row.full_name }}</span>
                </div>
            </template>
        </ListView>
    </div>
</template>
