import { describe, expect, it } from "vitest";
import { topicNames } from "@/utils/subscriptionTopics";

describe("topicNames (FB-28)", () => {
    it("reads plain names", () => {
        expect(topicNames(["Marketing E-Mails", "Stammtisch Newsletter"])).toEqual([
            "Marketing E-Mails",
            "Stammtisch Newsletter",
        ]);
    });
    it("reads {name} rows, never [object Object]", () => {
        const out = topicNames([{ name: "Marketing E-Mails" }, { name: "Pressemitteilungen" }]);
        expect(out).toEqual(["Marketing E-Mails", "Pressemitteilungen"]);
        expect(out.join("\n")).not.toContain("[object Object]");
    });
    it("ignores junk", () => {
        expect(topicNames(null)).toEqual([]);
        expect(topicNames([null, {}, { name: "" }, "A"])).toEqual(["A"]);
    });
});
