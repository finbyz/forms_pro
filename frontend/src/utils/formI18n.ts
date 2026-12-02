/**
 * Multi-language public forms (FB-22).
 *
 * A form is written in its default language. Translations live with the form:
 *  - form-level texts in `Form.translations_json`:
 *      { "fr": { "title", "description", "success_title", "success_description",
 *                "consent_notice", "steps": { "<page break fieldname>": "label" } } }
 *  - field texts in `field_settings.translations`:
 *      { "fr": { "label", "description", "placeholder", "options": {"Roof": "Toit"}, "link_text" } }
 *
 * Answers keep the default-language option values, so mapping and reports do
 * not change with the visitor's language; only what is shown is translated.
 *
 * The visitor's language comes from `?lang=` (also passed by the embed script
 * from the host page's <html lang>), then the browser, and is sent with the
 * submission so it can be stored on the Lead / Contact.
 */
import { parseFieldSettings } from "@/utils/fieldSettings";

export const SUPPORTED_LANGUAGES = ["de", "fr", "it", "en"] as const;
export type Lang = (typeof SUPPORTED_LANGUAGES)[number];

export const LANGUAGE_NAMES: Record<string, string> = {
  de: "Deutsch",
  fr: "Français",
  it: "Italiano",
  en: "English",
};

/** Texts the page itself shows, in every supported language. */
const UI: Record<string, Record<Lang, string>> = {
  next: { de: "Weiter", fr: "Suivant", it: "Avanti", en: "Next" },
  back: { de: "Zurück", fr: "Retour", it: "Indietro", en: "Back" },
  submit: { de: "Absenden", fr: "Envoyer", it: "Invia", en: "Submit" },
  save_draft: { de: "Entwurf speichern", fr: "Enregistrer le brouillon", it: "Salva bozza", en: "Save as draft" },
  required: { de: "{0} ist erforderlich", fr: "{0} est obligatoire", it: "{0} è obbligatorio", en: "{0} is required" },
  invalid_email: {
    de: "{0} muss eine gültige E-Mail-Adresse sein",
    fr: "{0} doit être une adresse e-mail valide",
    it: "{0} deve essere un indirizzo e-mail valido",
    en: "{0} must be a valid email address",
  },
  invalid_phone: {
    de: "{0} muss eine gültige Telefonnummer sein",
    fr: "{0} doit être un numéro de téléphone valide",
    it: "{0} deve essere un numero di telefono valido",
    en: "{0} must be a valid phone number",
  },
  too_long: {
    de: "{0} darf höchstens {1} Zeichen lang sein",
    fr: "{0} ne doit pas dépasser {1} caractères",
    it: "{0} può contenere al massimo {1} caratteri",
    en: "{0} must be {1} characters or fewer",
  },
  invalid_number: {
    de: "{0} muss eine Zahl sein",
    fr: "{0} doit être un nombre",
    it: "{0} deve essere un numero",
    en: "{0} must be a number",
  },
  invalid_amount: {
    de: "{0} muss ein Betrag sein",
    fr: "{0} doit être un montant",
    it: "{0} deve essere un importo",
    en: "{0} must be an amount",
  },
  negative: {
    de: "{0} darf nicht negativ sein",
    fr: "{0} ne peut pas être négatif",
    it: "{0} non può essere negativo",
    en: "{0} cannot be negative",
  },
  invalid_url: {
    de: "{0} muss eine gültige URL sein (z. B. https://example.com)",
    fr: "{0} doit être une URL valide (par ex. https://example.com)",
    it: "{0} deve essere un URL valido (ad es. https://example.com)",
    en: "{0} must be a valid URL (for example https://example.com)",
  },
  thank_you_title: { de: "Vielen Dank!", fr: "Merci !", it: "Grazie!", en: "Thank you!" },
  thank_you: {
    de: "Vielen Dank für Ihre Angaben. Wir melden uns in Kürze bei Ihnen.",
    fr: "Merci d'avoir rempli le formulaire. Nous vous répondrons rapidement.",
    it: "Grazie per aver compilato il modulo. Le risponderemo al più presto.",
    en: "Thank you for submitting the form. We will get back to you soon.",
  },
  archived: {
    de: "Dieses Formular ist nicht mehr verfügbar.",
    fr: "Ce formulaire n'est plus disponible.",
    it: "Questo modulo non è più disponibile.",
    en: "This form is no longer available.",
  },
  not_found_title: { de: "Formular nicht gefunden", fr: "Formulaire introuvable", it: "Modulo non trovato", en: "Form not found" },
  upload: { de: "Datei hochladen", fr: "Téléverser un fichier", it: "Carica file", en: "Upload" },
  upload_more: { de: "Weitere Datei", fr: "Ajouter un fichier", it: "Aggiungi file", en: "Add another file" },
  remove: { de: "Entfernen", fr: "Supprimer", it: "Rimuovi", en: "Remove" },
  uploading: { de: "Wird hochgeladen {0}%", fr: "Téléversement {0}%", it: "Caricamento {0}%", en: "Uploading {0}%" },
  file_type: {
    de: "{0}: Dateityp nicht erlaubt. Erlaubt: {1}",
    fr: "{0} : type de fichier non autorisé. Autorisés : {1}",
    it: "{0}: tipo di file non consentito. Consentiti: {1}",
    en: "{0}: file type not allowed. Allowed: {1}",
  },
  file_size: {
    de: "{0} ist grösser als {1} MB",
    fr: "{0} dépasse {1} Mo",
    it: "{0} supera {1} MB",
    en: "{0} is larger than {1} MB",
  },
  file_count: {
    de: "Höchstens {0} Dateien",
    fr: "{0} fichiers au maximum",
    it: "Al massimo {0} file",
    en: "At most {0} files",
  },
  upload_hint: {
    de: "{0}, max. {1} MB pro Datei, bis zu {2} Dateien",
    fr: "{0}, max. {1} Mo par fichier, jusqu'à {2} fichiers",
    it: "{0}, max {1} MB per file, fino a {2} file",
    en: "{0}, max {1} MB per file, up to {2} files",
  },
  consent_notice: {
    de: "Mit dem Absenden dieses Formulars akzeptieren Sie unsere {terms} und unsere {privacy}.",
    fr: "En envoyant ce formulaire, vous acceptez nos {terms} et notre {privacy}.",
    it: "Inviando questo modulo accetta i nostri {terms} e la nostra {privacy}.",
    en: "By submitting this form you accept our {terms} and our {privacy}.",
  },
  terms: { de: "AGB", fr: "conditions générales", it: "condizioni generali", en: "terms and conditions" },
  privacy: {
    de: "Datenschutzerklärung",
    fr: "politique de confidentialité",
    it: "informativa sulla privacy",
    en: "privacy policy",
  },
  submit_failed: {
    de: "Das Formular konnte nicht gesendet werden. Bitte prüfen Sie die Angaben.",
    fr: "Le formulaire n'a pas pu être envoyé. Veuillez vérifier vos réponses.",
    it: "Impossibile inviare il modulo. Controlli i dati inseriti.",
    en: "Error while submitting form. Check the values and try again.",
  },
};

export function normaliseLang(raw: unknown): Lang | null {
  const code = String(raw ?? "")
    .trim()
    .toLowerCase()
    .slice(0, 2);
  return (SUPPORTED_LANGUAGES as readonly string[]).includes(code) ? (code as Lang) : null;
}

/** Languages the form offers: its default plus `Form.languages` (one code per line). */
export function formLanguages(form: { default_language?: string; languages?: string } | null): Lang[] {
  if (!form) return [];
  const list: Lang[] = [];
  for (const raw of [form.default_language, ...String(form.languages ?? "").split(/[\s,]+/)]) {
    const lang = normaliseLang(raw);
    if (lang && !list.includes(lang)) list.push(lang);
  }
  return list;
}

/**
 * The visitor's language: `?lang=` first, then the browser, limited to the
 * languages the form offers; else the form's default.
 */
export function pickLanguage(
  form: { default_language?: string; languages?: string } | null,
  search: string,
  browserLanguages: readonly string[] = []
): Lang {
  const offered = formLanguages(form);
  const fallback = normaliseLang(form?.default_language) ?? offered[0] ?? "en";
  const params = new URLSearchParams(search);
  const candidates = [params.get("lang"), params.get("language"), ...browserLanguages];
  for (const candidate of candidates) {
    const lang = normaliseLang(candidate);
    if (lang && (offered.length === 0 ? lang === fallback : offered.includes(lang))) return lang;
  }
  return fallback;
}

export function t(lang: string | null | undefined, key: keyof typeof UI | string, ...args: unknown[]): string {
  const entry = UI[key];
  const code = normaliseLang(lang) ?? "en";
  let text = entry ? entry[code] ?? entry.en : key;
  args.forEach((arg, i) => {
    text = text.replace(`{${i}}`, String(arg ?? ""));
  });
  return text;
}

function parseJson(raw: unknown): Record<string, any> {
  if (!raw) return {};
  if (typeof raw === "object") return raw as Record<string, any>;
  try {
    const value = JSON.parse(String(raw));
    return value && typeof value === "object" ? value : {};
  } catch {
    return {};
  }
}

/**
 * The form as the visitor should read it in `lang`. Returns a shallow copy;
 * untranslated texts keep the default language.
 */
export function translateForm<T extends Record<string, any>>(form: T, lang: string | null): T {
  if (!form) return form;
  const code = normaliseLang(lang);
  const isDefault = !code || code === normaliseLang(form.default_language);
  const formTexts = isDefault ? {} : parseJson(form.translations_json)[code!] ?? {};
  const out: Record<string, any> = { ...form };
  for (const key of ["title", "description", "success_title", "success_description", "consent_notice"]) {
    if (formTexts[key]) out[key] = formTexts[key];
  }
  const steps = formTexts.steps ?? {};
  out.fields = (form.fields ?? []).map((field: Record<string, any>) => {
    if (isDefault) return field;
    const tr = parseFieldSettings(field.field_settings).translations?.[code!];
    const copy: Record<string, any> = { ...field };
    if (field.fieldtype === "Page Break" && steps[field.fieldname]) copy.label = steps[field.fieldname];
    if (!tr) return copy;
    if (tr.label) copy.label = tr.label;
    if (tr.description) copy.description = tr.description;
    if (tr.placeholder) copy.placeholder = tr.placeholder;
    if (tr.options && Object.keys(tr.options).length) copy._option_labels = tr.options;
    if (tr.link_text) copy._consent_link_text = tr.link_text;
    return copy;
  });
  return out as T;
}

/** The label to show for an answer option. */
export function optionLabel(field: { _option_labels?: Record<string, string> } | undefined, option: string) {
  return field?._option_labels?.[option] || option;
}
