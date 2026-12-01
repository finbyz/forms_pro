// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createApp, defineComponent, h, nextTick, ref } from "vue";
import {
  extractInternationalPrefix,
  formatFullPhoneNumber,
  getPhonePlaceholder,
  parseStoredPhoneNumber,
  sanitizePhoneValue,
  type PhoneCountry,
} from "@/utils/phone";

const validatePhoneMock = vi.fn();

vi.mock("@/utils/phone_validation", () => ({
  validatePhoneWithServer: (...args: any[]) => validatePhoneMock(...args),
}));

import Phone from "@/components/fields/Phone.vue";

const COUNTRIES: PhoneCountry[] = [
  { code: "CH", dialCode: "+41", name: "Switzerland", flag: "🇨🇭" },
  { code: "DE", dialCode: "+49", name: "Germany", flag: "🇩🇪" },
  { code: "US", dialCode: "+1", name: "United States", flag: "🇺🇸" },
  { code: "CA", dialCode: "+1", name: "Canada", flag: "🇨🇦" },
  { code: "FI", dialCode: "+358", name: "Finland", flag: "🇫🇮" },
  { code: "IN", dialCode: "+91", name: "India", flag: "🇮🇳" },
];

const activeUnmounts: Array<() => void> = [];

beforeEach(() => {
  validatePhoneMock.mockReset();
  validatePhoneMock.mockResolvedValue({ valid: true });
});

afterEach(() => {
  while (activeUnmounts.length > 0) {
    activeUnmounts.pop()?.();
  }
  document.body.innerHTML = "";
  vi.restoreAllMocks();
});

function mountPhone(options: {
  initialValue?: string;
  field?: Record<string, any>;
  disabled?: boolean;
} = {}) {
  const model = ref(options.initialValue ?? "");
  const container = document.createElement("div");
  document.body.appendChild(container);

  const Wrapper = defineComponent({
    setup() {
      return () =>
        h(Phone, {
          field: {
            fieldname: "phone",
            label: "Phone",
            fieldtype: "Phone",
            ...options.field,
          },
          disabled: options.disabled ?? false,
          modelValue: model.value,
          "onUpdate:modelValue": (val: string) => {
            model.value = val;
          },
        });
    },
  });

  const app = createApp(Wrapper);
  app.mount(container);
  const unmount = () => app.unmount();
  activeUnmounts.push(unmount);

  return {
    container,
    model,
    input: () => container.querySelector<HTMLInputElement>("input[type='tel']")!,
    countryButton: () => container.querySelector<HTMLButtonElement>("button[aria-haspopup='listbox']")!,
    unmount,
  };
}

describe("FB-05 phone formatting helpers", () => {
  it("uses Swiss format by default and country-matched examples when switched", () => {
    expect(getPhonePlaceholder("CH")).toBe("Example: 79 123 45 67");
    expect(getPhonePlaceholder("CH")).not.toContain("081234");
    expect(getPhonePlaceholder("DE")).toBe("Example: 1512 3456789");
    expect(getPhonePlaceholder("FR")).toBe("Example: 6 12 34 56 78");
    expect(getPhonePlaceholder("CH", "Custom Hint")).toBe("Custom Hint");
  });

  it("extracts + and 00 international prefixes from mobile autofill/paste", () => {
    expect(extractInternationalPrefix("+41 79 123 45 67", COUNTRIES, "CH")).toEqual({
      countryCode: "CH",
      nationalNumber: "79 123 45 67",
      matched: true,
    });

    expect(extractInternationalPrefix("0041 79 123 45 67", COUNTRIES, "CH")).toEqual({
      countryCode: "CH",
      nationalNumber: "79 123 45 67",
      matched: true,
    });

    expect(extractInternationalPrefix("+49 171 1234567", COUNTRIES, "CH")).toEqual({
      countryCode: "DE",
      nationalNumber: "171 1234567",
      matched: true,
    });

    expect(extractInternationalPrefix("+1 416 555 0123", COUNTRIES, "CA")).toEqual({
      countryCode: "CA",
      nationalNumber: "416 555 0123",
      matched: true,
    });
  });

  it("does not double-prepend dial codes for unlisted + prefixes and parses stored values safely", () => {
    expect(formatFullPhoneNumber("+41", "+420 123456789")).toBe("+420 123456789");
    expect(sanitizePhoneValue("+41 79 ")).toBe("+41-79");
    expect(parseStoredPhoneNumber("+41-79 123 45 67", COUNTRIES)).toEqual({
      countryCode: "CH",
      nationalNumber: "79 123 45 67",
    });
  });
});

describe("FB-05 Phone.vue Swiss placeholder and mobile phone behavior", () => {
  it("defaults to Switzerland (+41) with Swiss placeholder and tel/autofill attributes", async () => {
    const mounted = mountPhone();
    await nextTick();

    const input = mounted.input();
    expect(mounted.countryButton().textContent).toContain("+41");
    expect(input.getAttribute("placeholder")).toBe("Example: 79 123 45 67");
    expect(input.getAttribute("type")).toBe("tel");
    expect(input.getAttribute("inputmode")).toBe("tel");
    expect(input.getAttribute("autocomplete")).toBe("tel");

    mounted.unmount();
  });

  it("respects a custom field.placeholder when configured", async () => {
    const mounted = mountPhone({ field: { placeholder: "079 000 00 00" } });
    await nextTick();

    expect(mounted.input().getAttribute("placeholder")).toBe("079 000 00 00");

    mounted.unmount();
  });

  it("keeps spaces intact while typing Swiss numbers sequentially", async () => {
    const mounted = mountPhone();
    await nextTick();

    const input = mounted.input();
    input.value = "79 ";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    await nextTick();

    expect(input.value).toBe("79 ");
    expect(mounted.model.value).toBe("+41-79");

    input.value = "79 123 45 67";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    await nextTick();

    expect(input.value).toBe("79 123 45 67");
    expect(mounted.model.value).toBe("+41-79 123 45 67");

    mounted.unmount();
  });

  it("normalizes pasted or mobile-autofilled +41 and +49 numbers without doubling +41", async () => {
    const mounted = mountPhone();
    await nextTick();

    const input = mounted.input();
    input.value = "+41 79 123 45 67";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    await nextTick();

    expect(mounted.countryButton().textContent).toContain("+41");
    expect(input.value).toBe("79 123 45 67");
    expect(mounted.model.value).toBe("+41-79 123 45 67");

    input.value = "+49 171 1234567";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    await nextTick();

    expect(mounted.countryButton().textContent).toContain("+49");
    expect(input.value).toBe("171 1234567");
    expect(input.getAttribute("placeholder")).toBe("Example: 1512 3456789");
    expect(mounted.model.value).toBe("+49-171 1234567");

    input.value = "0041 79 123 45 67";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    await nextTick();

    expect(mounted.countryButton().textContent).toContain("+41");
    expect(input.value).toBe("79 123 45 67");
    expect(input.getAttribute("placeholder")).toBe("Example: 79 123 45 67");
    expect(mounted.model.value).toBe("+41-79 123 45 67");

    mounted.unmount();
  });

  it("opens country dropdown upward near bottom of mobile screen and closes on Escape", async () => {
    Object.defineProperty(window, "innerWidth", { value: 375, configurable: true });
    Object.defineProperty(window, "innerHeight", { value: 500, configurable: true });

    const mounted = mountPhone();
    await nextTick();

    vi.spyOn(mounted.countryButton(), "getBoundingClientRect").mockReturnValue({
      top: 430,
      bottom: 460,
      left: 16,
      right: 96,
      width: 80,
      height: 30,
      x: 16,
      y: 430,
      toJSON: () => ({}),
    } as DOMRect);

    mounted.countryButton().click();
    await nextTick();

    const listbox = document.body.querySelector<HTMLElement>("[role='listbox']");
    expect(listbox).not.toBeNull();
    expect(listbox!.style.bottom).toBe("74px");
    expect(listbox!.style.top).toBe("");

    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await nextTick();
    expect(document.body.querySelector("[role='listbox']")).toBeNull();

    mounted.unmount();
  });

  it("strips disallowed letters from the DOM and emitted value", async () => {
    const mounted = mountPhone({ initialValue: "+41-79" });
    await nextTick();

    const input = mounted.input();
    input.value = "79k";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    await nextTick();

    expect(input.value).toBe("79");
    expect(mounted.model.value).toBe("+41-79");

    mounted.unmount();
  });

  it("teleports country dropdown outside overflow-hidden containers and clamps to mobile width", async () => {
    Object.defineProperty(window, "innerWidth", { value: 360, configurable: true });
    Object.defineProperty(window, "innerHeight", { value: 640, configurable: true });

    const mounted = mountPhone();
    await nextTick();

    mounted.countryButton().click();
    await nextTick();
    await nextTick();

    const listbox = document.body.querySelector<HTMLElement>("[role='listbox']");
    expect(listbox).not.toBeNull();
    expect(mounted.container.querySelector("[role='listbox']")).toBeNull();
    expect(parseInt(listbox!.style.width, 10)).toBeLessThanOrEqual(336);

    const germanyOption = Array.from(listbox!.querySelectorAll("button[role='option']")).find((btn) =>
      btn.textContent?.includes("Germany")
    ) as HTMLButtonElement | undefined;
    expect(germanyOption).toBeDefined();
    germanyOption!.click();
    await nextTick();

    expect(mounted.countryButton().textContent).toContain("+49");
    expect(document.body.querySelector("[role='listbox']")).toBeNull();

    mounted.unmount();
  });

  it("clears and re-validates error when country changes and disables country picker when disabled", async () => {
    validatePhoneMock
      .mockResolvedValueOnce({ valid: false, message: "Invalid for CH" })
      .mockResolvedValueOnce({ valid: true });

    const mounted = mountPhone({ initialValue: "+41-171 1234567" });
    await nextTick();

    mounted.input().dispatchEvent(new FocusEvent("blur"));
    await nextTick();
    await vi.waitFor(() => {
      expect(mounted.container.textContent).toContain("Invalid for CH");
    });

    mounted.countryButton().click();
    await nextTick();
    await nextTick();

    const germanyOption = Array.from(
      document.body.querySelectorAll<HTMLButtonElement>("[role='option']")
    ).find((btn) => btn.textContent?.includes("Germany"))!;
    germanyOption.click();
    await nextTick();

    await vi.waitFor(() => {
      expect(mounted.container.textContent).not.toContain("Invalid for CH");
    });
    expect(validatePhoneMock).toHaveBeenLastCalledWith("+49-171 1234567", "Phone");
    mounted.unmount();

    const disabledMount = mountPhone({ disabled: true });
    await nextTick();
    expect(disabledMount.countryButton().disabled).toBe(true);
    disabledMount.countryButton().click();
    await nextTick();
    expect(document.body.querySelector("[role='listbox']")).toBeNull();
    disabledMount.unmount();
  });
});
