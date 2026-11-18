<script setup lang="ts">
import { onMounted, ref } from "vue";
import { Button, FormControl, createResource } from "frappe-ui";
import { toast } from "vue-sonner";

const enabled = ref(false);
const label = ref("");
const url = ref("");
const canManage = ref(false);
const loading = ref(true);
const saving = ref(false);
const error = ref("");

onMounted(async () => {
  try {
    const resource = createResource({ url: "forms_pro.api.settings.get_watermark_settings" });
    const settings = await resource.fetch();
    enabled.value = Boolean(settings.enabled);
    label.value = settings.label;
    url.value = settings.url;
    canManage.value = Boolean(settings.can_manage);
  } catch {
    error.value = "Could not load global watermark settings.";
  } finally {
    loading.value = false;
  }
});

async function save() {
  saving.value = true;
  error.value = "";
  try {
    const resource = createResource({ url: "forms_pro.api.settings.save_watermark_settings" });
    await resource.submit({ enabled: enabled.value ? 1 : 0, label: label.value, url: url.value });
    toast.success("Global watermark saved for all public forms");
  } catch (exception: any) {
    error.value = exception?.messages?.[0] || exception?.message || "Could not save watermark settings.";
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <section class="bg-surface-base rounded-6 border border-outline-gray-1 p-5">
    <h3 class="text-base-semibold text-ink-gray-8">Global Watermark</h3>
    <p class="text-xs text-ink-gray-5 mt-1 mb-5">Applies to every public form and embed. Changes take effect on the next page load without republishing.</p>
    <div v-if="!loading" class="space-y-4">
      <FormControl type="checkbox" label="Show watermark on all public forms" v-model="enabled" :disabled="!canManage || saving" />
      <template v-if="enabled">
        <FormControl type="text" label="Watermark Label" variant="subtle" size="sm" v-model="label" :disabled="!canManage || saving" placeholder="Built by your company" />
        <FormControl type="text" label="Watermark Link" variant="subtle" size="sm" v-model="url" :disabled="!canManage || saving" placeholder="https://example.com" />
        <p class="text-xs text-ink-gray-5">Leave the link blank for a text-only watermark.</p>
      </template>
      <Button v-if="canManage" variant="subtle" theme="gray" size="sm" :loading="saving" @click="save">Save Global Watermark</Button>
      <p v-else class="text-xs text-ink-gray-5">A System Manager can change these global settings.</p>
    </div>
    <p v-else class="text-xs text-ink-gray-5">Loading settings…</p>
    <p v-if="error" role="alert" class="text-xs text-ink-red-7 mt-2">{{ error }}</p>
  </section>
</template>
