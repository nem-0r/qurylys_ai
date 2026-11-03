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
  expect(html).toContain("NEXT_PUBLIC_API_TOKEN");
  expect(html).toContain("QURYLYS_API_TOKEN");
  expect(html).toContain("пересоберите");
});
