import { describe, expect, it } from "vitest";
import { errorMessage } from "@/utils/errorMessage";

describe("form action error messages", () => {
  it("prefers Frappe validation messages over the API path and exception name", () => {
    const error = Object.assign(new Error("/api/method/publish_form ValidationError"), {
      messages: ["Add Email from the DocType tab.", "Choose a unique form route."],
    });
    expect(errorMessage(error, "Try again.")).toBe("Add Email from the DocType tab.\nChoose a unique form route.");
  });

  it("ignores empty entries and shows each actionable message once", () => {
    expect(errorMessage({ messages: [null, "", " Email is missing. ", "Email is missing."] }, "Try again."))
      .toBe("Email is missing.");
  });

  it("retains a useful network error when the server supplied no validation", () => {
    expect(errorMessage(new Error("Failed to fetch"), "Try again.")).toBe("Failed to fetch");
  });

  it("uses the fallback instead of exposing an API path", () => {
    expect(errorMessage(new Error("/api/method/publish_form ValidationError"), "Please try publishing again."))
      .toBe("Please try publishing again.");
  });

  it("handles a missing or malformed error response", () => {
    for (const error of [null, undefined, {}, { messages: "invalid", message: 42 }]) {
      expect(errorMessage(error, "Please try again.")).toBe("Please try again.");
    }
  });
});
