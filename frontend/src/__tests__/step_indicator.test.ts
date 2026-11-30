// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { computed, createApp, defineComponent, h, nextTick, reactive, ref } from "vue";
import { createPinia, setActivePinia } from "pinia";

vi.mock("@/config/fieldTypes", () => ({ getFieldTypeDef: () => undefined }));

import StepIndicator from "@/components/submission/StepIndicator.vue";
import FormHeader from "@/components/submission/FormHeader.vue";
import { useFormSteps } from "@/composables/useFormSteps";
import { useSubmissionForm } from "@/stores/submissionForm";
import { getVisibleFields } from "@/utils/conditionals";
import { groupFieldsIntoSteps } from "@/utils/form_steps";
import type { FormField } from "@/types/formfield";

const makeField = (fieldname: string, extra: Partial<FormField> = {}): FormField =>
  ({
    fieldname,
    label: fieldname,
    fieldtype: "Data",
    ...extra,
  } as FormField);

const makeStep = (fieldname: string, label = fieldname): FormField =>
  ({
    fieldname,
    label,
    fieldtype: "Page Break",
  } as FormField);

const showWhen = (trigger: string, value: string, target: string) =>
  JSON.stringify({
    conditions: [{ fieldname: trigger, operator: "Is", value }],
    action: "Show Field",
    target_field: target,
  });

afterEach(() => {
  document.body.innerHTML = "";
});

describe("FB-02: step indicator counts only visible fields", () => {
  it("excludes static hidden fields in StepIndicator (7 fields, 6 visible)", async () => {
    const allFields: FormField[] = [
      makeStep("section_1", "Contact"),
      makeField("f1"),
      makeField("f2"),
      makeField("f3"),
      makeField("f4"),
      makeField("f5"),
      makeField("f6"),
      makeField("hidden_lang", { hidden: true }),
      makeStep("section_2", "Details"),
      makeField("d1"),
      makeField("d2", { hidden: 1 as unknown as boolean }),
      makeStep("section_3", "Hidden Only"),
      makeField("only_hidden", { hidden: true }),
    ];
    const steps = groupFieldsIntoSteps(allFields);

    const container = document.createElement("div");
    document.body.appendChild(container);
    const app = createApp(StepIndicator, {
      steps,
      currentIndex: 0,
      values: {},
      allFields,
    });
    app.mount(container);
    await nextTick();

    const nodes = [...container.querySelectorAll('[data-step-component="step-node"]')];
    expect(nodes).toHaveLength(3);
    expect(nodes[0].textContent).toContain("6");
    expect(nodes[0].textContent).toContain("fields");
    expect(nodes[0].textContent).not.toContain("7");

    expect(nodes[1].textContent).toContain("1 field");
    expect(nodes[1].textContent).not.toContain("1 fields");

    expect(nodes[2].textContent).toContain("0 fields");

    app.unmount();
  });

  it("updates step counts reactively when conditional fields appear or hide across steps", async () => {
    const allFields: FormField[] = [
      makeStep("section_1", "Basics"),
      makeField("has_extra", {
        fieldtype: "Switch" as any,
        conditional_logic: showWhen("has_extra", "1", "section_2"),
      }),
      makeStep("section_2", "Extra"),
      makeField("extra_a"),
      makeField("extra_b"),
    ];
    const steps = groupFieldsIntoSteps(allFields);
    const values = reactive<Record<string, any>>({ has_extra: 0 });

    const Wrapper = defineComponent({
      setup() {
        return () =>
          h(StepIndicator, {
            steps,
            currentIndex: 0,
            values,
            allFields,
          });
      },
    });

    const container = document.createElement("div");
    document.body.appendChild(container);
    const app = createApp(Wrapper);
    app.mount(container);
    await nextTick();

    let nodes = [...container.querySelectorAll('[data-step-component="step-node"]')];
    expect(nodes[0].textContent).toContain("1 field");
    expect(nodes[1].textContent).toContain("0 fields");

    values.has_extra = 1;
    await nextTick();

    nodes = [...container.querySelectorAll('[data-step-component="step-node"]')];
    expect(nodes[1].textContent).toContain("2 fields");

    app.unmount();
  });

  it("supports getVisibleFields with an explicit allFields context for cross-step rules", () => {
    const allFields: FormField[] = [
      makeStep("section_1"),
      makeField("trigger", {
        conditional_logic: showWhen("trigger", "yes", "target_on_step_2"),
      }),
      makeStep("section_2"),
      makeField("always_shown"),
      makeField("target_on_step_2"),
      makeField("static_hidden", { hidden: true }),
    ];
    const steps = groupFieldsIntoSteps(allFields);

    expect(
      getVisibleFields(steps[1].fields, { trigger: "no" }, allFields).map((f) => f.fieldname)
    ).toEqual(["always_shown"]);

    expect(
      getVisibleFields(steps[1].fields, { trigger: "yes" }, allFields).map((f) => f.fieldname)
    ).toEqual(["always_shown", "target_on_step_2"]);
  });

  it("exposes currentStepVisibleFields from useFormSteps", () => {
    const allFields = computed<FormField[]>(() => [
      makeStep("section_1"),
      makeField("f1"),
      makeField("f2", { hidden: true }),
      makeStep("section_2"),
      makeField("f3"),
      makeField("f4", { hidden: true }),
      makeField("f5", {
        conditional_logic: showWhen("f1", "show", "f5"),
      }),
    ]);
    const values = ref<Record<string, any>>({ f1: "" });

    const { currentStepFields, currentStepVisibleFields, nextStep } = useFormSteps(
      allFields,
      { dropEmptySteps: true },
      values
    );

    expect(currentStepFields.value).toHaveLength(2);
    expect(currentStepVisibleFields.value.map((f) => f.fieldname)).toEqual(["f1"]);

    nextStep();
    expect(currentStepFields.value).toHaveLength(3);
    expect(currentStepVisibleFields.value.map((f) => f.fieldname)).toEqual(["f3"]);

    values.value.f1 = "show";
    expect(currentStepVisibleFields.value.map((f) => f.fieldname)).toEqual(["f3", "f5"]);
  });

  it("matches Step 2+ FormHeader field count pill to visible fields", async () => {
    setActivePinia(createPinia());
    const store = useSubmissionForm();
    const fields: FormField[] = [
      makeStep("section_1", "Step 1"),
      makeField("name"),
      makeStep("section_2", "Step 2"),
      makeField("v1"),
      makeField("v2"),
      makeField("v3"),
      makeField("v4"),
      makeField("v5"),
      makeField("v6"),
      makeField("hidden_meta", { hidden: true }),
    ];
    store.formResource = {
      loading: false,
      data: {
        name: "TEST-FORM",
        title: "Test Form",
        fields,
      },
    };
    store.fields = { name: "Alice" };
    store.goToStep(1);

    const container = document.createElement("div");
    document.body.appendChild(container);
    const app = createApp(FormHeader);
    app.mount(container);
    await nextTick();

    expect(container.textContent).toContain("6");
    expect(container.textContent).toContain("fields");
    expect(container.textContent).not.toContain("7");

    app.unmount();
  });
});
