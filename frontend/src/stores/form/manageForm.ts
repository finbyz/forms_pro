import { defineStore } from "pinia";
import { ref, computed } from "vue";
import { createResource } from "frappe-ui";
import { toast } from "vue-sonner";
// @ts-ignore
import { sessionUser } from "@/data/session";
import { useRouteData as useRouteDataStore } from "@/stores/routeData";
import { errorMessage } from "@/utils/errorMessage";

export type PermissionTypes = "read" | "write" | "share" | "submit";

export type AccessPermissions = {
  read: boolean;
  write: boolean;
  share: boolean;
  submit: boolean;
};

export type SharedAccessUser = {
  full_name: string;
  user_image: string | null;
  email: string;
  read: boolean;
  write: boolean;
  share: boolean;
  submit: boolean;
};

export const useManageForm = defineStore("manageForm", () => {
  const routeData = useRouteDataStore();
  const currentFormId = ref<string>("");

  // Primary form document is now resolved by the router guard via
  // get_form_for_view and surfaced through the routeData store. This
  // store no longer fetches the Form doc itself.
  const formData = computed<any>(() => routeData.state.data as any);
  const formFields = computed(() => formData.value?.fields || []);
  const formOwner = computed(() => formData.value?.owner || null);
  const sharedAccessUsers = computed<SharedAccessUser[]>(
    () => formAccessResource.data || []
  );

  const overviewStats = computed(() => formData.value?.overview_stats || null);
  const totalSubmissions = computed<number>(
    () => formData.value?.overview_stats?.total_submissions ?? 0
  );
  const submissionsThisWeek = computed<number>(
    () => formData.value?.overview_stats?.submissions_this_week ?? 0
  );
  const recentSubmissions = computed<any[]>(
    () => formData.value?.overview_stats?.recent_submissions ?? []
  );
  const isPublished = computed<boolean>(
    () => Boolean(formData.value?.is_published)
  );
  const isTogglingPublish = ref(false);

  // Check if the current user has share access to the form
  // The DocShare row alone misses role-level share rights (System Manager,
  // Marketing Manager): `formData.permissions.share` is the server's own
  // frappe.has_permission check, which `get_form_shared_with` doesn't carry.
  const userHasShareAccess = computed<boolean>(
    () =>
      formData.value?.permissions?.share === true ||
      (formAccessResource.data?.find(
        (user: SharedAccessUser) => user.email === sessionUser()
      )?.share ?? false)
  );

  const formAccessResource = createResource({
    url: "forms_pro.api.form.get_form_shared_with",
    method: "GET",
    makeParams() {
      return {
        form_id: currentFormId.value,
      };
    },
  });

  async function initialize(formId: string) {
    currentFormId.value = formId;
    formAccessResource.fetch();
  }

  /**
   * Add access to the form for a user
   * @param userId - The ID of the user to add access to
   * @param access - The access permissions to add (read, write, share, submit)
   */
  function addAccess(userId: string, access: AccessPermissions) {
    const _access = createResource({
      url: "forms_pro.api.form.add_form_access",
      method: "POST",
      makeParams() {
        return {
          form_id: currentFormId.value,
          user: userId,
          read: Boolean(access.read),
          write: Boolean(access.write),
          share: Boolean(access.share),
          submit: Boolean(access.submit),
        };
      },
      onSuccess() {
        formAccessResource.reload();
        toast.success("Access added successfully");
      },
      onError(error: Error) {
        toast.error(errorMessage(error, "Failed to give access to the user."));
      },
    });
    _access.submit();
  }

  /**
   * Set a permission for a user
   * @param userId - The ID of the user to set the permission for
   * @param permission - The permission to set (read, write, share, submit)
   * @param value - The value of the permission (true or false)
   */
  function setPermission(
    userId: string,
    permission: PermissionTypes,
    value: boolean
  ) {
    const _permission = createResource({
      url: "forms_pro.api.form.set_form_permission",
      method: "POST",
      makeParams() {
        return {
          form_id: currentFormId.value,
          user: userId,
          permission_to: permission,
          value: value ? 1 : 0,
        };
      },
      onSuccess() {
        formAccessResource.reload();
        toast.success("Permission set successfully");
      },
      onError(error: Error) {
        toast.error(errorMessage(error, "Failed to set permission."));
      },
    });
    _permission.submit();
  }

  function removeAccess(userEmail: string) {
    const _removeAccess = createResource({
      url: "forms_pro.api.form.remove_form_access",
      method: "POST",
      makeParams() {
        return {
          form_id: currentFormId.value,
          user_email: userEmail,
        };
      },
      onSuccess() {
        formAccessResource.reload();
        toast.success("Access removed successfully");
      },
      onError(error: Error) {
        toast.error(errorMessage(error, "Failed to remove access."));
      },
    });
    _removeAccess.submit();
  }

  async function togglePublish() {
    if (!currentFormId.value || isTogglingPublish.value) return;
    isTogglingPublish.value = true;
    try {
      const res = await createResource({
        url: "forms_pro.api.form.toggle_form_published",
        method: "POST",
        makeParams() {
          return {
            form_id: currentFormId.value,
          };
        },
      }).submit();

      if (formData.value && res) {
        formData.value.is_published = res.is_published;
        formData.value.status = res.status;
      }
      toast.success(
        res?.is_published
          ? "Form published successfully"
          : "Form unpublished successfully"
      );
    } catch (e: any) {
      toast.error(errorMessage(e, "Failed to update form publish status."));
    } finally {
      isTogglingPublish.value = false;
    }
  }

  async function reloadFormData() {
    if (!currentFormId.value) return;
    try {
      const res = await createResource({
        url: "forms_pro.api.form.get_form_for_view",
        params: { form_id: currentFormId.value },
        auto: false,
      }).fetch();
      if (res && routeData.state) {
        routeData.state.data = res;
      }
    } catch (e) {
      console.error(e);
    }
  }

  return {
    initialize,
    addAccess,
    setPermission,
    removeAccess,
    togglePublish,
    reloadFormData,
    isTogglingPublish,
    userHasShareAccess,
    formOwner,
    sharedAccessUsers,
    currentFormId,
    formData,
    formFields,
    overviewStats,
    totalSubmissions,
    submissionsThisWeek,
    recentSubmissions,
    isPublished,
    formAccessResource,
  };
});
