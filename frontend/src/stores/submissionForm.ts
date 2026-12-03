import { createResource } from "frappe-ui";
import { toast } from "vue-sonner";
import { getRecaptchaToken, warmRecaptcha } from "@/utils/recaptcha";
import { defineStore } from "pinia";
import { computed, ref, watch } from "vue";
import { FormField } from "@/types/formfield";
import {
  shouldFieldBeRequired,
  shouldFieldBeVisible,
  isBooleanFieldType,
  toBoolean,
} from "@/utils/conditionals";
import { useFormSteps } from "@/composables/useFormSteps";
import { validatePhoneWithServer } from "@/utils/phone_validation";
import { extractTrackingMetadata, type TrackingMetadata } from "@/utils/tracking";
import { pickLanguage, t, translateForm, type Lang } from "@/utils/formI18n";
import { formatConsentLabel } from "@/utils/fieldSettings";

export type UserSubmission = {
  name: string;
  creation: string;
  modified: string;
};

export enum SubmissionStatus {
  DRAFT = "Draft",
  SUBMITTED = "Submitted",
}

export const useSubmissionForm = defineStore("submissionForm", () => {
  const formResource = ref<any>(null);
  const currentFormRoute = ref<string | null>(null);
  const isLoading = computed(() => formResource.value?.loading);
  const allowIncompleteForms = computed(
    () => formResource.value?.data?.allow_incomplete
  );

  /** Whether a visitor's answers are kept between visits. */
  function keepsProgress(): boolean {
    return Boolean(formResource.value?.data?.allow_incomplete);
  }

  const currentFormId = computed((): string | null => {
    if (!formResource.value || !formResource.value.data) {
      return null;
    }

    return formResource.value.data.name;
  });

  const formIsPublished = computed((): boolean | null => {
    if (!formResource.value || !formResource.value.data) {
      return null;
    }

    return formResource.value.data.is_published;
  });

  const errors = ref<string[]>([]);
  /**
   * FB-19: validation messages by fieldname, shown at the field. `errors`
   * still lists every message (it gates Next / Submit); the bottom of the step
   * only shows the ones that belong to no field.
   */
  const fieldErrors = ref<Record<string, string>>({});
  const generalErrors = computed(() => {
    const atFields = new Set(Object.values(fieldErrors.value));
    return errors.value.filter((message) => !atFields.has(message));
  });
  /** FB-22: the language the visitor reads the form in. */
  const language = ref<Lang>("en");
  /** The form as loaded, before translation, so the language can change. */
  let untranslated: any = null;
  /** The answers the field messages were raised for (FB-19). */
  let valuesAtError: Record<string, string> = {};
  function rememberValuesAtError() {
    valuesAtError = {};
    for (const [key, value] of Object.entries(fields.value || {})) {
      valuesAtError[key] = JSON.stringify(value ?? "");
    }
  }
  /** FB-08: the link points to an archived form. */
  const isArchived = ref(false);
  const inSuccessState = ref<boolean>(false);
  /**
   * Set when the form behind this URL could not be loaded.
   *
   * The page decided it was still loading whenever `formIsPublished` was null,
   * and a failed lookup leaves it null forever -- so a mistyped or deleted
   * route sat on the spinner indefinitely instead of saying the form is not
   * there.
   */
  const loadFailed = ref(false);
  /** Id of the submission just created, for the embed's analytics event. */
  const lastSubmissionId = ref<string | null>(null);
  const inFormFillingState = ref<boolean>(true);
  const trackingMetadata = ref<TrackingMetadata>({});

  const fields = ref<Record<string, any>>({});

  const allFormFields = computed<FormField[]>(
    () => formResource.value?.data?.fields || []
  );

  const {
    steps,
    currentStepIndex,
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
  } = useFormSteps(
    allFormFields,
    {
      /**
       * A step the author left empty is not a page a visitor should sit on --
       * they would see a heading, no fields and a Next button. The builder still
       * shows it, so it can be filled or deleted; only the live form skips it.
       *
       * The last step is always kept even when empty, because `isLastStep` is
       * what makes the Submit button appear.
       */
      dropEmptySteps: true,
    },
    fields
  );

  async function handleNextStep() {
    validateValues(currentStepFields.value);
    if (errors.value.length > 0) {
      focusFirstError();
      return;
    }

    // Validate phone fields on current step with Frappe validator before moving forward
    const phoneFields = (currentStepFields.value || []).filter(
      (field: FormField) => field.fieldtype === "Phone" && fields.value[field.fieldname]
    );

    if (phoneFields.length > 0) {
      try {
        for (const pf of phoneFields) {
          const val = String(fields.value[pf.fieldname] || "").trim();
          if (!val) continue;
          const res = await validatePhoneWithServer(val, pf.label || pf.fieldname);
          if (!res.valid) {
            const message =
              res.message || t(language.value, "invalid_phone", pf.label || pf.fieldname);
            errors.value.push(message);
            fieldErrors.value = { ...fieldErrors.value, [pf.fieldname]: message };
            rememberValuesAtError();
            focusFirstError();
            return;
          }
        }
      } catch (err: any) {
        errors.value.push(err?.message || "Invalid phone number");
        return;
      }
    }

    nextStep();
  }


  const draftKey = (formName: string) => `draft_submission_data_${formName}`;
  const stepKey = (formName: string) => `draft_step_${formName}`;

  /**
   * The answers that may sit in the browser between visits.
   *
   * The draft lives in localStorage, which is plain text, survives the tab and
   * is readable by anything else running on the origin. A password typed into
   * a form has no business being kept there, so it is dropped on the way in and
   * on the way out -- the visitor retypes it, which is the lesser cost.
   */
  function persistableValues(values: Record<string, any>): Record<string, any> {
    const sensitive = new Set(
      (formResource.value?.data?.fields || [])
        .filter((field: FormField) => field.fieldtype === "Password")
        .map((field: FormField) => field.fieldname)
    );
    if (sensitive.size === 0) return values;

    return Object.fromEntries(
      Object.entries(values).filter(([fieldname]) => !sensitive.has(fieldname))
    );
  }

  function initializeFields() {
    if (!formResource.value?.data) return;

    let _fields: Record<string, any> = {};
    formResource.value.data.fields.forEach((field: FormField) => {
      // A switch or checkbox starts as a real boolean: a Frappe Check default
      // arrives as the string "0", which is truthy in JavaScript and was drawn
      // ticked. See RenderField for the rest of the story.
      if (isBooleanFieldType(field.fieldtype)) {
        _fields[field.fieldname] = toBoolean(field.default);
        return;
      }
      _fields[field.fieldname] = "";
      if (field.default) {
        _fields[field.fieldname] = field.default;
      }
    });

    fields.value = _fields;
  }

  async function initialize(route: string) {
    currentFormRoute.value = route;
    loadFailed.value = false;
    isArchived.value = false;
    if (typeof window !== "undefined") {
      trackingMetadata.value = extractTrackingMetadata({
        search: window.location.search,
        href: window.location.href,
        referrer: typeof document !== "undefined" ? document.referrer : "",
        isEmbedded: window !== window.parent,
      });
    }
    formResource.value = createResource({
      url: "forms_pro.api.form.get_form_by_route",
      params: {
        route: route,
      },
      onSuccess(data: any) {
        // FB-22: show the form in the visitor's language.
        untranslated = data;
        language.value = pickLanguage(
          data,
          typeof window !== "undefined" ? window.location.search : "",
          typeof navigator !== "undefined" ? navigator.languages ?? [navigator.language] : []
        );
        applyLanguage();

        // Initialize fields with defaults first
        initializeFields();

        // Restore draft data & step progress from localStorage -- but only
        // when the form allows partial submissions. That setting is the
        // author's answer to "may a visitor leave and come back to this?";
        // with it off, every visit is a fresh form. The draft used to be kept
        // regardless, so unticking it changed nothing a visitor could see.
        if (!keepsProgress()) {
          clearDraft();
        } else try {
          const rawDraft = localStorage.getItem(draftKey(data.name));
          if (rawDraft) {
            const parsed = JSON.parse(rawDraft);
            if (parsed && typeof parsed === "object") {
              // Filtered on the way in as well as out: a draft written by an
              // earlier build may still hold a password.
              fields.value = { ...fields.value, ...persistableValues(parsed) };
            }
          }
          const savedStep = localStorage.getItem(stepKey(data.name));
          if (savedStep && goToStep) {
            const stepNum = parseInt(savedStep, 10);
            if (!isNaN(stepNum) && stepNum >= 0 && stepNum < totalSteps.value) {
              goToStep(stepNum);
            }
          }
        } catch (e) {
          // Ignore parse or storage errors
        }

        inFormFillingState.value = true;

        // Fetch Google's script now so the first submit isn't waiting on it.
        warmRecaptcha(data.captcha_site_key);
      },
      onError(error: any) {
        // Covers both "no form with this route" and a form whose record is
        // gone; either way there is nothing to show the visitor.
        loadFailed.value = true;
        isArchived.value = String(error?.exc_type ?? "") === "FormArchivedError";
        const lang = pickLanguage(
          null,
          typeof window !== "undefined" ? window.location.search : "",
          typeof navigator !== "undefined" ? navigator.languages ?? [navigator.language] : []
        );
        language.value = lang;
      },
    });

    await formResource.value.fetch();
    if (!loadFailed.value) recordView(route);
  }

  /** Apply the current language to the loaded form (FB-22). */
  function applyLanguage() {
    if (!untranslated || !formResource.value) return;
    formResource.value.data = translateForm(untranslated, language.value);
    trackingMetadata.value = { ...trackingMetadata.value, language: language.value };
    if (typeof document !== "undefined") document.documentElement.lang = language.value;
  }

  function setLanguage(lang: Lang) {
    language.value = lang;
    applyLanguage();
  }

  /** FB-33: count one view of the published form. Never blocks the page. */
  function recordView(route: string) {
    try {
      createResource({
        url: "forms_pro.api.v1.public.views.record_view",
        method: "POST",
        params: { route },
      })
        .submit()
        ?.catch?.(() => {});
    } catch {
      /* counting is best effort */
    }
  }

  /** Scroll to and focus the first field with an error (FB-19). */
  function focusFirstError() {
    if (typeof document === "undefined") return;
    setTimeout(() => {
      const el = document.querySelector("[data-field-error]");
      const wrapper = el?.parentElement;
      wrapper?.scrollIntoView?.({ behavior: "smooth", block: "center" });
      const input = wrapper?.querySelector("input, textarea, select, button") as HTMLElement | null;
      input?.focus?.({ preventScroll: true });
    }, 0);
  }

  function saveAsDraft() {
    toast.info("Saving draft...");
    submitForm(true, true);
  }

  /**
   * Guards against a double submission.
   *
   * `isLoading` only goes true once the submit resource starts, but the
   * CAPTCHA token is awaited before that -- a round trip to Google during
   * which the Submit button is still live. A second click in that window ran
   * the whole thing again and created a second record.
   */
  const isSubmitting = ref(false);

  async function submitForm(
    is_draft: boolean = false,
    ignore_validations: boolean = false
  ) {
    if (isSubmitting.value) return;
    isSubmitting.value = true;
    try {
      return await _submitForm(is_draft, ignore_validations);
    } finally {
      isSubmitting.value = false;
    }
  }

  async function _submitForm(
    is_draft: boolean = false,
    ignore_validations: boolean = false
  ) {
    if (!ignore_validations) {
      validateValues();
      if (errors.value.length > 0) {
        // The message sits at the field, which may be on another page.
        const first = Object.keys(fieldErrors.value)[0];
        const stepIdx = first
          ? steps.value.findIndex((step: any) => step.fields?.some((f: FormField) => f.fieldname === first))
          : -1;
        if (stepIdx >= 0 && stepIdx !== currentStepIndex.value) goToStep(stepIdx);
        focusFirstError();
        return;
      }
    }

    // Drafts are the user's own in-progress work and are not CAPTCHA-checked
    // server-side, so don't burn a token on them.
    let captchaToken: string | null = null;
    if (!is_draft && formResource.value?.data?.captcha_enabled) {
      try {
        captchaToken = await getRecaptchaToken(
          formResource.value.data.captcha_site_key,
          "submit"
        );
      } catch {
        errors.value = [
          "Could not verify that you are human. Please reload the page and try again.",
        ];
        toast.error("CAPTCHA could not be loaded");
        return;
      }
    }

    const _submit_doc = createResource({
      url: "forms_pro.api.submission.submit_form_response",
      makeParams() {
        return {
          form_id: formResource.value.data.name,
          form_data: Object.entries(fields.value).map(([fieldname, value]) => ({
            fieldname: fieldname,
            value: value,
          })),
          submission_status: is_draft
            ? SubmissionStatus.DRAFT
            : SubmissionStatus.SUBMITTED,
          captcha_token: captchaToken,
          // The published version this page was rendered from, so the answers
          // are checked against the fields the visitor actually saw.
          form_version: formResource.value.data.active_version ?? null,
          metadata: trackingMetadata.value,
        };
      },
      onSuccess(data: any) {
        clearDraft();
        // The endpoint returns the new submission's id; the embed host needs it
        // to tie a dataLayer event back to the record.
        lastSubmissionId.value = typeof data === "string" ? data : (data?.submission_id ?? null);
        if (is_draft) {
          toast.info("Draft saved successfully");
          inFormFillingState.value = true;
        } else {
          inFormFillingState.value = false;
          inSuccessState.value = true;
          redirectAfterSubmit(lastSubmissionId.value);
        }
      },
      onError(error: any) {
        toast.error(t(language.value, "submit_failed"));
        errors.value = (error.messages || [])
          .flatMap((message: string) => String(message).split("\n"))
          .filter(Boolean);
        if (errors.value.length === 0) {
          errors.value.push(t(language.value, "submit_failed"));
        }
        // FB-19: a server message that names a field is shown at that field.
        const byField: Record<string, string> = {};
        for (const message of errors.value) {
          const lower = message.toLowerCase();
          const field = (formResource.value?.data?.fields || []).find(
            (f: FormField) => {
              const label = fieldLabel(f).toLowerCase();
              const rawLabel = String(f.label || "").toLowerCase();
              return (
                (label && lower.startsWith(label)) ||
                (rawLabel && lower.startsWith(rawLabel)) ||
                (f.fieldname && lower.includes(String(f.fieldname).toLowerCase()))
              );
            }
          );
          if (field && !byField[field.fieldname]) byField[field.fieldname] = message;
        }
        fieldErrors.value = byField;
        rememberValuesAtError();
        focusFirstError();

        // If error corresponds to a field on a previous step, navigate user back to that step
        const allFields = formResource.value?.data?.fields || [];
        for (const err of errors.value) {
          const errLower = String(err).toLowerCase();
          const matchField = allFields.find(
            (f: FormField) =>
              (f.fieldname && errLower.includes(f.fieldname.toLowerCase())) ||
              (f.label && errLower.includes(f.label.toLowerCase()))
          );
          if (matchField) {
            const stepIdx = steps.value.findIndex((step: any) =>
              step.fields?.some((sf: FormField) => sf.fieldname === matchField.fieldname)
            );
            if (stepIdx >= 0 && stepIdx !== currentStepIndex.value) {
              goToStep(stepIdx);
              break;
            }
          }
        }
      },
    });

    await _submit_doc.fetch();
  }

  // Deliberately permissive: enough to catch a typo, not so strict that it
  // rejects a legitimate address. The server re-checks anyway.
  const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

  /** A phone number once punctuation is stripped: 6-15 digits, per E.164. */
  function isPlausiblePhone(value: string): boolean {
    const digits = (value ?? "").replace(/\D/g, "");
    return digits.length >= 6 && digits.length <= 15;
  }

  /** Accepts anything the browser can navigate to; the server re-checks. */
  function isPlausibleUrl(value: string): boolean {
    try {
      const url = new URL(value.includes("://") ? value : `https://${value}`);
      return !!url.hostname && url.hostname.includes(".");
    } catch {
      return false;
    }
  }

  function formatError(field: FormField, value: any): string | null {
    if (value === undefined || value === null || value === "") return null;

    const lang = language.value;
    if (field.fieldtype === "Email" && !EMAIL_PATTERN.test(String(value))) {
      return t(lang, "invalid_email", field.label);
    }

    if (field.fieldtype === "Phone" && !isPlausiblePhone(String(value))) {
      return t(lang, "invalid_phone", field.label);
    }

    const limit = Number((field as any).max_length ?? 0);
    if (limit > 0 && String(value).length > limit) {
      return t(lang, "too_long", field.label, limit);
    }

    if (field.fieldtype === "Currency") {
      const num = Number(String(value).replace(/,/g, ""));
      if (Number.isNaN(num)) {
        return t(lang, "invalid_amount", field.label);
      }
      const allowNeg = Boolean(field.allow_negative);
      if (!allowNeg && num < 0) {
        return t(lang, "negative", field.label);
      }
    }

    if (field.fieldtype === "URL" && !isPlausibleUrl(String(value))) {
      return t(lang, "invalid_url", field.label);
    }

    if (field.fieldtype === "Number") {
      const num = Number(value);
      if (Number.isNaN(num)) {
        return t(lang, "invalid_number", field.label);
      }
      const allowNeg = Boolean(field.allow_negative);
      if (!allowNeg && num < 0) {
        return t(lang, "negative", field.label);
      }
    }

    return null;
  }

  /** The label as the visitor reads it: a consent's "{link}" becomes its link text. */
  function fieldLabel(field: FormField): string {
    if (field.fieldtype === "Consent" || String(field.label ?? "").includes("{link}")) {
      return formatConsentLabel(field);
    }
    return String(field.label ?? "");
  }

  function validateValues(fieldsToValidate?: FormField[]) {
    errors.value = [];
    fieldErrors.value = {};
    const allFields = formResource.value.data.fields || [];
    const fieldsToCheck = fieldsToValidate ?? allFields;

    fieldsToCheck.forEach((field: FormField) => {
      const isVisible = shouldFieldBeVisible(field, fields.value, allFields);
      if (!isVisible) {
        return;
      }

      const isRequired = shouldFieldBeRequired(field, fields.value, allFields);
      const value = fields.value[field.fieldname];

      // A Switch is a yes/no answer: "no" is an answer (matches the server).
      const isEmpty =
        field.fieldtype === "Switch"
          ? value === undefined || value === null || value === ""
          : !value || (Array.isArray(value) && value.length === 0) || value === "[]";
      if (isRequired && isEmpty) {
        const message = t(language.value, "required", fieldLabel(field));
        errors.value.push(message);
        fieldErrors.value[field.fieldname] = message;
        return;
      }

      const problem = formatError(field, value);
      if (problem) {
        errors.value.push(problem);
        fieldErrors.value[field.fieldname] = problem;
      }
    });
    rememberValuesAtError();
  }

  // Watch fields and auto-persist draft data to localStorage
  watch(
    fields,
    (newFields) => {
      const formName = formResource.value?.data?.name;
      if (!keepsProgress()) return;
      if (formName && newFields && Object.keys(newFields).length > 0) {
        try {
          localStorage.setItem(
            draftKey(formName),
            JSON.stringify(persistableValues(newFields))
          );
        } catch (e) {
          // Ignore storage quota errors
        }
      }
    },
    { deep: true }
  );

  // FB-19: once the visitor changes a field, its message goes away.
  watch(
    fields,
    (current) => {
      const keys = Object.keys(fieldErrors.value);
      if (!keys.length) return;
      const changed = keys.filter((key) => JSON.stringify(current?.[key] ?? "") !== valuesAtError[key]);
      if (!changed.length) return;
      const next = { ...fieldErrors.value };
      for (const key of changed) {
        errors.value = errors.value.filter((message) => message !== next[key]);
        delete next[key];
      }
      fieldErrors.value = next;
    },
    { deep: true }
  );

  // Watch currentStepIndex and persist current step to localStorage
  watch(currentStepIndex, (newStep) => {
    const formName = formResource.value?.data?.name;
    if (formName && keepsProgress()) {
      try {
        localStorage.setItem(stepKey(formName), String(newStep));
      } catch (e) {}
    }
  });

  /**
   * Send the visitor on to the form's "Redirect to External URL" target.
   *
   * The builder has always let an author choose that success mode and enter a
   * URL, but nothing on this side ever read either -- every form showed its
   * success page, whatever it was set to.
   *
   * `{{submission_id}}` in the URL is replaced, as the Settings tab promises.
   * Only http(s) is followed: the URL is author-supplied, and a `javascript:`
   * one would otherwise run in the visitor's browser.
   *
   * The short wait lets the embedding page receive the "submitted" message
   * first, so a site's analytics still sees the conversion before the page
   * goes away. Inside an embed it is the host page that moves, not the frame.
   */
  function redirectAfterSubmit(submissionId: string | null) {
    const data = formResource.value?.data;
    if (data?.success_mode !== "Redirect to External URL") return;

    const raw = String(data.success_redirect_url || "").trim();
    if (!raw) return;

    let target: URL;
    try {
      target = new URL(
        raw.replace(/\{\{\s*submission_id\s*\}\}/g, encodeURIComponent(submissionId ?? "")),
        window.location.href
      );
    } catch {
      return;
    }
    if (target.protocol !== "http:" && target.protocol !== "https:") return;

    window.setTimeout(() => {
      try {
        if (window.top && window.top !== window) {
          window.top.location.href = target.href;
          return;
        }
      } catch {
        // The host page refused navigation from the frame; move the frame.
      }
      window.location.href = target.href;
    }, 300);
  }

  function clearDraft() {
    const formName = formResource.value?.data?.name;
    if (formName) {
      try {
        localStorage.removeItem(draftKey(formName));
        localStorage.removeItem(stepKey(formName));
      } catch (e) {}
    }
  }

  return {
    formResource,
    currentFormId,
    currentFormRoute,
    validateValues,
    fields,
    isLoading,
    allowIncompleteForms,
    errors,
    fieldErrors,
    generalErrors,
    language,
    setLanguage,
    isArchived,
    inSuccessState,
    loadFailed,
    lastSubmissionId,
    inFormFillingState,
    trackingMetadata,
    formIsPublished,
    initialize,
    submitForm,
    saveAsDraft,
    isSubmitting,
    steps,
    allFormFields,
    currentStepIndex,
    currentStepFields,
    currentStepVisibleFields,
    isMultiStep,
    isFirstStep,
    isLastStep,
    totalSteps,
    nextStep,
    prevStep,
    goToStep,
    handleNextStep,
    stepDirection,
  };
});
