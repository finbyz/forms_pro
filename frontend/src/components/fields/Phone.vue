<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted } from "vue";
import { FormControl } from "frappe-ui";
import { onClickOutside } from "@vueuse/core";
import { validatePhoneWithServer } from "@/utils/phone_validation";
import {
    PHONE_DISALLOWED,
    extractInternationalPrefix,
    formatFullPhoneNumber,
    getPhonePlaceholder,
    parseStoredPhoneNumber,
    sanitizePhoneValue,
    type PhoneCountry,
} from "@/utils/phone";

export type Country = PhoneCountry;

const props = defineProps({
    field: {
        type: Object,
        required: true,
    },
    countries: {
        type: Array as () => Country[],
        default: () => [],
    },
    variant: {
        type: String as () => "outline" | "subtle" | undefined,
        default: "outline" as const,
    },
    disabled: {
        type: Boolean,
        default: false,
    },
});

const emit = defineEmits(["update:modelValue", "change"]);

const modelValue = defineModel<string>();

// Default country list (comprehensive list of countries with dial codes)
const defaultCountries: Country[] = [
    { code: "IN", dialCode: "+91", name: "India", flag: "🇮🇳" },
    { code: "US", dialCode: "+1", name: "United States", flag: "🇺🇸" },
    { code: "GB", dialCode: "+44", name: "United Kingdom", flag: "🇬🇧" },
    { code: "CA", dialCode: "+1", name: "Canada", flag: "🇨🇦" },
    { code: "AU", dialCode: "+61", name: "Australia", flag: "🇦🇺" },
    { code: "DE", dialCode: "+49", name: "Germany", flag: "🇩🇪" },
    { code: "FR", dialCode: "+33", name: "France", flag: "🇫🇷" },
    { code: "IT", dialCode: "+39", name: "Italy", flag: "🇮🇹" },
    { code: "ES", dialCode: "+34", name: "Spain", flag: "🇪🇸" },
    { code: "NL", dialCode: "+31", name: "Netherlands", flag: "🇳🇱" },
    { code: "BE", dialCode: "+32", name: "Belgium", flag: "🇧🇪" },
    { code: "CH", dialCode: "+41", name: "Switzerland", flag: "🇨🇭" },
    { code: "AT", dialCode: "+43", name: "Austria", flag: "🇦🇹" },
    { code: "SE", dialCode: "+46", name: "Sweden", flag: "🇸🇪" },
    { code: "NO", dialCode: "+47", name: "Norway", flag: "🇳🇴" },
    { code: "DK", dialCode: "+45", name: "Denmark", flag: "🇩🇰" },
    { code: "FI", dialCode: "+358", name: "Finland", flag: "🇫🇮" },
    { code: "PL", dialCode: "+48", name: "Poland", flag: "🇵🇱" },
    { code: "PT", dialCode: "+351", name: "Portugal", flag: "🇵🇹" },
    { code: "GR", dialCode: "+30", name: "Greece", flag: "🇬🇷" },
    { code: "IE", dialCode: "+353", name: "Ireland", flag: "🇮🇪" },
    { code: "NZ", dialCode: "+64", name: "New Zealand", flag: "🇳🇿" },
    { code: "JP", dialCode: "+81", name: "Japan", flag: "🇯🇵" },
    { code: "CN", dialCode: "+86", name: "China", flag: "🇨🇳" },
    { code: "KR", dialCode: "+82", name: "South Korea", flag: "🇰🇷" },
    { code: "SG", dialCode: "+65", name: "Singapore", flag: "🇸🇬" },
    { code: "MY", dialCode: "+60", name: "Malaysia", flag: "🇲🇾" },
    { code: "TH", dialCode: "+66", name: "Thailand", flag: "🇹🇭" },
    { code: "ID", dialCode: "+62", name: "Indonesia", flag: "🇮🇩" },
    { code: "PH", dialCode: "+63", name: "Philippines", flag: "🇵🇭" },
    { code: "VN", dialCode: "+84", name: "Vietnam", flag: "🇻🇳" },
    { code: "BD", dialCode: "+880", name: "Bangladesh", flag: "🇧🇩" },
    { code: "PK", dialCode: "+92", name: "Pakistan", flag: "🇵🇰" },
    { code: "LK", dialCode: "+94", name: "Sri Lanka", flag: "🇱🇰" },
    { code: "AE", dialCode: "+971", name: "United Arab Emirates", flag: "🇦🇪" },
    { code: "SA", dialCode: "+966", name: "Saudi Arabia", flag: "🇸🇦" },
    { code: "IL", dialCode: "+972", name: "Israel", flag: "🇮🇱" },
    { code: "TR", dialCode: "+90", name: "Turkey", flag: "🇹🇷" },
    { code: "RU", dialCode: "+7", name: "Russia", flag: "🇷🇺" },
    { code: "BR", dialCode: "+55", name: "Brazil", flag: "🇧🇷" },
    { code: "MX", dialCode: "+52", name: "Mexico", flag: "🇲🇽" },
    { code: "AR", dialCode: "+54", name: "Argentina", flag: "🇦🇷" },
    { code: "CL", dialCode: "+56", name: "Chile", flag: "🇨🇱" },
    { code: "CO", dialCode: "+57", name: "Colombia", flag: "🇨🇴" },
    { code: "PE", dialCode: "+51", name: "Peru", flag: "🇵🇪" },
    { code: "ZA", dialCode: "+27", name: "South Africa", flag: "🇿🇦" },
    { code: "EG", dialCode: "+20", name: "Egypt", flag: "🇪🇬" },
    { code: "NG", dialCode: "+234", name: "Nigeria", flag: "🇳🇬" },
    { code: "KE", dialCode: "+254", name: "Kenya", flag: "🇰🇪" },
];

// Use provided countries or default to all countries
const availableCountries = computed(() => {
    return props.countries.length > 0 ? props.countries : defaultCountries;
});

// Convert countries to Select options format
const countryOptions = computed(() => {
    return availableCountries.value.map((country) => ({
        label: `${country.flag} ${country.dialCode} ${country.name}`,
        value: country.code,
        country: country,
    }));
});

// Default to Switzerland if available, then India, otherwise first country
const getDefaultCountryCode = (): string => {
    const switzerland = availableCountries.value.find((c) => c.code === "CH");
    if (switzerland) return "CH";
    const india = availableCountries.value.find((c) => c.code === "IN");
    return india ? "IN" : availableCountries.value[0]?.code || "";
};

const selectedCountryCode = ref<string>(getDefaultCountryCode());
const phoneNumber = ref<string>("");
const isCountryDropdownOpen = ref(false);
const countryDropdownRef = ref<HTMLElement | null>(null);
const countryButtonRef = ref<HTMLElement | null>(null);
const dropdownStyle = ref<Record<string, string>>({});

const isFieldDisabled = computed(() =>
    Boolean(props.disabled || props.field?.disabled || props.field?.readonly)
);

// Close dropdown when clicking outside
onClickOutside(
    countryButtonRef,
    () => {
        isCountryDropdownOpen.value = false;
    },
    { ignore: [countryDropdownRef] }
);

// Get selected country object
const selectedCountry = computed(() => {
    return (
        availableCountries.value.find((c) => c.code === selectedCountryCode.value) ||
        availableCountries.value[0]
    );
});

const defaultPlaceholder = computed(() =>
    getPhonePlaceholder(selectedCountry.value?.code, props.field?.placeholder)
);

const prefixPaddingLeft = computed(() => {
    const dialLength = selectedCountry.value?.dialCode?.length ?? 3;
    if (dialLength >= 4) return "6.75rem";
    if (dialLength <= 2) return "5.5rem";
    return "6rem";
});

// Track last emitted modelValue so local edits (e.g. typing spaces in "79 123 45 67")
// are not overwritten when the parent echoes back the trimmed/sanitized value.
let lastEmittedValue = "";

const getFullPhoneNumber = (): string => {
    return formatFullPhoneNumber(selectedCountry.value?.dialCode ?? "", phoneNumber.value);
};

// Watch for changes and update model value
const updatePhoneValue = () => {
    const fullNumber = getFullPhoneNumber();
    const sanitizedNumber = sanitizePhoneValue(fullNumber);
    if (sanitizedNumber === lastEmittedValue) return;
    lastEmittedValue = sanitizedNumber;
    emit("update:modelValue", sanitizedNumber);
    emit("change", sanitizedNumber);
};

// Parse phone number from modelValue
const parsePhoneNumber = (value: string) => {
    lastEmittedValue = value || "";
    const parsed = parseStoredPhoneNumber(value, availableCountries.value);
    if (parsed.countryCode) {
        selectedCountryCode.value = parsed.countryCode;
    }
    phoneNumber.value = parsed.nationalNumber;
};

// Initialize from modelValue if provided
onMounted(() => {
    if (modelValue.value) {
        parsePhoneNumber(modelValue.value);
    }
});

// Watch for external modelValue changes
watch(
    () => modelValue.value,
    (newValue) => {
        const incoming = newValue || "";
        const currentSanitized = sanitizePhoneValue(getFullPhoneNumber());
        if (incoming === lastEmittedValue || incoming === currentSanitized) {
            lastEmittedValue = incoming;
            return;
        }
        parsePhoneNumber(incoming);
    }
);

const phoneFieldRef = ref<HTMLElement | null>(null);
const phoneInputEl = ref<HTMLInputElement | null>(null);
const phoneError = ref<string>("");
let validationSeq = 0;

async function validatePhone() {
    const seq = ++validationSeq;
    if (!phoneNumber.value || !phoneNumber.value.trim()) {
        phoneError.value = "";
        return;
    }
    const sanitizedNumber = sanitizePhoneValue(getFullPhoneNumber());
    const res = await validatePhoneWithServer(
        sanitizedNumber,
        props.field.label || props.field.fieldname
    );
    if (seq !== validationSeq) return;
    if (!res.valid) {
        phoneError.value = res.message || `${props.field.label || "Phone number"} is not valid.`;
    } else {
        phoneError.value = "";
    }
}

// Watch country code changes
const handleCountryChange = (countryCode: string) => {
    const hadError = Boolean(phoneError.value);
    selectedCountryCode.value = countryCode;
    phoneError.value = "";
    validationSeq++;
    updatePhoneValue();
    if (hadError && phoneNumber.value.trim()) {
        validatePhone();
    }
};

function applyInputNormalization(rawValue: string, el: HTMLInputElement | null = phoneInputEl.value) {
    const raw = rawValue ?? "";
    const origCaret = el ? (el.selectionStart ?? raw.length) : raw.length;
    const extracted = extractInternationalPrefix(
        raw,
        availableCountries.value,
        selectedCountryCode.value
    );

    if (extracted.countryCode !== selectedCountryCode.value) {
        selectedCountryCode.value = extracted.countryCode;
    }

    if (el && el.value !== extracted.nationalNumber) {
        el.value = extracted.nationalNumber;
        try {
            if (document.activeElement === el) {
                const nextCaret = extracted.matched
                    ? extracted.nationalNumber.length
                    : raw.slice(0, origCaret).replace(PHONE_DISALLOWED, "").length;
                el.setSelectionRange(nextCaret, nextCaret);
            }
        } catch {
            // Some mobile browsers disallow setSelectionRange during autofill transitions.
        }
    }

    phoneNumber.value = extracted.nationalNumber;
    updatePhoneValue();
    if (phoneError.value) {
        phoneError.value = "";
        validationSeq++;
    }
}

function onNativeInput(event: Event) {
    const el = event.target as HTMLInputElement | null;
    if (!el) return;
    applyInputNormalization(el.value, el);
}

function onNativeBlur(event: FocusEvent) {
    const nextTarget = event.relatedTarget as Node | null;
    if (nextTarget && phoneFieldRef.value?.contains(nextTarget)) {
        return;
    }
    validatePhone();
}

function updateDropdownPosition() {
    const btn = countryButtonRef.value;
    if (!btn || typeof window === "undefined") return;
    const rect = btn.getBoundingClientRect();
    const viewportWidth = window.visualViewport?.width ?? window.innerWidth;
    const viewportHeight = window.visualViewport?.height ?? window.innerHeight;
    const viewportTop = window.visualViewport?.offsetTop ?? 0;
    const viewportLeft = window.visualViewport?.offsetLeft ?? 0;

    const maxDropdownHeight = 240;
    const margin = 12;
    const width = Math.min(264, Math.max(200, viewportWidth - margin * 2));
    const left = Math.min(
        Math.max(margin, rect.left + viewportLeft),
        Math.max(margin, viewportLeft + viewportWidth - width - margin)
    );

    const spaceBelow = viewportTop + viewportHeight - rect.bottom - 8;
    const spaceAbove = rect.top - viewportTop - 8;
    const openUpward = spaceBelow < 180 && spaceAbove > spaceBelow;
    const availableHeight = Math.max(
        120,
        Math.min(maxDropdownHeight, openUpward ? spaceAbove : spaceBelow)
    );

    dropdownStyle.value = {
        position: "fixed",
        left: `${Math.round(left)}px`,
        width: `${Math.round(width)}px`,
        maxHeight: `${Math.round(availableHeight)}px`,
        ...(openUpward
            ? { bottom: `${Math.round(window.innerHeight - rect.top + 4)}px` }
            : { top: `${Math.round(rect.bottom + 4)}px` }),
    };
}

function handleWindowScroll(event: Event) {
    if (
        countryDropdownRef.value &&
        event.target instanceof Node &&
        countryDropdownRef.value.contains(event.target)
    ) {
        return;
    }
    updateDropdownPosition();
}

function handleDropdownKeydown(event: KeyboardEvent) {
    if (event.key === "Escape" && isCountryDropdownOpen.value) {
        isCountryDropdownOpen.value = false;
        countryButtonRef.value?.focus();
    }
}

function attachDropdownListeners() {
    if (typeof window === "undefined") return;
    window.addEventListener("resize", updateDropdownPosition);
    window.addEventListener("scroll", handleWindowScroll, true);
    window.addEventListener("keydown", handleDropdownKeydown);
    window.visualViewport?.addEventListener("resize", updateDropdownPosition);
    window.visualViewport?.addEventListener("scroll", updateDropdownPosition);
}

function detachDropdownListeners() {
    if (typeof window === "undefined") return;
    window.removeEventListener("resize", updateDropdownPosition);
    window.removeEventListener("scroll", handleWindowScroll, true);
    window.removeEventListener("keydown", handleDropdownKeydown);
    window.visualViewport?.removeEventListener("resize", updateDropdownPosition);
    window.visualViewport?.removeEventListener("scroll", updateDropdownPosition);
}

watch(isCountryDropdownOpen, (open) => {
    if (open) {
        updateDropdownPosition();
        attachDropdownListeners();
    } else {
        detachDropdownListeners();
    }
});

function toggleCountryDropdown() {
    if (isFieldDisabled.value) return;
    if (!isCountryDropdownOpen.value) {
        updateDropdownPosition();
        isCountryDropdownOpen.value = true;
    } else {
        isCountryDropdownOpen.value = false;
    }
}

onMounted(() => {
    const root = phoneFieldRef.value;
    const el = root?.querySelector<HTMLInputElement>('input[type="tel"], input');
    if (!el) return;
    phoneInputEl.value = el;
    el.addEventListener("input", onNativeInput);
    el.addEventListener("blur", onNativeBlur);
    el.setAttribute("inputmode", "tel");
    el.setAttribute("autocomplete", "tel");
});

onUnmounted(() => {
    phoneInputEl.value?.removeEventListener("input", onNativeInput);
    phoneInputEl.value?.removeEventListener("blur", onNativeBlur);
    detachDropdownListeners();
});

const handlePhoneNumberChange = (value: string) => {
    applyInputNormalization(value ?? "", phoneInputEl.value);
};
</script>

<template>
    <div
        ref="phoneFieldRef"
        class="flex flex-col gap-2"
        :style="{ '--phone-prefix-padding': prefixPaddingLeft }"
    >
        <div class="relative">
            <FormControl
                :model-value="phoneNumber"
                @update:model-value="handlePhoneNumberChange"
                type="tel"
                inputmode="tel"
                autocomplete="tel"
                :placeholder="defaultPlaceholder"
                :variant="variant as 'outline' | 'subtle' | undefined"
                :description="field.description"
                :disabled="Boolean(disabled || field.disabled)"
                :readonly="Boolean(field.readonly)"
                class="phone-input-with-prefix"
            >
                <template #prefix>
                    <div class="relative flex items-center h-full">
                        <button
                            ref="countryButtonRef"
                            type="button"
                            :disabled="isFieldDisabled"
                            :aria-expanded="isCountryDropdownOpen"
                            aria-haspopup="listbox"
                            :aria-label="`Country code ${selectedCountry?.name || ''} ${selectedCountry?.dialCode || ''}`"
                            @click.stop="toggleCountryDropdown"
                            class="flex items-center gap-1 px-1.5 h-full hover:bg-gray-100 focus:outline-none focus:bg-gray-100 whitespace-nowrap border-r border-gray-300 pr-1.5 mr-1.5 min-w-[78px] touch-manipulation disabled:opacity-60 disabled:cursor-not-allowed"
                        >
                            <span class="text-base leading-none flex-shrink-0">{{
                                selectedCountry?.flag
                            }}</span>
                            <span
                                class="text-sm font-medium text-gray-700 leading-none flex-shrink-0"
                                >{{ selectedCountry?.dialCode }}</span
                            >
                            <div class="flex flex-col ml-auto flex-shrink-0 -my-0.5">
                                <lucide-chevron-up class="w-2.5 h-2.5 text-gray-500" aria-hidden="true" />
                                <lucide-chevron-down class="w-2.5 h-2.5 text-gray-500" aria-hidden="true" />
                            </div>
                        </button>
                    </div>
                </template>
            </FormControl>
        </div>
        <Teleport v-if="isCountryDropdownOpen" to="body">
            <div
                ref="countryDropdownRef"
                role="listbox"
                aria-label="Country code"
                :style="dropdownStyle"
                class="overflow-y-auto bg-white border border-gray-300 rounded-md shadow-lg z-[250] overscroll-contain"
                @click.stop
            >
                <div class="p-1">
                    <button
                        v-for="option in countryOptions"
                        :key="option.value"
                        type="button"
                        role="option"
                        :aria-selected="selectedCountryCode === option.value"
                        @click="
                            handleCountryChange(option.value);
                            isCountryDropdownOpen = false;
                        "
                        class="w-full flex items-center gap-2 px-3 py-2 min-h-[40px] text-left cursor-pointer hover:bg-gray-100 active:bg-gray-100 rounded touch-manipulation"
                        :class="{
                            'bg-blue-50': selectedCountryCode === option.value,
                        }"
                    >
                        <span class="text-lg shrink-0">{{ option.country.flag }}</span>
                        <span class="text-sm font-medium text-gray-700 shrink-0">{{
                            option.country.dialCode
                        }}</span>
                        <span class="text-sm text-gray-600 ml-auto truncate">{{
                            option.country.name
                        }}</span>
                    </button>
                </div>
            </div>
        </Teleport>
        <p v-if="phoneError" class="text-xs text-red-600 mt-0.5 font-medium">{{ phoneError }}</p>
    </div>
</template>

<style scoped>
/* Adjust input padding to account for prefix width */
:deep(.phone-input-with-prefix input) {
    padding-left: var(--phone-prefix-padding, 6rem) !important;
}
</style>
