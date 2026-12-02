<script setup lang="ts">
import { ref, watch, computed } from "vue";
import { Button, FormControl, Tooltip, Badge, createResource } from "frappe-ui";
import { useEditForm } from "@/stores/editForm";
import { ensureFontLoaded, applyTheme } from "@/utils/formTheme";
import FieldRenderer from "@/components/builder/FieldRenderer.vue";
import { useGroupedRows } from "@/composables/useGroupedRows";
import { groupFieldsIntoSteps } from "@/utils/form_steps";
import type { FormField } from "@/types/formfield";
import { toast } from "vue-sonner";
import { PaintBucket, Ruler, Type } from "@lucide/vue";


const editFormStore = useEditForm();
const previewDevice = ref<"desktop" | "tablet" | "mobile">("desktop");

/**
 * Preview shows the first step only, the same slice a visitor lands on.
 * Steps are grouped the way the public form groups them: a leading Page Break
 * only names the first step, so cutting at the first Page Break left a named
 * first step with nothing to preview. Hidden fields are not shown to visitors.
 */
const previewFields = computed<FormField[]>(() => {
  const all = (editFormStore.fields ?? []) as FormField[];
  const first = groupFieldsIntoSteps(all, { dropEmptySteps: true })[0]?.fields ?? [];
  return first.filter((f) => !f.hidden);
});

/** The description is saved as rich text; show it as text, not as markup. */
const previewDescription = computed(() => {
  const html = String(editFormStore.formData?.description ?? "");
  const body = new DOMParser().parseFromString(html, "text/html").body;
  body.querySelectorAll("p, div, br, li, h1, h2, h3").forEach((node) => node.append(" "));
  const text = body.textContent?.replace(/\s+/g, " ").trim();
  return text || "Write a description for your form";
});

const previewRows = useGroupedRows(previewFields);

const previewRef = ref<HTMLElement | null>(null);

/** Fields are read-only here, but the renderer still expects a model value. */
const previewValues = computed<Record<string, unknown>>(() =>
  Object.fromEntries(previewFields.value.map((f) => [f.fieldname, undefined]))
);

interface ThemeTokens {
  font_family: string;
  font_size: string;
  text_color: string;
  muted_text_color: string;
  background_color: string;
  primary_color: string;
  primary_hover_color: string;
  input_border_color: string;
  input_focus_color: string;
  input_radius: string;
  button_radius: string;
  card_radius: string;
  form_max_width: string;
  field_gap: string;
}

const defaults: ThemeTokens = {
  font_family: "Inter",
  font_size: "16px",
  text_color: "#111827",
  muted_text_color: "#6B7280",
  background_color: "#FFFFFF",
  primary_color: "#1D4ED8",
  primary_hover_color: "#1E40AF",
  input_border_color: "#D1D5DB",
  input_focus_color: "#2563EB",
  input_radius: "8px",
  button_radius: "8px",
  card_radius: "12px",
  form_max_width: "720px",
  field_gap: "16px",
};

const tokens = ref<ThemeTokens>({ ...defaults });

/**
 * Apply the tokens to the preview exactly the way the live form applies them,
 * so what you see here is what visitors get. Hand-styling the preview is how
 * it drifted out of step with the published form in the first place.
 */
watch(
  [previewRef, tokens],
  () => applyTheme(previewRef.value, { ...tokens.value }),
  { deep: true, immediate: true }
);

watch(() => editFormStore.formData, (data) => {
  if (data?.theme_overrides_json) {
    try {
      tokens.value = { ...defaults, ...JSON.parse(data.theme_overrides_json) };
    } catch {
      tokens.value = { ...defaults };
    }
  }
}, { immediate: true });

watch(tokens, () => {
  // A font only changes the preview once its stylesheet is fetched; without
  // this the browser silently falls back and nothing looks different.
  ensureFontLoaded(tokens.value.font_family);

  if (editFormStore.formResource?.doc) {
    editFormStore.formResource.doc.theme_overrides_json = JSON.stringify(tokens.value);
    editFormStore.triggerAutosave();
  }
}, { deep: true });

const sections = [
  {
    label: "Typography",
    icon: Type,
    fields: [
      { key: "font_family" as const, label: "Font Family", type: "select", options: ["Inter", "Roboto", "Open Sans", "Poppins", "Montserrat", "Nunito", "Source Sans Pro"] },
      { key: "font_size" as const, label: "Font Size", type: "select", options: ["14px", "15px", "16px", "17px", "18px", "20px"] },
    ],
  },
  {
    label: "Colors",
    icon: PaintBucket,
    fields: [
      { key: "text_color" as const, label: "Text", type: "color" },
      { key: "muted_text_color" as const, label: "Muted Text", type: "color" },
      { key: "background_color" as const, label: "Background", type: "color" },
      { key: "primary_color" as const, label: "Primary", type: "color" },
      { key: "primary_hover_color" as const, label: "Primary Hover", type: "color" },
      { key: "input_border_color" as const, label: "Input Border", type: "color" },
      { key: "input_focus_color" as const, label: "Input Focus", type: "color" },
    ],
  },
  {
    label: "Shape & Spacing",
    icon: Ruler,
    fields: [
      { key: "input_radius" as const, label: "Input Radius", type: "select", options: ["4px", "6px", "8px", "10px", "12px", "16px", "24px", "9999px"] },
      { key: "button_radius" as const, label: "Button Radius", type: "select", options: ["4px", "6px", "8px", "10px", "12px", "16px", "24px", "9999px"] },
      { key: "card_radius" as const, label: "Card Radius", type: "select", options: ["8px", "10px", "12px", "16px", "20px", "24px"] },
      { key: "form_max_width" as const, label: "Max Width", type: "select", options: ["640px", "720px", "800px", "960px", "1024px", "1200px"] },
      { key: "field_gap" as const, label: "Field Gap", type: "select", options: ["8px", "12px", "16px", "20px", "24px", "32px"] },
    ],
  },
];

function resetTheme() {
  tokens.value = { ...defaults };
}

/**
 * FB-21: themes are FP Form Theme records shared by everyone who builds
 * forms (they used to live in one browser's localStorage). Applying one is a
 * single click; the theme marked "default" is applied to every new form.
 */
type SavedTheme = { name: string; theme_name: string; theme_json?: string; is_default?: number };
const savedThemes = ref<SavedTheme[]>([]);
const themesResource = createResource({
  url: "forms_pro.api.v1.builder.themes.list_themes",
  auto: true,
  onSuccess: (data: SavedTheme[]) => (savedThemes.value = (data || []).filter((t) => t.theme_json)),
  onError: () => (savedThemes.value = []),
});

async function saveTheme() {
  const name = window.prompt("Theme name", editFormStore.formData?.title ? `${editFormStore.formData.title} theme` : "");
  if (!name || !name.trim()) return;
  const exists = savedThemes.value.some((t) => t.name === name.trim());
  if (exists && !window.confirm(`Replace the saved theme "${name.trim()}"?`)) return;
  try {
    await createResource({
      url: "forms_pro.api.v1.builder.themes.save_theme",
      method: "POST",
      params: { theme_name: name.trim(), theme_json: JSON.stringify(tokens.value) },
    }).submit();
    toast.success("Theme saved for all forms");
    themesResource.reload();
  } catch (e: any) {
    toast.error(e?.messages?.[0] || "Could not save the theme");
  }
}

function loadTheme(theme: SavedTheme) {
  try {
    tokens.value = { ...defaults, ...JSON.parse(theme.theme_json || "{}") };
    if (editFormStore.formResource?.doc) editFormStore.formResource.doc.theme = theme.name;
    toast.success(`Theme "${theme.theme_name || theme.name}" applied`);
  } catch {
    toast.error("This theme cannot be read");
  }
}

async function deleteTheme(theme: SavedTheme) {
  if (!window.confirm(`Delete the theme "${theme.theme_name || theme.name}" for everyone?`)) return;
  try {
    await createResource({
      url: "forms_pro.api.v1.builder.themes.delete_theme",
      method: "POST",
      params: { theme_name: theme.name },
    }).submit();
    themesResource.reload();
  } catch (e: any) {
    toast.error(e?.messages?.[0] || "Could not delete the theme");
  }
}

async function toggleDefault(theme: SavedTheme) {
  try {
    await createResource({
      url: "forms_pro.api.v1.builder.themes.set_default_theme",
      method: "POST",
      params: { theme_name: theme.is_default ? null : theme.name },
    }).submit();
    toast.success(theme.is_default ? "No default theme for new forms" : `New forms will use "${theme.theme_name || theme.name}"`);
    themesResource.reload();
  } catch (e: any) {
    toast.error(e?.messages?.[0] || "Could not change the default theme");
  }
}

const fileInput = ref<HTMLInputElement | null>(null);

// Contrast ratio calculation (WCAG)
function getLuminance(hex: string): number {
  const rgb = hexToRgb(hex);
  if (!rgb) return 0;
  const [r, g, b] = [rgb.r, rgb.g, rgb.b].map(v => {
    v /= 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function hexToRgb(hex: string): { r: number; g: number; b: number } | null {
  const m = hex.replace("#", "").match(hex.length === 4 ? /([0-9a-f])/gi : /([0-9a-f]{2})/gi);
  if (!m) return null;
  return {
    r: parseInt(m[0] + (m[0].length === 1 ? m[0] : ""), 16),
    g: parseInt(m[1] + (m[1].length === 1 ? m[1] : ""), 16),
    b: parseInt(m[2] + (m[2].length === 1 ? m[2] : ""), 16),
  };
}

function getContrastRatio(color1: string, color2: string): number {
  const l1 = getLuminance(color1);
  const l2 = getLuminance(color2);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

const contrastWarnings = computed(() => {
  const warnings: { label: string; ratio: number; level: "AA" | "AAA" | "fail" }[] = [];
  const bg = tokens.value.background_color;
  const text = tokens.value.text_color;
  const muted = tokens.value.muted_text_color;
  const primary = tokens.value.primary_color;
  
  const textRatio = getContrastRatio(text, bg);
  const mutedRatio = getContrastRatio(muted, bg);
  const primaryRatio = getContrastRatio(primary, bg);
  
  const check = (label: string, ratio: number) => {
    let level: "AA" | "AAA" | "fail" = "fail";
    if (ratio >= 7) level = "AAA";
    else if (ratio >= 4.5) level = "AA";
    warnings.push({ label, ratio: Math.round(ratio * 10) / 10, level });
  };
  
  check("Text on Background", textRatio);
  check("Muted Text on Background", mutedRatio);
  check("Primary on Background", primaryRatio);
  check("Primary on White", getContrastRatio(primary, "#FFFFFF"));
  
  return warnings;
});

function exportTheme() {
  const theme = {
    name: "Custom Theme",
    tokens: tokens.value,
    exported_at: new Date().toISOString(),
  };
  const blob = new Blob([JSON.stringify(theme, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "forms-pro-theme.json";
  a.click();
  URL.revokeObjectURL(url);
}

function importTheme(file: File) {
  const reader = new FileReader();
  reader.onload = (e) => {
    try {
      const theme = JSON.parse(e.target?.result as string);
      if (theme.tokens) {
        tokens.value = { ...defaults, ...theme.tokens };
        toast.success("Theme imported");
      }
    } catch {
      toast.error("Invalid theme file");
    }
  };
  reader.readAsText(file);
}
</script>

<template>
  <div class="flex h-full overflow-hidden bg-gray-50">
    <!-- Left: Settings -->
    <div class="w-72 border-r bg-white p-4 overflow-y-auto flex flex-col gap-6">
      <div class="flex items-center justify-between">
        <div>
          <h2 class="text-base font-semibold text-gray-800">Theme</h2>
          <p class="text-xs text-gray-500">Customize form appearance</p>
        </div>
        <div class="flex gap-1">
          <Tooltip text="Save Theme" placement="bottom">
            <Button variant="ghost" size="sm" @click="saveTheme"><lucide-save class="w-3 h-3" aria-hidden="true" /></Button>
          </Tooltip>
          <Tooltip text="Export Theme" placement="bottom">
            <Button variant="ghost" size="sm" @click="exportTheme"><lucide-download class="w-3 h-3" aria-hidden="true" /></Button>
          </Tooltip>
          <Tooltip text="Import Theme" placement="bottom">
            <Button variant="ghost" size="sm" @click="fileInput?.click()"><lucide-upload class="w-3 h-3" aria-hidden="true" /></Button>
          </Tooltip>
          <Tooltip text="Reset to Defaults" placement="bottom">
            <Button variant="ghost" size="sm" @click="resetTheme"><lucide-rotate-ccw class="w-3 h-3" aria-hidden="true" /></Button>
          </Tooltip>
          <input
            ref="fileInput"
            type="file"
            accept=".json"
            class="hidden"
            @change="(e: any) => e.target.files?.[0] && importTheme(e.target.files[0])"
          />
        </div>
      </div>

      <!-- Saved Themes (FB-21: shared, stored in FP Form Theme) -->
      <div class="flex flex-col gap-2 p-3 bg-gray-50 rounded-lg" data-testid="saved-themes">
        <span class="text-xs font-semibold text-gray-500 uppercase">Saved Themes</span>
        <p v-if="!savedThemes.length" class="text-xs text-gray-500">
          No saved themes yet. Save this one to apply it to other forms in one click.
        </p>
        <div
          v-for="theme in savedThemes"
          :key="theme.name"
          class="flex items-center justify-between gap-1 text-xs bg-white rounded border px-2 py-1"
        >
          <button class="flex-1 text-left truncate hover:underline" :title="`Apply ${theme.theme_name || theme.name}`" @click="loadTheme(theme)">
            {{ theme.theme_name || theme.name }}
          </button>
          <button
            class="px-1"
            :class="theme.is_default ? 'text-amber-600' : 'text-gray-400 hover:text-gray-700'"
            :title="theme.is_default ? 'Default for new forms (click to clear)' : 'Use for new forms'"
            @click="toggleDefault(theme)"
          >★</button>
          <button class="text-red-500 hover:text-red-700 px-1" title="Delete theme" @click="deleteTheme(theme)">×</button>
        </div>
      </div>

      <!-- Contrast Warnings -->
      <div v-if="contrastWarnings.some(w => w.level === 'fail')" class="p-3 bg-red-50 border border-red-200 rounded-lg">
        <div class="flex items-center gap-2 text-xs text-red-700 mb-2">
          <lucide-alert-triangle class="w-4 h-4" aria-hidden="true" />
          <span class="font-medium">Contrast Issues</span>
        </div>
        <div class="flex flex-col gap-1 text-xs">
          <div v-for="w in contrastWarnings" :key="w.label" class="flex justify-between">
            <span class="text-gray-600">{{ w.label }}</span>
            <Badge :variant="w.level === 'fail' ? 'solid' : 'subtle'" :theme="w.level === 'AAA' ? 'green' : w.level === 'AA' ? 'blue' : 'red'" :label="w.ratio + ':1'" />
          </div>
          <p class="text-xs text-red-600 mt-1">WCAG AA requires 4.5:1 for text, 3:1 for large text</p>
        </div>
      </div>

      <!-- Theme Settings -->
      <div v-for="section in sections" :key="section.label" class="flex flex-col gap-3">
        <div class="flex items-center gap-2 pt-2 border-t">
          <component :is="section.icon" class="w-4 h-4 text-gray-400" aria-hidden="true" />
          <span class="text-xs font-semibold text-gray-500 uppercase">{{ section.label }}</span>
        </div>
        <div v-for="field in section.fields" :key="field.key" class="flex items-center gap-2">
          <label class="text-xs text-gray-500 w-28 shrink-0">{{ field.label }}</label>
          <div v-if="field.type === 'color'" class="flex items-center gap-2">
            <input
              type="color"
              :value="tokens[field.key]"
              @input="(e: any) => tokens[field.key] = e.target.value"
              class="w-8 h-8 rounded border border-gray-200 cursor-pointer p-0 overflow-hidden"
            />
          </div>
          <FormControl
            v-else
            type="select"
            variant="outline"
            size="sm"
            :options="field.options"
            v-model="tokens[field.key]"
          />
        </div>
      </div>
    </div>

    <!-- Right: Live preview -->
    <div class="flex-1 bg-gray-50 flex flex-col relative overflow-hidden">
      <!-- Top header for live preview -->
      <div class="h-14 border-b bg-white flex items-center justify-between px-6 shrink-0">
        <div class="flex items-center gap-2 text-sm text-gray-500 font-medium">
          <lucide-eye class="w-4 h-4" aria-hidden="true" />
          Live Preview
        </div>
        <div class="flex items-center gap-1">
          <Button :variant="previewDevice === 'desktop' ? 'solid' : 'ghost'" :theme="previewDevice === 'desktop' ? 'gray' : ''" size="sm" icon="monitor" @click="previewDevice = 'desktop'" />
          <Button :variant="previewDevice === 'tablet' ? 'solid' : 'ghost'" :theme="previewDevice === 'tablet' ? 'gray' : ''" size="sm" icon="tablet" @click="previewDevice = 'tablet'" />
          <Button :variant="previewDevice === 'mobile' ? 'solid' : 'ghost'" :theme="previewDevice === 'mobile' ? 'gray' : ''" size="sm" icon="smartphone" @click="previewDevice = 'mobile'" />
        </div>
      </div>
      
      <div class="flex-1 p-6 overflow-auto flex justify-center bg-gray-50 transition-all duration-300">
      <div
        ref="previewRef"
        class="w-full rounded-lg border shadow-sm p-6 transition-all duration-300"
        :style="{
          maxWidth: previewDevice === 'desktop' ? tokens.form_max_width : previewDevice === 'tablet' ? '768px' : '375px',
          backgroundColor: tokens.background_color,
          fontFamily: tokens.font_family,
          fontSize: tokens.font_size,
          color: tokens.text_color,
          gap: tokens.field_gap,
        }"
      >
        <h1 class="text-3xl font-bold mb-2">{{ editFormStore.formData?.title || 'Untitled Form' }}</h1>
        <p class="mb-6" :style="{ color: tokens.muted_text_color }">{{ previewDescription }}</p>

        <!--
          The real field renderer, not a mock-up. The preview previously drew
          its own <input> for everything except Select, so Switch, Rating,
          Check, Date and even section headings all showed up as empty text
          boxes that looked nothing like the published form.
        -->
        <div class="flex flex-col" :style="{ gap: tokens.field_gap }">
          <template v-for="(row, rIdx) in previewRows" :key="`r-${rIdx}`">
            <div class="flex flex-col md:flex-row gap-4">
              <div
                v-for="(col, cIdx) in row"
                :key="`c-${cIdx}`"
                class="flex flex-col gap-4 flex-1 min-w-0"
              >
                <FieldRenderer
                  v-for="field in col"
                  :key="field.fieldname"
                  :field="field"
                  :in-edit-mode="false"
                  :disabled="true"
                  :model-value="previewValues[field.fieldname]"
                />
              </div>
            </div>
          </template>
          <p v-if="!previewRows.length" class="text-sm" :style="{ color: tokens.muted_text_color }">
            Add fields on the Build tab to see them here.
          </p>
        </div>

        <!-- Sample button -->
        <button
          class="px-4 py-2 text-white text-sm font-medium mt-4 transition-colors"
          :style="{
            backgroundColor: tokens.primary_color,
            borderRadius: tokens.button_radius,
          }"
          @mouseenter="(e: any) => e.target.style.backgroundColor = tokens.primary_hover_color"
          @mouseleave="(e: any) => e.target.style.backgroundColor = tokens.primary_color"
        >
          Submit
        </button>

        <!-- Sample card -->
        <div
          class="mt-4 p-4 border text-sm"
          :style="{
            borderRadius: tokens.card_radius,
            borderColor: tokens.input_border_color,
            color: tokens.muted_text_color,
          }"
        >
          Sample card with {{ tokens.card_radius }} radius
        </div>

        <!-- Contrast ratios display -->
        <div class="mt-4 pt-4 border-t text-xs" :style="{ borderColor: tokens.input_border_color }">
          <div class="font-medium mb-2" :style="{ color: tokens.text_color }">Contrast Ratios</div>
          <div class="grid grid-cols-2 gap-2 text-xs">
            <div v-for="w in contrastWarnings" :key="w.label" class="flex justify-between">
              <span :style="{ color: tokens.muted_text_color }">{{ w.label }}</span>
              <span class="font-medium" :style="{ color: w.level === 'fail' ? '#ef4444' : w.level === 'AAA' ? '#16a34a' : '#2563eb' }">{{ w.ratio }}:1</span>
            </div>
          </div>
        </div>
      </div>
      </div>
    </div>
  </div>
</template>
