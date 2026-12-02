<script setup lang="ts">
import FormExtraSettings from "./FormExtraSettings.vue";
import { ref, watch, computed, defineAsyncComponent, onMounted } from "vue";
import { Button, FormControl, Badge, createResource } from "frappe-ui";

// Same reason as everywhere else: keep ProseMirror out of the eager graph.
const TextEditor = defineAsyncComponent(() => import("@/components/fields/TextEditor.vue"));
import { useEditForm } from "@/stores/editForm";
import { validateFormRoute } from "@/utils/form_generator";
import { sameHtml } from "@/utils/html_equivalence";
import { toast } from "vue-sonner";
import WatermarkSettings from "./WatermarkSettings.vue";
import MappingWarnings from "@/components/submissions/MappingWarnings.vue";
import { safeWebUrl } from "@/utils/formStylesheet";

const editFormStore = useEditForm();

const form = computed(() => editFormStore.formResource?.doc || {});
const original = computed(() => editFormStore.originalFormData || {});

const local = ref({
  route: "",
  stylesheet_url: "",
  match_field: "",
  access_mode: "Public" as "Public" | "Requires Login" | "Internal Only",
  record_strategy: "Create New" as "Create New" | "Update Existing" | "Collect Submission Only",
  create_target_fields: false,
  naming_pattern: "",
  success_title: "",
  success_description: "",
  success_mode: "Designed Page" as "Designed Page" | "Redirect to External URL",
  login_required: false,
  allow_incomplete: false,
  success_redirect_url: "",
});

/** Placeholders for this form's own answers, to show beside the pattern box. */
const NOT_NAMEABLE = new Set([
    "Heading 1", "Heading 2", "Heading 3", "Page Break", "Paragraph",
    "Table", "Multiselect", "Attach", "Subscriptions",
]);

const namingFieldTokens = computed(() =>
    (editFormStore.formData?.fields ?? [])
        .filter((f: any) => f.fieldname && !NOT_NAMEABLE.has(f.fieldtype))
        .map((f: any) => `{${f.fieldname}}`)
);

const accessModeOptions = [
  { label: "Public", value: "Public" },
  { label: "Requires Login", value: "Requires Login" },
] as const;

const recordStrategyOptions = computed(() => [
  { label: form.value.target_doctype === "Lead" ? "Create or update Lead by email" : "Create New", value: "Create New" },
  { label: form.value.target_doctype === "Lead" ? "Update Lead by email (create if new)" : "Update Existing", value: "Update Existing" },
  { label: "Collect Submission Only", value: "Collect Submission Only" },
]);

const successModeOptions = [
  { label: "Designed Page", value: "Designed Page" },
  { label: "Redirect to External URL", value: "Redirect to External URL" },
] as const;

const routeError = ref("");

// A form with no target_doctype has nothing to offer in the builder's DocType
// sidebar, and there was previously no way to set one after creation.
const doctypeList = createResource({
  url: "forms_pro.api.form.get_doctype_list",
  method: "GET",
  auto: true,
});

const doctypeOptions = computed(() =>
  (doctypeList.data ?? []).map((name: string) => ({ label: name, value: name }))
);

async function setTargetDoctype(value: string) {
  const { changed, seeded, hadMappings } = await editFormStore.setTargetDoctype(value);
  if (!changed) return;
  if (hadMappings) {
    toast.warning(
      "Target DocType changed - existing field mappings point at the old DocType and need review."
    );
  } else if (seeded) {
    toast.success(`Added ${seeded} required field${seeded === 1 ? "" : "s"} from ${value}`);
  }
}

/**
 * Settings the author is part-way through typing.
 *
 * Text settings are written to the form when the input loses focus, and until
 * then the typed value lives only in `local`. The refill below runs whenever
 * *anything* on the form changes -- the thank-you description editor right
 * under the title reports a change as it renders, for one -- and it used to
 * overwrite every field from the document, which still held the old value. So
 * text pasted into the thank-you title vanished a moment later. A key in here
 * is left alone until its own save has run.
 */
const editing = new Set<string>();

function markEditing(key: string) {
  editing.add(key);
}

// The panel is a local copy of the document, so it has to be refilled whenever
// the form loads or is replaced by a save response. Without this the controls
// keep their initial defaults and every visit looks like the change was lost.
watch(
    () => editFormStore.formData,
    (data) => {
        if (!data) return;
        const fresh = {
            route: data.route ?? "",
            stylesheet_url: data.stylesheet_url ?? "",
            match_field: data.match_field ?? "",
            // Keep the two in step: a legacy form may carry login_required
            // without a matching access_mode.
            access_mode:
                data.access_mode === "Requires Login" || data.login_required
                    ? "Requires Login"
                    : "Public",
            record_strategy: data.record_strategy ?? "Create New",
            create_target_fields: Boolean(data.create_target_fields),
            naming_pattern: data.naming_pattern ?? "",
            success_title: data.success_title ?? "",
            success_description: data.success_description ?? "",
            success_mode: data.success_mode ?? "Designed Page",
            login_required: !!data.login_required,
            allow_incomplete: !!data.allow_incomplete,
            success_redirect_url: data.success_redirect_url ?? "",
        };
        const merged: Record<string, any> = { ...fresh };
        for (const key of editing) {
            merged[key] = (local.value as Record<string, any>)[key];
        }
        local.value = merged as typeof local.value;
        if (!editing.has("route")) routeError.value = "";
    },
    { immediate: true, deep: true }
);

const ROUTE_PATTERN = /^[a-z0-9]+(?:[-_][a-z0-9]+)*$/;

/**
 * Validate the public route: format first (cheap), then uniqueness against
 * other forms. Returns true when the route is usable.
 */
async function validateRoute(): Promise<boolean> {
  const route = (local.value.route || "").trim();

  if (!route) {
    routeError.value = "Route cannot be empty.";
    return false;
  }
  if (!ROUTE_PATTERN.test(route)) {
    routeError.value =
      "Use lowercase letters, numbers, hyphens or underscores (e.g. solar-enquiry).";
    return false;
  }

  try {
    const taken = await validateFormRoute(editFormStore.currentFormId ?? "", route);
    if (taken) {
      routeError.value = "That route is already used by another form.";
      return false;
    }
  } catch {
    routeError.value = "Could not check the route. Please try again.";
    return false;
  }

  routeError.value = "";
  return true;
}

/** "Requires Login" is the single source of truth for login_required. */
function updateAccessMode(val: any) {
  const mode = typeof val === "string" ? val : val?.value || "Public";
  local.value.access_mode = mode;
  saveSetting("access_mode", mode);
  const requiresLogin = mode === "Requires Login";
  local.value.login_required = requiresLogin;
  saveSetting("login_required", requiresLogin ? 1 : 0);
}

function updateAllowIncomplete(val: any) {
  const checked = Boolean(val);
  local.value.allow_incomplete = checked;
  saveSetting("allow_incomplete", checked ? 1 : 0);
}

function updateRecordStrategy(val: any) {
  const strategy = typeof val === "string" ? val : val?.value || "Create New";
  local.value.record_strategy = strategy;
  saveSetting("record_strategy", strategy);
}

function updateSuccessMode(val: any) {
  const mode = typeof val === "string" ? val : val?.value || "Designed Page";
  local.value.success_mode = mode;
  saveSetting("success_mode", mode);
}

/**
 * Only DocTypes in the "User Forms" module are created and owned by Forms Pro,
 * so their naming pattern is configured here. Existing DocTypes (Referral, Customer,
 * Lead, etc.) manage their own naming series in the backend and must not be configured here.
 */
const isUserFormsModule = computed(() => {
  const mod = editFormStore.targetInfo?.module;
  if (!mod) return false;
  return mod.trim().toLowerCase().replace(/[\s_-]+/g, "") === "userforms";
});

onMounted(() => {
  if (!editFormStore.targetInfo && editFormStore.currentFormId) {
    editFormStore.loadTargetInfo?.();
  }
});

const redirectUrlError = ref("");

/**
 * Save the redirect URL once the author has finished typing it.
 *
 * It used to be written to the form on every keystroke. The column is a Frappe
 * URL field, which refuses anything without http(s):// -- so `www.finbyz.tech`,
 * or any URL half-typed when the autosave fired, failed the whole save. The
 * save carries the entire form, so the Success Mode change was thrown away with
 * it, and no redirect was ever stored. A missing scheme is now filled in, and
 * an unusable URL is reported here instead of being sent.
 */
function saveSuccessRedirectUrl() {
  let url = (local.value.success_redirect_url || "").trim();
  if (url && !/^[a-z][a-z0-9+.-]*:/i.test(url)) url = `https://${url}`;

  if (url) {
    try {
      const parsed = new URL(url.replace(/\{\{\s*submission_id\s*\}\}/g, "id"));
      if (!["http:", "https:"].includes(parsed.protocol) || !parsed.hostname.includes(".")) {
        throw new Error("not a web address");
      }
    } catch {
      redirectUrlError.value = "Enter a full web address, like https://example.com/thank-you";
      return;
    }
  }

  redirectUrlError.value = "";
  local.value.success_redirect_url = url;
  saveSetting("success_redirect_url", url);
}

function saveSetting(key: string, value: any) {
  editing.delete(key);
  if (editFormStore.formResource?.doc) {
    editFormStore.formResource.doc[key] = value;
    editFormStore.formResource.isDirty = true;
    editFormStore.triggerAutosave();
  }
}

const savingRoute = ref(false);
const stylesheetError = ref("");
const matchFieldOptions = computed(() => (editFormStore.doctypeFields ?? [])
  .filter((field: any) => ["Data", "Email", "Link", "Select", "Phone", "Number"].includes(field.fieldtype))
  .map((field: any) => ({ label: field.label || field.fieldname, value: field.fieldname })));

function saveStylesheet() {
  const url = local.value.stylesheet_url.trim();
  if (url && !safeWebUrl(url)) {
    stylesheetError.value = "Enter a complete http:// or https:// stylesheet address.";
    return;
  }
  stylesheetError.value = "";
  saveSetting("stylesheet_url", url);
}

async function updateRoute() {
  savingRoute.value = true;
  try {
    if (!(await validateRoute())) return;
    saveSetting("route", local.value.route.trim());
    toast.success("Route updated");
  } finally {
    savingRoute.value = false;
  }
}
</script>

<template>
  <div class="flex flex-col h-full bg-surface-base">
    <!-- Header -->
    <div class="flex items-center justify-between px-5 py-4 border-b border-outline-gray-1 bg-surface-base">
      <div>
        <h2 class="text-lg-semibold text-ink-gray-9">Form Settings</h2>
        <p class="text-sm text-ink-gray-5 mt-0.5">Configure form behavior and access</p>
      </div>
    </div>

    <!-- Content with scroll -->
    <div class="flex-1 overflow-y-auto">
      <div class="mx-auto max-w-3xl space-y-6 pb-10 px-5 py-5">
        <!-- General -->
        <section class="bg-surface-base rounded-6 border border-outline-gray-1 p-5">
          <div class="flex items-center gap-2 mb-5">
            <lucide-settings class="w-4 h-4 text-ink-gray-6" aria-hidden="true" />
            <h3 class="text-base-semibold text-ink-gray-8">General</h3>
          </div>
          <div class="space-y-4">
            <div class="flex flex-col gap-2">
              <label class="text-sm text-ink-gray-6">Route</label>
              <div class="flex items-start gap-2">
                <span class="text-sm text-ink-gray-5 leading-8 shrink-0">/forms/p/</span>
                <div class="flex-1 space-y-1">
                  <FormControl
                    type="text"
                    variant="subtle"
                    size="sm"
                    v-model="local.route"
                    @blur="validateRoute"
                    @update:modelValue="markEditing('route')"
                    placeholder="my-form"
                  />
                  <p v-if="routeError" class="text-xs text-ink-red-7">{{ routeError }}</p>
                </div>
                <Button
                  variant="subtle"
                  theme="gray"
                  size="sm"
                  :loading="savingRoute"
                  @click="updateRoute"
                >Save</Button>
              </div>
            </div>
            <div class="flex items-center justify-between pt-1">
              <label class="text-sm text-ink-gray-6">Status</label>
              <Badge variant="subtle" :label="form.status || 'Draft'" theme="gray" />
            </div>
          </div>
        </section>

        <!-- Access -->
        <section class="bg-surface-base rounded-6 border border-outline-gray-1 p-5">
          <div class="flex items-center gap-2 mb-5">
            <lucide-lock class="w-4 h-4 text-ink-gray-6" aria-hidden="true" />
            <h3 class="text-base-semibold text-ink-gray-8">Access</h3>
          </div>
          <div class="space-y-4">
            <div class="flex flex-col gap-2">
              <label class="text-sm text-ink-gray-6">Access Mode</label>
              <FormControl
                type="select"
                variant="subtle"
                size="sm"
                :options="accessModeOptions"
                v-model="local.access_mode"
                @update:modelValue="updateAccessMode"
              />
            </div>
            <div class="flex items-center justify-between pt-1">
              <div>
                <label class="text-sm text-ink-gray-8">Allow Partial Submissions</label>
                <p class="text-xs text-ink-gray-5 mt-0.5">Let users save incomplete forms</p>
              </div>
              <FormControl
                type="checkbox"
                size="sm"
                v-model="local.allow_incomplete"
                @update:modelValue="updateAllowIncomplete"
              />
            </div>
          </div>
        </section>

        <!-- Submission -->
        <section class="bg-surface-base rounded-6 border border-outline-gray-1 p-5">
          <div class="flex items-center gap-2 mb-5">
            <lucide-send class="w-4 h-4 text-ink-gray-6" aria-hidden="true" />
            <h3 class="text-base-semibold text-ink-gray-8">Submission</h3>
          </div>
          <div class="space-y-4">
            <div class="flex flex-col gap-2 pt-1">
              <div class="flex items-center justify-between gap-2">
                <label class="text-sm text-ink-gray-6">Target DocType</label>
                <Badge
                  variant="subtle"
                  :label="form.target_doctype || 'Not set'"
                  :theme="form.target_doctype ? 'blue' : 'orange'"
                />
              </div>
              <FormControl
                type="autocomplete"
                variant="subtle"
                size="sm"
                placeholder="Search DocType…"
                :options="doctypeOptions"
                :modelValue="form.target_doctype"
                @update:modelValue="(v: { value: string } | string) => setTargetDoctype(typeof v === 'string' ? v : v?.value)"
              />
              <p v-if="!form.target_doctype" class="text-xs text-ink-gray-5">
                Set this to list that DocType's fields in the builder sidebar.
              </p>
            </div>
            <div class="flex flex-col gap-2">
              <label class="text-sm text-ink-gray-6">Record Strategy</label>
              <FormControl type="select" variant="subtle" size="sm" :options="recordStrategyOptions" v-model="local.record_strategy" @update:modelValue="updateRecordStrategy" />
              <p v-if="form.target_doctype === 'Lead'" class="text-xs text-ink-gray-5">Lead forms always match by email: update the existing Lead or create one when no match exists. Map an email field to email_id.</p>
              <template v-else-if="local.record_strategy === 'Update Existing'">
                <label class="text-sm text-ink-gray-6">Match Existing Records By</label>
                <FormControl type="select" variant="subtle" size="sm" :options="matchFieldOptions" v-model="local.match_field" @update:modelValue="saveSetting('match_field', local.match_field)" />
                <p class="text-xs text-ink-gray-5">Update the matching record, or create one if no match exists. The matching field must be mapped and filled in.</p>
              </template>
            </div>
            <MappingWarnings :warnings="editFormStore.publishState?.mapping_warnings" />
            <div class="flex items-start justify-between gap-4 pt-1">
              <div>
                <label class="text-sm text-ink-gray-8">Create Missing Fields on {{ form.target_doctype || "Target DocType" }}</label>
                <p class="text-xs text-ink-gray-5 mt-0.5 max-w-md">
                  Answers whose field does not exist on the target are kept only in the
                  submission. Turn this on to add them as custom fields, grouped in their
                  own tab.
                </p>
              </div>
              <FormControl
                type="checkbox"
                size="sm"
                v-model="local.create_target_fields"
                @change="saveSetting('create_target_fields', local.create_target_fields ? 1 : 0)"
              />
            </div>
            <!--
              Only show Record Name Pattern if the target DocType belongs to the "User Forms" module.
              Existing DocTypes (Referral, Customer, Lead, etc.) already have their naming series set on the backend.
            -->
            <div v-if="isUserFormsModule" class="flex flex-col gap-2">
              <label class="text-sm text-ink-gray-6">Record Name Pattern</label>
              <FormControl
                type="text"
                variant="subtle"
                size="sm"
                placeholder="ENQ-{YYYY}-{#####}"
                v-model="local.naming_pattern"
                @change="saveSetting('naming_pattern', local.naming_pattern)"
                @update:modelValue="markEditing('naming_pattern')"
              />
              <p class="text-xs text-ink-gray-5">
                Leave blank for generated ID. Tokens: <code class="rounded bg-surface-gray-2 px-1">{#####}</code>, <code class="rounded bg-surface-gray-2 px-1">{YYYY}</code>, <code class="rounded bg-surface-gray-2 px-1">{MM}</code>, <code class="rounded bg-surface-gray-2 px-1">{fieldname}</code>
              </p>
            </div>
            <div class="flex flex-col gap-2">
              <label class="text-sm text-ink-gray-6">Success Mode</label>
              <FormControl
                type="select"
                variant="subtle"
                size="sm"
                :options="successModeOptions"
                v-model="local.success_mode"
                @update:modelValue="updateSuccessMode"
              />
            </div>
          </div>
        </section>

        <section class="bg-surface-base rounded-6 border border-outline-gray-1 p-5">
          <h3 class="text-base-semibold text-ink-gray-8 mb-5">Website Stylesheet</h3>
          <div class="space-y-2">
            <FormControl type="text" label="Stylesheet URL" variant="subtle" size="sm" v-model="local.stylesheet_url" placeholder="https://example.com/forms.css" @update:modelValue="markEditing('stylesheet_url')" @blur="saveStylesheet" />
            <p v-if="stylesheetError" role="alert" class="text-xs text-ink-red-7">{{ stylesheetError }}</p>
            <p class="text-xs text-ink-gray-5">Loaded inside this public form and its website embed after publishing. Use form selectors or the .fp-public-form container to style it. Keep the same URL to maintain your CSS centrally.</p>
          </div>
        </section>

        <WatermarkSettings />

        <!-- Thank-you message (conditional) -->
        <section
          v-if="local.success_mode === 'Designed Page'"
          class="bg-surface-base rounded-6 border border-outline-gray-1 p-5"
        >
          <div class="flex items-center gap-2 mb-5">
            <lucide-message-square class="w-4 h-4 text-ink-gray-6" aria-hidden="true" />
            <h3 class="text-base-semibold text-ink-gray-8">Thank-you Message</h3>
          </div>
          <div class="space-y-4">
            <div class="flex flex-col gap-2">
              <label class="text-sm text-ink-gray-6">Title</label>
              <FormControl
                type="text"
                variant="subtle"
                size="sm"
                placeholder="Thanks for getting in touch"
                v-model="local.success_title"
                @update:modelValue="markEditing('success_title')"
                @blur="saveSetting('success_title', local.success_title)"
              />
            </div>
            <div class="flex flex-col gap-2">
              <label class="text-sm text-ink-gray-6">Description</label>
              <TextEditor
                variant="outline"
                :content="local.success_description"
                editor-class="bg-surface-white w-full rounded-b form-description border rounded-b min-h-24"
                placeholder="Tell them what happens next"
                :bubble-menu="true"
                @change="
                  (value: string) => {
                    // Same content written differently is not an edit; see
                    // utils/html_equivalence.ts.
                    if (sameHtml(value, local.success_description)) return;
                    local.success_description = value;
                    saveSetting('success_description', value);
                  }
                "
              />
            </div>
            <p class="text-xs text-ink-gray-5">
              Shown on the success page after a visitor submits.
            </p>
          </div>
        </section>

        <!-- Success Redirect (conditional) -->
        <section v-if="local.success_mode === 'Redirect to External URL'" class="bg-surface-base rounded-6 border border-outline-gray-1 p-5">
          <div class="flex items-center gap-2 mb-5">
            <lucide-external-link class="w-4 h-4 text-ink-gray-6" aria-hidden="true" />
            <h3 class="text-base-semibold text-ink-gray-8">Redirect URL</h3>
          </div>
          <div class="space-y-2">
            <FormControl
              type="text"
              variant="subtle"
              size="sm"
              v-model="local.success_redirect_url"
              placeholder="https://example.com/thank-you"
              @update:modelValue="markEditing('success_redirect_url')"
              @blur="saveSuccessRedirectUrl"
              @keydown.enter="saveSuccessRedirectUrl"
            />
            <p v-if="redirectUrlError" class="text-xs text-ink-red-4">{{ redirectUrlError }}</p>
            <p class="text-xs text-ink-gray-5">Redirect users here after successful submission. Use <code class="px-1 py-0.5 bg-surface-gray-1 rounded-1 text-ink-gray-7">&#123;&#123;submission_id&#125;&#125;</code> for dynamic IDs.</p>
          </div>
        </section>

        <!-- FB-27 notification, FB-28 consent notice, FB-22 languages -->
        <FormExtraSettings />

      </div>
    </div>
  </div>
</template>
