<script setup lang="ts">
import { onMounted, ref } from "vue";
import { Button, FormControl, createResource } from "frappe-ui";
import { toast } from "vue-sonner";

// FB-03: which websites may embed a public form in an iframe. Stored on the
// Forms Pro Settings singleton (allowed_embed_origins) and enforced server-side
// as a Content-Security-Policy frame-ancestors header (services/form_settings.py).
// This UI only replaces editing that field's raw text by hand; the validation
// and enforcement are unchanged.
const origins = ref<string[]>([]);
const newOrigin = ref("");
const canManage = ref(false);
const loading = ref(true);
const saving = ref(false);
const error = ref("");

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const resource = createResource({ url: "forms_pro.api.settings.get_allowed_embed_origins" });
    const settings = await resource.fetch();
    origins.value = settings.origins || [];
    canManage.value = Boolean(settings.can_manage);
  } catch {
    error.value = "Could not load the allowed embed origins.";
  } finally {
    loading.value = false;
  }
}

onMounted(load);

async function save(next: string[]) {
  saving.value = true;
  error.value = "";
  try {
    const resource = createResource({ url: "forms_pro.api.settings.save_allowed_embed_origins" });
    const settings = await resource.submit({ origins: next });
    origins.value = settings.origins || [];
    toast.success("Allowed embed origins saved");
  } catch (exception: any) {
    // The server re-validates every entry (parse_embed_origins); show its message
    // and leave the list as it was before this attempt.
    error.value = exception?.messages?.[0] || exception?.message || "Could not save the embed origins.";
  } finally {
    saving.value = false;
  }
}

function addOrigin() {
  const value = newOrigin.value.trim();
  if (!value) return;
  if (origins.value.includes(value)) {
    error.value = "That origin is already in the list.";
    return;
  }
  save([...origins.value, value]).then(() => {
    if (!error.value) newOrigin.value = "";
  });
}

function removeOrigin(origin: string) {
  save(origins.value.filter((o) => o !== origin));
}
</script>

<template>
  <section class="bg-surface-base border border-outline-gray-1 rounded-8 p-5 flex flex-col gap-4">
    <div>
      <h3 class="text-base font-semibold text-ink-gray-9">Allowed Embed Origins</h3>
      <p class="text-xs text-ink-gray-5 mt-0.5">
        Websites that may embed this (and every other) public form in an iframe. Leave empty to
        allow any website. Applies to every form; changes take effect on the next page load.
      </p>
    </div>
    <div v-if="!loading" class="space-y-4">
      <ul v-if="origins.length" class="space-y-2" data-testid="embed-origins-list">
        <li
          v-for="origin in origins"
          :key="origin"
          class="flex items-center justify-between gap-2 rounded-4 border border-outline-gray-1 px-3 py-2"
        >
          <span class="text-sm text-ink-gray-8 truncate">{{ origin }}</span>
          <Button
            v-if="canManage"
            variant="ghost"
            theme="gray"
            size="sm"
            :disabled="saving"
            aria-label="Remove origin"
            @click="removeOrigin(origin)"
          >
            Remove
          </Button>
        </li>
      </ul>
      <p v-else class="text-xs text-ink-gray-5">No origins set: any website may embed a public form.</p>

      <div v-if="canManage" class="flex items-start gap-2">
        <FormControl
          type="text"
          variant="subtle"
          size="sm"
          class="flex-1"
          placeholder="megasol.ch or https://megasol.ch"
          v-model="newOrigin"
          :disabled="saving"
          @keydown.enter.prevent="addOrigin"
        />
        <Button variant="subtle" theme="gray" size="sm" :loading="saving" @click="addOrigin">Add</Button>
      </div>
      <p v-else class="text-xs text-ink-gray-5">A System Manager can change these global settings.</p>
    </div>
    <p v-else class="text-xs text-ink-gray-5">Loading settings…</p>
    <p v-if="error" role="alert" class="text-xs text-ink-red-7 mt-2">{{ error }}</p>
  </section>
</template>
