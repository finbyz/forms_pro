// @vitest-environment jsdom
/// <reference types="node" />
import fs from "node:fs";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createPinia, setActivePinia } from "pinia";
import { createApp, nextTick, reactive } from "vue";
import { extractTrackingMetadata } from "@/utils/tracking";
import { useSubmissionForm } from "@/stores/submissionForm";
import FormBuilderHeader from "@/components/FormBuilderHeader.vue";
import StudioShareEmbed from "@/components/studio/share/StudioShareEmbed.vue";
import ShareEmbedSection from "@/components/form/manage/ShareEmbedSection.vue";

const mockEditStore = reactive<any>({
  isSaving: false,
  isUnsaved: false,
  isPublished: false,
  hasUnpublishedChanges: false,
  formData: { title: "Solar Quote", route: "solar-quote" },
  originalFormData: { name: "FORM-001", route: "solar-quote" },
  publish: vi.fn(),
  unpublish: vi.fn(),
  save: vi.fn(),
});

const mockManageStore = reactive<any>({
  formData: { route: "managed-route" },
  isPublished: true,
});

vi.mock("@/stores/editForm", () => ({
  useEditForm: () => mockEditStore,
}));

vi.mock("@/stores/form/manageForm", () => ({
  useManageForm: () => mockManageStore,
}));

vi.mock("vue-router", () => ({
  useRouter: () => ({
    replace: vi.fn(),
    push: vi.fn(),
    getRoutes: () => [],
    resolve: (p: string) => ({ href: p }),
  }),
}));

const submittedPayloads: Record<string, any>[] = [];

vi.mock("frappe-ui", async (importOriginal) => {
  const actual = await importOriginal<typeof import("frappe-ui")>();
  return {
    ...actual,
    createResource: (opts: any) => {
      const resource: any = {
        data: null,
        loading: false,
        async fetch() {
          if (opts?.url === "forms_pro.api.form.get_form_by_route") {
            const data = {
              name: "FORM-001",
              route: "solar-quote",
              is_published: 1,
              allow_incomplete: 0,
              captcha_enabled: 0,
              fields: [
                { fieldname: "email", label: "Email", fieldtype: "Email", reqd: 0 },
              ],
            };
            resource.data = data;
            opts?.onSuccess?.(data);
            return data;
          }
          if (opts?.url === "forms_pro.api.submission.submit_form_response") {
            const params = opts?.makeParams?.() ?? {};
            submittedPayloads.push(params);
            opts?.onSuccess?.("SUB-001");
            return "SUB-001";
          }
          return null;
        },
        submit: vi.fn(),
      };
      return resource;
    },
  };
});

beforeEach(() => {
  setActivePinia(createPinia());
  submittedPayloads.length = 0;
  mockEditStore.isPublished = false;
  mockEditStore.formData = { title: "Solar Quote", route: "solar-quote" };
  mockEditStore.originalFormData = { name: "FORM-001", route: "solar-quote" };
  mockManageStore.formData = { route: "managed-route" };
  mockManageStore.isPublished = true;
});

afterEach(() => {
  document.body.innerHTML = "";
  window.history.replaceState({}, "", "/");
});

describe("FB-03 tracking extraction and embed script", () => {
  it("extracts page_url, referrer, UTMs and gclid passed to an embedded iframe", () => {
    const meta = extractTrackingMetadata({
      search:
        "?embed=1&page_url=https%3A%2F%2Fmegasol.ch%2Fde%2Fkontakt%3Futm_source%3Dgoogle&referrer=https%3A%2F%2Fwww.google.ch%2F&utm_source=google&utm_medium=cpc&utm_campaign=bipv&utm_term=solar&utm_content=ad1&gclid=xyz123",
      href: "https://erp-uat.megasol.cloud/forms/p/solar-quote?embed=1",
      referrer: "https://megasol.ch/",
      isEmbedded: true,
    });

    expect(meta).toEqual({
      source_url: "https://megasol.ch/de/kontakt?utm_source=google",
      referrer: "https://www.google.ch/",
      utm_source: "google",
      utm_medium: "cpc",
      utm_campaign: "bipv",
      utm_term: "solar",
      utm_content: "ad1",
      gclid: "xyz123",
    });
  });

  it("reads case-insensitive UTMs and falls back to query params inside page_url", () => {
    const meta = extractTrackingMetadata({
      search:
        "?embed=1&page_url=https%3A%2F%2Fstore.megasol.ch%2Fcart%3FUTM_SOURCE%3Dnl%26utm_campaign%3Dspring",
      href: "https://erp-uat.megasol.cloud/forms/p/solar-quote?embed=1",
      referrer: "https://store.megasol.ch/",
      isEmbedded: true,
    });

    expect(meta).toEqual({
      source_url: "https://store.megasol.ch/cart?UTM_SOURCE=nl&utm_campaign=spring",
      utm_source: "nl",
      utm_campaign: "spring",
    });
  });

  it("falls back to window location and document referrer for standalone forms and rejects unsafe URLs", () => {
    const standalone = extractTrackingMetadata({
      search: "?utm_source=email",
      href: "https://forms.megasol.ch/forms/p/solar-quote?utm_source=email",
      referrer: "https://megasol.ch/",
      isEmbedded: false,
    });
    expect(standalone).toEqual({
      source_url: "https://forms.megasol.ch/forms/p/solar-quote?utm_source=email",
      referrer: "https://megasol.ch/",
      utm_source: "email",
    });

    const unsafe = extractTrackingMetadata({
      search: "?embed=1&page_url=javascript:alert(1)&referrer=data:text/html,x",
      href: "https://forms.megasol.ch/forms/p/solar-quote",
      referrer: "",
      isEmbedded: true,
    });
    expect(unsafe).toEqual({
      source_url: "https://forms.megasol.ch/forms/p/solar-quote",
    });
  });

  it("EMBED_JS forwards host page URL, referrer, and UTM params on iframe src", () => {
    const embedPy = fs.readFileSync(
      path.resolve(__dirname, "../../../forms_pro/api/v1/public/embed.py"),
      "utf-8"
    );
    const match = embedPy.match(/EMBED_JS = """([\s\S]*?)"""/);
    expect(match).not.toBeNull();
    const embedJs = match![1];

    window.history.replaceState(
      {},
      "",
      "/de/produkte?utm_source=google&UTM_MEDIUM=cpc&utm_campaign=solarcolor&gclid=abc999"
    );
    Object.defineProperty(document, "referrer", {
      value: "https://www.google.com/",
      configurable: true,
    });

    const container = document.createElement("div");
    container.setAttribute("data-forms-pro", "solar-quote");
    document.body.appendChild(container);

    const script = document.createElement("script");
    script.setAttribute("data-route", "solar-quote");
    script.setAttribute("data-base", "https://erp-uat.megasol.cloud/");
    document.body.appendChild(script);

    // Run EMBED_JS in jsdom; last script tag fallback picks `script`.
    new Function(embedJs)();

    const iframe = container.querySelector("iframe");
    expect(iframe).not.toBeNull();
    const iframeUrl = new URL(iframe!.src);
    expect(iframeUrl.origin).toBe("https://erp-uat.megasol.cloud");
    expect(iframeUrl.pathname).toBe("/forms/p/solar-quote");
    expect(iframeUrl.searchParams.get("embed")).toBe("1");
    expect(iframeUrl.searchParams.get("page_url")).toBe(window.location.href);
    expect(iframeUrl.searchParams.get("referrer")).toBe("https://www.google.com/");
    expect(iframeUrl.searchParams.get("utm_source")).toBe("google");
    expect(iframeUrl.searchParams.get("utm_medium")).toBe("cpc");
    expect(iframeUrl.searchParams.get("utm_campaign")).toBe("solarcolor");
    expect(iframeUrl.searchParams.get("gclid")).toBe("abc999");
  });

  it("submissionForm sends embedded page URL and UTM metadata on submit", async () => {
    window.history.replaceState(
      {},
      "",
      "/forms/p/solar-quote?embed=1&page_url=https%3A%2F%2Fmegasol.ch%2Fbipv&referrer=https%3A%2F%2Fgoogle.ch%2F&utm_source=google&utm_medium=cpc&utm_campaign=bipv_2026&gclid=gcl123"
    );
    const store = useSubmissionForm();
    await store.initialize("solar-quote");
    store.fields.email = "lead@example.com";
    await store.submitForm();

    expect(submittedPayloads).toHaveLength(1);
    expect(submittedPayloads[0].metadata).toEqual({
      source_url: "https://megasol.ch/bipv",
      referrer: "https://google.ch/",
      utm_source: "google",
      utm_medium: "cpc",
      utm_campaign: "bipv_2026",
      gclid: "gcl123",
      // FB-22: the language the form was shown in goes with the submission.
      language: expect.any(String),
    });
  });
});

describe("FB-03 Share & Embed tab in form editor", () => {
  it("shows the Share & Embed tab in FormBuilderHeader and emits updates when clicked", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);

    const updates: string[] = [];
    const app = createApp(FormBuilderHeader, {
      activeTab: "Build",
      "onUpdate:activeTab": (val: string) => updates.push(val),
    });
    app.mount(container);
    await nextTick();

    const buttons = Array.from(container.querySelectorAll("nav button"));
    const shareButton = buttons.find((btn) => btn.textContent?.trim() === "Share & Embed") as HTMLElement | undefined;
    expect(shareButton).toBeDefined();
    shareButton!.click();
    expect(updates).toEqual(["Share & Embed"]);
    app.unmount();
  });

  it("renders StudioShareEmbed using editForm state and warns while unpublished", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);

    const app = createApp(StudioShareEmbed);
    app.mount(container);
    await nextTick();

    expect(container.textContent).toContain("/forms/p/solar-quote");
    expect(container.textContent).toContain('data-route="solar-quote"');
    expect(container.textContent).toContain("forms_pro.api.v1.public.get_embed_script");
    expect(container.textContent).toContain("currently unpublished");

    mockEditStore.isPublished = true;
    await nextTick();
    expect(container.textContent).not.toContain("currently unpublished");
    app.unmount();
  });

  it("keeps ShareEmbedSection working from ManageForm without explicit props", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);

    const app = createApp(ShareEmbedSection);
    app.mount(container);
    await nextTick();

    expect(container.textContent).toContain("/forms/p/managed-route");
    expect(container.textContent).not.toContain("currently unpublished");
    app.unmount();
  });
});
