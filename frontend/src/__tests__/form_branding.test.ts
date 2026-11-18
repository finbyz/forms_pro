// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { createApp, nextTick } from "vue";
import BuiltByBadge from "@/components/submission/BuiltByBadge.vue";
import { loadFormStylesheet, safeWebUrl } from "@/utils/formStylesheet";
import { parseMappingWarnings } from "@/utils/mappingWarnings";

afterEach(() => {
  document.head.querySelectorAll("[data-forms-pro-stylesheet]").forEach((link) => link.remove());
  document.body.innerHTML = "";
});

describe("public form branding", () => {
  it("loads a website stylesheet inside the form document and removes it on cleanup", () => {
    const cleanup = loadFormStylesheet("https://example.com/forms.css");
    const link = document.head.querySelector<HTMLLinkElement>("[data-forms-pro-stylesheet]");
    expect(link?.rel).toBe("stylesheet");
    expect(link?.href).toBe("https://example.com/forms.css");
    cleanup();
    expect(document.head.querySelector("[data-forms-pro-stylesheet]")).toBeNull();
  });

  it("does not remove a newer form's stylesheet when the old form is cleaned up", () => {
    const oldCleanup = loadFormStylesheet("https://example.com/old.css");
    const newCleanup = loadFormStylesheet("https://example.com/new.css");
    oldCleanup();
    expect(document.head.querySelectorAll("[data-forms-pro-stylesheet]")).toHaveLength(1);
    expect(document.head.querySelector<HTMLLinkElement>("link")?.href).toContain("new.css");
    newCleanup();
  });

  it.each(["javascript:alert(1)", "data:text/css,body{}", "//example.com/style.css", "https://user:pass@example.com"])("rejects unsafe or incomplete links: %s", (url) => {
    expect(safeWebUrl(url)).toBe("");
    loadFormStylesheet(url);
    expect(document.head.querySelector("[data-forms-pro-stylesheet]")).toBeNull();
  });

  it("reports a failed stylesheet without preventing the form from rendering", () => {
    let failed = false;
    const cleanup = loadFormStylesheet("https://example.com/missing.css", () => { failed = true; });
    document.head.querySelector("link")?.dispatchEvent(new Event("error"));
    expect(failed).toBe(true);
    cleanup();
  });

  it("renders the configured watermark text and link without hardcoded vendor text", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    const app = createApp(BuiltByBadge, { label: "Made by Megasol", href: "https://megasol.ch" });
    app.mount(container);
    await nextTick();
    expect(container.textContent).toContain("Made by Megasol");
    expect(container.textContent).not.toContain("FinByz");
    expect(container.querySelector("a")?.hostname).toBe("megasol.ch");
    app.unmount();
  });

  it("renders a text-only watermark when no safe link is configured", () => {
    const container = document.createElement("div");
    const app = createApp(BuiltByBadge, { label: "Megasol", href: "javascript:alert(1)" });
    app.mount(container);
    expect(container.querySelector("a")).toBeNull();
    expect(container.textContent).toBe("Megasol");
    app.unmount();
  });

  it("reads stored warnings and safely handles legacy submissions", () => {
    expect(parseMappingWarnings(undefined)).toEqual([]);
    expect(parseMappingWarnings("invalid")).toEqual([]);
    expect(parseMappingWarnings('[{"fieldname":"notes","message":"Not mapped"}]')).toHaveLength(1);
    expect(parseMappingWarnings([null, { label: "bad" }])).toEqual([]);
  });
});
