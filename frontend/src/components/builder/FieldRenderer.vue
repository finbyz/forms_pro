<script setup lang="ts">
import { computed } from "vue";
import RenderField from "../RenderField.vue";
import FieldLabel from "./FieldLabel.vue";
import Heading from "@/components/fields/Heading.vue";
import Paragraph from "@/components/fields/Paragraph.vue";
import HelpText from "./HelpText.vue";
import PageBreak from "@/components/fields/PageBreak.vue";
import Table from "@/components/fields/Table.vue";
import { useFieldOptions } from "@/utils/selectOptions";
import { getFieldTypeDef, Fieldtype } from "@/config/fieldTypes";

const props = defineProps({
    field: {
        type: Object,
        required: true,
    },
    inEditMode: {
        type: Boolean,
        required: true,
    },
    disabled: {
        type: Boolean,
        required: false,
        default: false,
    },
    /** FB-19: the validation message for this field, shown right under it. */
    error: {
        type: String,
        required: false,
        default: "",
    },
});

const emit = defineEmits(["update:field"]);
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const modelValue = defineModel<any>();

const fieldData = computed({
    get() {
        return props.field;
    },
    set(value) {
        emit("update:field", value);
    },
});

const layout = computed(
    () => getFieldTypeDef(fieldData.value.fieldtype as Fieldtype)?.layout ?? "default"
);

const builderExtrasComponent = computed(
    () => getFieldTypeDef(fieldData.value.fieldtype as Fieldtype)?.builderExtras ?? null
);

const { options: selectOptions } = useFieldOptions(fieldData);

/**
 * A read-only field is displayed but never editable by the visitor -- it
 * mirrors a DocType column they are not allowed to set (Supplier's Mobile and
 * Email, for instance, are fetched from the primary contact). In the builder
 * the control is already inert, so this only matters on the live form.
 */
const isDisabled = computed(() => props.disabled || !!fieldData.value.read_only);
</script>

<template>
    <div class="w-full flex flex-col gap-2">
        <!-- inline: Switch / Checkbox - input precedes label -->
        <div v-if="layout === 'inline'" class="w-full flex gap-2 my-2">
            <RenderField
                v-model="modelValue"
                :field="fieldData"
                :class="{ 'pointer-events-none mt-1': inEditMode }"
                :disabled="isDisabled"
            />
            <div class="flex flex-col gap-1 w-full">
                <FieldLabel
                    :field="fieldData"
                    :in-edit-mode="inEditMode"
                    @update:label="fieldData.label = $event"
                />
                <HelpText :field="fieldData" />
            </div>
        </div>

        <!-- description-first: label → description → input (Text Editor, Multiselect) -->
        <div v-else-if="layout === 'description-first'" class="flex flex-col gap-1">
            <FieldLabel
                :field="fieldData"
                :in-edit-mode="inEditMode"
                @update:label="fieldData.label = $event"
            />
            <HelpText :field="fieldData" />
            <RenderField
                v-model="modelValue"
                :field="fieldData"
                :in-edit-mode="inEditMode"
                :class="{ 'pointer-events-none': inEditMode }"
                :disabled="isDisabled"
            />
        </div>

        <!-- page-break: horizontal separator with step label -->
        <div v-else-if="layout === 'page-break'" class="w-full py-1">
            <PageBreak
                :field="fieldData"
                :in-edit-mode="inEditMode"
                @update:label="fieldData.label = $event"
            />
        </div>

        <!-- paragraph: explanation text block (FB-15) -->
        <div v-else-if="layout === 'paragraph'" class="w-full">
            <Paragraph
                :field="fieldData"
                :in-edit-mode="inEditMode"
                @update:description="fieldData.description = $event"
            />
        </div>

        <!-- consent: checkbox with a linked label (FB-18); the label is the text -->
        <div v-else-if="layout === 'consent'" class="w-full flex flex-col gap-2 my-1">
            <div
                v-if="inEditMode"
                class="flex items-center gap-2 border-b border-dashed border-outline-gray-2 pb-1.5"
            >
                <input
                    type="text"
                    placeholder="I agree to the {link}"
                    :value="fieldData.label"
                    aria-label="Consent text"
                    class="bg-transparent border-none outline-none text-sm text-ink-gray-7 focus:ring-0 w-full px-0 py-0.5"
                    @input="fieldData.label = ($event.target as HTMLInputElement).value"
                />
                <span class="shrink-0 rounded bg-surface-gray-2 px-1.5 py-0.5 text-[11px] font-mono text-ink-gray-5">
                    {link}
                </span>
            </div>
            <RenderField
                v-model="modelValue"
                :field="fieldData"
                :in-edit-mode="inEditMode"
                :has-error="Boolean(error) && !inEditMode"
                :class="{ 'pointer-events-none': inEditMode }"
                :disabled="isDisabled"
            />
            <HelpText :field="fieldData" />
        </div>

        <!-- heading: renders field label as h1/h2/h3; no input -->
        <div v-else-if="layout === 'heading'" class="w-full py-1">
            <Heading
                :field="fieldData"
                :in-edit-mode="inEditMode"
                @update:label="fieldData.label = $event"
            />
        </div>

        <!-- custom: Attach and Table each need their own binding/widget -->
        <div v-else-if="layout === 'custom' && fieldData.fieldtype === 'Attach'">
            <FieldLabel
                :field="fieldData"
                :in-edit-mode="inEditMode"
                @update:label="fieldData.label = $event"
            />
            <RenderField
                v-model="modelValue"
                :field="fieldData"
                :class="{ 'pointer-events-none': inEditMode }"
                :disabled="isDisabled"
            />
            <HelpText :field="fieldData" />
        </div>

        <div v-else-if="layout === 'custom'" class="w-full space-y-4">
            <FieldLabel
                :field="fieldData"
                :in-edit-mode="inEditMode"
                @update:label="fieldData.label = $event"
            />
            <HelpText :field="fieldData" />
            <Table v-model="modelValue" :in-edit-mode="inEditMode" :doctype="fieldData.options" />
        </div>

        <!-- default: label → input → description -->
        <div v-else class="w-full flex flex-col gap-2">
            <FieldLabel
                :field="fieldData"
                :in-edit-mode="inEditMode"
                @update:label="fieldData.label = $event"
            />
            <RenderField
                v-model="modelValue"
                :field="fieldData"
                :class="{ 'pointer-events-none': inEditMode }"
                :disabled="isDisabled"
                :options="selectOptions"
            />
            <HelpText :field="fieldData" />
        </div>

        <p
            v-if="error && !inEditMode"
            class="fp-field-error text-sm text-red-600 -mt-1"
            role="alert"
            :data-field-error="fieldData.fieldname"
        >
            {{ error }}
        </p>

        <component
            v-if="inEditMode && builderExtrasComponent"
            :is="builderExtrasComponent"
            :field="fieldData"
            @update:field="fieldData = $event"
        />
    </div>
</template>
