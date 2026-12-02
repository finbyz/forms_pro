import { computed, ref, watch, type Ref, type ComputedRef } from "vue";
import type { FormField } from "@/types/formfield";
import { getVisibleFields } from "@/utils/conditionals";
import { groupFieldsIntoSteps, type FormStep, type GroupFieldsOptions } from "@/utils/form_steps";

export type { FormStep, GroupFieldsOptions };

export function useFormSteps(
  allFields: Ref<FormField[]> | ComputedRef<FormField[]>,
  options?: GroupFieldsOptions,
  formValues?: Ref<Record<string, any>> | ComputedRef<Record<string, any>>
) {
  const currentStepIndex = ref(0);

  const steps = computed<FormStep[]>(() => {
    // Always at least one step, even for a fieldless form - isLastStep must
    // hold on step 0 or the Submit button never renders.
    const list = Array.isArray(allFields.value) ? allFields.value : [];
    const grouped = groupFieldsIntoSteps(list, {
      alwaysIncludeTrailing: true,
      labelFallback: (n) => `Step ${n}`,
      ...options,
    });
    if (!options?.dropEmptySteps || !formValues || grouped.length < 2) return grouped;
    // FB-20: a page hidden by a condition (on its Page Break, or with every
    // field on it hidden) is skipped, and no longer counted as a step. The
    // last visible page gets the Submit button.
    const visible = grouped.filter(
      (step) =>
        step.fields.length === 0 ||
        getVisibleFields(step.fields, formValues.value ?? {}, list).length > 0
    );
    return visible.length ? visible : [grouped[grouped.length - 1]];
  });

  // Hiding a page can shorten the list under the visitor; never point past it.
  watch(
    () => steps.value.length,
    (length) => {
      if (currentStepIndex.value > length - 1) currentStepIndex.value = Math.max(length - 1, 0);
    }
  );

  const isMultiStep = computed(() => steps.value.length > 1);

  const currentStep = computed(
    () => steps.value[currentStepIndex.value] ?? steps.value[0]
  );

  const currentStepFields = computed<FormField[]>(
    () => currentStep.value?.fields ?? []
  );

  const currentStepVisibleFields = computed<FormField[]>(() =>
    getVisibleFields(
      currentStepFields.value,
      formValues?.value ?? {},
      allFields.value
    )
  );

  const isFirstStep = computed(() => currentStepIndex.value === 0);
  const isLastStep = computed(
    () => currentStepIndex.value === steps.value.length - 1
  );

  const totalSteps = computed(() => steps.value.length);
  const stepDirection = ref<"forward" | "backward">("forward");

  function nextStep() {
    if (!isLastStep.value) {
      stepDirection.value = "forward";
      currentStepIndex.value++;
    }
  }

  function prevStep() {
    if (!isFirstStep.value) {
      stepDirection.value = "backward";
      currentStepIndex.value--;
    }
  }

  function goToStep(index: number) {
    if (index >= 0 && index < steps.value.length) {
      stepDirection.value =
        index > currentStepIndex.value ? "forward" : "backward";
      currentStepIndex.value = index;
    }
  }

  return {
    steps,
    currentStepIndex,
    currentStep,
    currentStepFields,
    currentStepVisibleFields,
    isMultiStep,
    isFirstStep,
    isLastStep,
    totalSteps,
    stepDirection,
    nextStep,
    prevStep,
    goToStep,
  };
}
