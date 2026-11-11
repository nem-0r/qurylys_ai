import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

describe("annotation guidelines copy", () => {
  it("public/docs copy equals docs/ANNOTATION_GUIDELINES.md (run `npm run sync:guidelines`)", () => {
    const source = readFileSync(resolve(__dirname, "../../../docs/ANNOTATION_GUIDELINES.md"), "utf8");
    const served = readFileSync(resolve(__dirname, "../../public/docs/ANNOTATION_GUIDELINES.md"), "utf8");
    expect(served).toBe(source);
  });
});
