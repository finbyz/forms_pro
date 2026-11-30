export type PhoneCountry = {
  code: string; // ISO country code (e.g., "CH", "IN", "US")
  dialCode: string; // Phone dial code (e.g., "+41", "+91", "+1")
  name: string; // Country name (e.g., "Switzerland", "India")
  flag: string; // Flag emoji (e.g., "🇨🇭", "🇮🇳")
};

/**
 * Default Swiss mobile placeholder shown after the +41 dial-code prefix.
 * Every example in COUNTRY_PHONE_EXAMPLES omits the leading dial code (and any
 * non-meaningful trunk zero where international format drops it) and passes
 * Frappe's `phonenumbers` validation.
 */
export const SWISS_DEFAULT_EXAMPLE = "79 123 45 67";

export const COUNTRY_PHONE_EXAMPLES: Record<string, string> = {
  IN: "81234 56789",
  US: "201-555-0123",
  GB: "7400 123456",
  CA: "506-234-5678",
  AU: "412 345 678",
  DE: "1512 3456789",
  FR: "6 12 34 56 78",
  IT: "312 345 6789",
  ES: "612 34 56 78",
  NL: "6 12345678",
  BE: "450 00 12 34",
  CH: SWISS_DEFAULT_EXAMPLE,
  AT: "664 123456",
  SE: "70 123 45 67",
  NO: "40 61 23 45",
  DK: "34 41 23 45",
  FI: "41 2345678",
  PL: "512 345 678",
  PT: "912 345 678",
  GR: "691 234 5678",
  IE: "85 012 3456",
  NZ: "21 123 4567",
  JP: "90-1234-5678",
  CN: "131 2345 6789",
  KR: "10-2000-0000",
  SG: "8123 4567",
  MY: "12-345 6789",
  TH: "81 234 5678",
  ID: "812-345-678",
  PH: "905 123 4567",
  VN: "912 345 678",
  BD: "1812-345678",
  PK: "301 2345678",
  LK: "71 234 5678",
  AE: "50 123 4567",
  SA: "51 234 5678",
  IL: "50-234-5678",
  TR: "501 234 56 78",
  RU: "912 345-67-89",
  BR: "11 96123-4567",
  MX: "222 123 4567",
  AR: "9 11 2345-6789",
  CL: "2 2123 4567",
  CO: "321 1234567",
  PE: "912 345 678",
  ZA: "71 123 4567",
  EG: "10 01234567",
  NG: "802 123 4567",
  KE: "712 123456",
};

/** Only these characters can appear in a phone number input. */
export const PHONE_DISALLOWED = /[^0-9\s()+-]/g;

/** Returns the author placeholder if set, otherwise a country-matched example (Swiss default). */
export function getPhonePlaceholder(
  countryCode?: string | null,
  customPlaceholder?: string | null
): string {
  if (customPlaceholder) {
    return customPlaceholder;
  }
  const key = (countryCode || "CH").toUpperCase();
  const example = COUNTRY_PHONE_EXAMPLES[key] || SWISS_DEFAULT_EXAMPLE;
  return `Example: ${example}`;
}

/** Formats dial code + national input for intermediate combining before sanitization. */
export function formatFullPhoneNumber(dialCode: string, localInput: string): string {
  const trimmed = (localInput ?? "").trim();
  if (!trimmed) return "";
  // Avoid prepending a second dial code when the user typed an unlisted "+..." prefix.
  if (trimmed.startsWith("+")) {
    return trimmed;
  }
  return dialCode ? `${dialCode} ${trimmed}` : trimmed;
}

/**
 * Normalizes a combined phone number into Frappe's expected `+CC-<number>` storage
 * format (dash after country code, no internal dashes in the number part).
 */
export function sanitizePhoneValue(phoneNumber: string): string {
  const trimmed = (phoneNumber ?? "").trim();
  if (!trimmed) return "";
  const match = trimmed.match(/^(\+\d+)[\s-]+(.+)$/);
  if (match) {
    const countryCode = match[1];
    const numberPart = match[2].replace(/-/g, "").trim();
    return numberPart ? `${countryCode}-${numberPart}` : countryCode;
  }
  return trimmed;
}

function sortByLongestDialCode(countries: PhoneCountry[]): PhoneCountry[] {
  return [...countries].sort((a, b) => b.dialCode.length - a.dialCode.length);
}

/**
 * Resolves which country code to keep when a dial code matches (preserves an
 * already-selected country sharing the same dial code, e.g. CA vs US for +1).
 */
function resolveMatchedCountryCode(
  matched: PhoneCountry,
  countries: PhoneCountry[],
  currentCountryCode: string
): string {
  const current = countries.find((c) => c.code === currentCountryCode);
  if (current && current.dialCode === matched.dialCode) {
    return current.code;
  }
  return matched.code;
}

/** Parses a stored modelValue (`+41-79 123 45 67` or `+41 79 123 45 67`) into country + local part. */
export function parseStoredPhoneNumber(
  value: string,
  countries: PhoneCountry[]
): { countryCode?: string; nationalNumber: string } {
  if (!value) {
    return { nationalNumber: "" };
  }

  const displayValue = value.replace(/^(\+\d+)-/, "$1 ").trim();
  if (!displayValue.startsWith("+")) {
    return { nationalNumber: displayValue };
  }

  const country = sortByLongestDialCode(countries).find((c) =>
    displayValue.startsWith(c.dialCode)
  );
  if (!country) {
    return { nationalNumber: displayValue };
  }

  return {
    countryCode: country.code,
    nationalNumber: displayValue.slice(country.dialCode.length).trim(),
  };
}

/**
 * Handles mobile OS autofill / paste of full international numbers such as
 * `+41 79 123 45 67`, `+41791234567`, or `0041 79 123 45 67`, switching the
 * selected country and leaving only the national part in the input box so the
 * dial code is never doubled (`+41-+41 ...`).
 */
export function extractInternationalPrefix(
  rawInput: string,
  countries: PhoneCountry[],
  currentCountryCode: string
): { countryCode: string; nationalNumber: string; matched: boolean } {
  const cleaned = (rawInput ?? "").replace(PHONE_DISALLOWED, "");
  const trimmedStart = cleaned.trimStart();
  const sorted = sortByLongestDialCode(countries);

  if (trimmedStart.startsWith("+")) {
    const matched = sorted.find((c) => trimmedStart.startsWith(c.dialCode));
    if (matched && trimmedStart.length > matched.dialCode.length) {
      const national = trimmedStart.slice(matched.dialCode.length).replace(/^[\s-]+/, "");
      return {
        countryCode: resolveMatchedCountryCode(matched, countries, currentCountryCode),
        nationalNumber: national,
        matched: true,
      };
    }
  } else if (trimmedStart.startsWith("00")) {
    const afterDoubleZero = trimmedStart.slice(2);
    const matched = sorted.find((c) => afterDoubleZero.startsWith(c.dialCode.slice(1)));
    if (matched) {
      const afterDial = afterDoubleZero.slice(matched.dialCode.length - 1);
      const hasSeparator = /^[\s-]+/.test(afterDial);
      const national = afterDial.replace(/^[\s-]+/, "");
      const remainingDigits = national.replace(/\D/g, "").length;
      if ((hasSeparator && remainingDigits >= 1) || remainingDigits >= 4) {
        return {
          countryCode: resolveMatchedCountryCode(matched, countries, currentCountryCode),
          nationalNumber: national,
          matched: true,
        };
      }
    }
  }

  return {
    countryCode: currentCountryCode,
    nationalNumber: cleaned,
    matched: false,
  };
}
