import { describe, expect, it } from "vitest";
import { ApiError } from "./api/client";
import {
  chatErrorKind,
  citationEvidence,
  citationHref,
  citationLocation,
  publicAnswer,
  warningText,
} from "./chat";
import type { Citation } from "./api/chat-types";
import type { DocumentPage } from "./api/types";
import { scalePdfBbox } from "./bbox";
import { dictionaries } from "./locale-store";

const citation: Citation = {
  ref: "S1",
  kind: "document",
  document_id: "doc/a b",
  page_no: 2,
  bbox: [10.5, 20, 110, 80],
};
const pages: DocumentPage[] = [
  {
    page_no: 2,
    width: 842,
    height: 595,
    rotation: 90,
    has_text_layer: true,
    is_probably_scanned: false,
  },
];
describe("chat citation mapping to the existing PDF overlay", () => {
  it("round-trips encoded document IDs, one-based pages and PDF point coordinates", () => {
    const href = citationHref(citation)!;
    expect(href).toBe(
      "/analyzer?document=doc%2Fa+b&page=2&bbox=10.5%2C20%2C110%2C80",
    );
    const params = new URL(href, "http://localhost:3101").searchParams;
    expect(params.get("document")).toBe("doc/a b");
    const evidence = citationEvidence(citationLocation(params), pages)!;
    expect(evidence).toEqual({
      page: 2,
      bbox: citation.bbox,
      pageWidth: 842,
      pageHeight: 595,
    });
    expect(
      scalePdfBbox(evidence.bbox, evidence.pageWidth, evidence.pageHeight, 421),
    ).toEqual({ left: 5.25, top: 10, width: 49.75, height: 30 });
  });
  it("does not invent geometry for document metadata or norms", () => {
    expect(citationHref({ ...citation, page_no: null, bbox: null })).toBe(
      "/analyzer?document=doc%2Fa+b",
    );
    expect(citationHref({ ...citation, kind: "norm" })).toBeUndefined();
    expect(citationHref({ ...citation, document_id: null })).toBeUndefined();
    expect(citationEvidence({ page: 2, bbox: [1, 2, 3, 4] })).toBeUndefined();
  });
  it.each(["", "0", "-1", "2.5", "NaN", "Infinity"])(
    "rejects invalid page %s",
    (page) => {
      expect(
        citationLocation(new URLSearchParams({ page, bbox: "1,2,3,4" })),
      ).toEqual({});
    },
  );
  it.each([
    "1,2,3",
    "1,,3,4",
    "1,2,NaN,4",
    "1,2,Infinity,4",
    "-1,2,3,4",
    "4,2,3,4",
    "1,4,3,2",
  ])("ignores malformed bbox %s but retains page navigation", (bbox) => {
    expect(citationLocation(new URLSearchParams({ page: "2", bbox }))).toEqual({
      page: 2,
    });
  });
  it("rejects out-of-page boxes and uses actual page dimensions without double rotation", () => {
    expect(
      citationEvidence({ page: 2, bbox: [0, 0, 843, 80] }, pages),
    ).toBeUndefined();
    expect(
      citationEvidence({ page: 2, bbox: [0, 0, 800, 80] }, pages)?.pageWidth,
    ).toBe(842);
  });
});
describe("problem mapping", () => {
  it.each([
    [503, "model-not-configured", "setup"],
    [429, "budget-exceeded", "budget"],
    [503, "model-unavailable", "unavailable"],
    [500, "model-not-configured", "other"],
    [503, "http-503", "other"],
  ])("maps %s %s to %s", (status, slug, expected) => {
    expect(
      chatErrorKind(
        new ApiError(status as number, {
          status: status as number,
          title: "problem",
          type: `https://qurylys.local/errors/${slug}`,
        }),
      ),
    ).toBe(expected);
  });
  it("does not mislabel an unrelated 503 or network error as missing model setup", () => {
    expect(
      chatErrorKind(new ApiError(503, { status: 503, title: "down" })),
    ).toBe("other");
    expect(chatErrorKind(new TypeError("Failed to fetch"))).toBe("other");
  });
});
describe("public answer and warning notices", () => {
  it("removes private reasoning tags, including an unterminated block", () => {
    expect(
      publicAnswer(
        "<think>private</think>Public [S1]<ANALYSIS>secret</ANALYSIS><reasoning>unfinished",
      ),
    ).toBe("Public [S1]");
  });
  it.each([
    ["ungrounded_numbers:42,99", "Непроверенные числа"],
    ["unknown_citation_ref:S99", "Неизвестные ссылки"],
    ["document_contains_instruction_like_text", "похожий на инструкции"],
    ["synthetic_data", "Синтетические данные"],
  ])("explains %s", (warning, label) =>
    expect(warningText(warning)).toContain(label),
  );
  it("keeps unknown warning codes visible", () =>
    expect(warningText("new_warning:detail")).toBe("Другое предупреждение: detail"));
});


describe.each(["ru", "kk"] as const)("%s live assistant warnings", (locale) => {
  it.each(["grounding_retry", "no_tool_evidence", "answer_without_citations", "tool_name_as_citation:calculate_boq_line", "unknown_citation_ref:S99", "timeout"])("explains %s without the generic fallback", (code) => {
    const dictionary = dictionaries[locale];
    const text = warningText(code, dictionary, locale);
    expect(text).not.toContain(dictionary.ui.unknownWarning);
    expect(text).not.toContain(code.split(":")[0]);
    if (code.includes(":")) expect(text).toContain(code.split(":")[1]);
  });
});
