import { describe, expect, it } from "vitest";
import { fieldFlagBadges } from "./field-flags";
import { findingCopy, findingRuleLabel } from "./finding-copy";

describe("field flag badges", () => {
  it("localizes the three review flags in RU and KK", () => {
    const flags = ["ocr_low_quality", "amount_words_mismatch", "needs_review", "amount_words_value:5", "match:fuzzy"];
    expect(fieldFlagBadges({ flags }, "ru").map((b) => b.text)).toEqual([
      "Низкое качество скана — проверьте по оригиналу",
      "Сумма прописью не совпадает с цифрами",
      "Найдено с учётом ошибок OCR",
    ]);
    const kk = fieldFlagBadges({ flags }, "kk");
    expect(kk).toHaveLength(3);
    expect(kk.every((b) => /[ӘәҒғҚқҢңӨөҰұҮүҺһІі]/.test(b.text))).toBe(true);
  });
  it("treats folded like fuzzy, shows it once, and ignores unknown or missing flags", () => {
    expect(fieldFlagBadges({ flags: ["match:folded", "match:fuzzy"] }, "ru")).toHaveLength(1);
    expect(fieldFlagBadges({ flags: ["homoglyph_suspected", "x"] }, "ru")).toEqual([]);
    expect(fieldFlagBadges({}, "ru")).toEqual([]);
  });
  it.each(["ru", "kk"] as const)("has finding copy and labels for the new rules (%s)", (locale) => {
    for (const id of ["contract.amount_words_mismatch.v1", "field.ocr_low_quality.v1", "field.fuzzy_match.v1"]) {
      expect(findingCopy({ rule_id: id, explanation: "server" }, locale).known).toBe(true);
      expect(findingRuleLabel(id, locale)).not.toContain(id);
    }
  });
});
