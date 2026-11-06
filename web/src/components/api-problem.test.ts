import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { ApiError } from "@/lib/api/client";
import { ApiProblem } from "./api-problem";

it("explains how to resolve missing or mismatched API authentication", () => {
  const html = renderToStaticMarkup(createElement(ApiProblem, {
    error: new ApiError(401, { status: 401, title: "Authentication required", detail: "Missing or invalid bearer token" }),
  }));
  expect(html).toContain('role="alert"');
  expect(html).toContain("QURYLYS_API_TOKEN");
  expect(html).toContain("Next.js");
  expect(html).toContain("перезапустите");
});

import { describe } from "vitest";
import { LocalePreview } from "./i18n-provider";

describe.each(["ru", "kk"] as const)("%s problem rendering", (locale) => {
  it("localizes a duplicate while preserving its existing-document link", () => {
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(ApiProblem, {
      error: new ApiError(409, { status: 409, title: "Duplicate document", detail: "File already uploaded", type: "https://qurylys.local/errors/duplicate", existing_id: "existing/doc" }),
    })));
    expect(html).not.toMatch(/Duplicate document|File already uploaded/);
    expect(html).toContain('/analyzer?document=existing%2Fdoc');
    expect(html).toContain(locale === "ru" ? "уже загружен" : "жүктелген");
  });
  it("hides raw validation details and irrelevant PDF advice", () => {
    const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(ApiProblem, {
      error: new ApiError(422, { status: 422, title: "Validation error", detail: "Value is not a valid decimal", errors: [{ loc: ["body", "value"], msg: "Input should be a decimal" }] }),
    })));
    expect(html).not.toMatch(/Validation error|decimal|PDF/);
    expect(html).toContain(locale === "ru" ? "Значение" : "Мән");
  });
});
