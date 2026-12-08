import { describe, expect, it } from "vitest";
import { apiErrorCopy, apiValidationCopy } from "./api-error-copy";

describe.each(["ru", "kk"] as const)("%s API error presentation", (locale) => {
  it.each([
    ["E_CORRUPT_PDF", "corrupt-pdf"], ["E_ENCRYPTED", "encrypted-pdf"],
    ["E_ENCRYPTED_PDF", "encrypted-pdf"], ["E_DUPLICATE", "duplicate"],
    ["E_UNSUPPORTED_FORMAT", "unsupported-format"], ["E_TOO_LARGE", "too-large"],
  ])("recognizes %s by code and URI", (code, slug) => {
    const byCode = apiErrorCopy({ status: 422, title: "Raw English", code }, locale);
    expect(byCode).toEqual(apiErrorCopy({ status: 422, title: "Raw English", type: `https://qurylys.local/errors/${slug}` }, locale));
    expect(byCode).not.toContain("Raw English");
    expect(byCode).not.toEqual(apiErrorCopy({ status: 422, title: "Raw English" }, locale));
  });
  it("explains review conflicts without PDF hints or server detail", () => {
    const message = apiErrorCopy({ status: 409, title: "Finding conflict", detail: "The finding was changed since you loaded it", type: "https://qurylys.local/errors/finding-conflict" }, locale);
    expect(message).not.toMatch(/PDF|Finding|finding/);
    expect(message).toContain(locale === "ru" ? "Обновите" : "жаңартыңыз");
  });
  it("handles annotation validation entries without a request location", () => {
    expect(apiValidationCopy({ field_name: "contract_number", code: "evidence-page", message: "Internal diagnostic" }, locale)).toBe(locale === "ru" ? "Поле запроса: проверьте значение." : "Сұрау өрісі: мәнін тексеріңіз.");
  });
  it("does not expose unknown errors or arbitrary location strings", () => {
    expect(apiErrorCopy({ status: 503, title: "Private exception", detail: "secret" }, locale)).not.toMatch(/Private|secret/);
    expect(apiValidationCopy({ loc: ["body", "private-field"], msg: "Value is not valid decimal" }, locale)).not.toMatch(/private|Value|decimal/);
    expect(apiValidationCopy({ loc: ["body", "value"], msg: "Value is not valid decimal" }, locale)).toContain(locale === "ru" ? "Значение" : "Мән");
  });
});
