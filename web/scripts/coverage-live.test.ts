/** GET-only check of recorded job facts through the running same-origin BFF. */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import type { Job } from "../src/lib/api/types";
import { dictionaries } from "../src/lib/locale-store";
import { LocalePreview } from "../src/components/i18n-provider";
import { JobStatusPanel } from "../src/components/job-progress";

it.each(["ru", "kk"] as const)("renders actual partial job coverage in %s without inventing a reason", async (locale) => {
  const base = process.env.WEB_SMOKE_URL || "http://127.0.0.1:3100";
  const id = process.env.WEB_COVERAGE_JOB_ID;
  expect(Boolean(id), "Set WEB_COVERAGE_JOB_ID to an existing partial job; this smoke never creates or reprocesses documents").toBe(true);
  const response = await fetch(`${base}/api/v1/jobs/${encodeURIComponent(id!)}`);
  expect(response.status).toBe(200);
  const job: Job = await response.json();
  expect(job.status).toBe("PARTIALLY_COMPLETED");
  const t = dictionaries[locale];
  const html = renderToStaticMarkup(createElement(LocalePreview, { locale }, createElement(JobStatusPanel, { job, cancelling: false, onCancel: () => {} })));
  expect(html).toContain(t.jobStages.coverageTitle);
  const knownReasons = [...new Set((job.stages ?? []).filter((stage) => stage.status !== "succeeded").map((stage) => {
    const code = stage.error_code;
    return code && Object.hasOwn(t.jobStages.coverageReasons, code) ? t.jobStages.coverageReasons[code as keyof typeof t.jobStages.coverageReasons] : null;
  }).filter(Boolean))];
  if (knownReasons.length) for (const reason of knownReasons) expect(html).toContain(reason);
  else expect(html).toContain(t.jobStages.coverageUnknown);
  for (const code of ["stage_failed", "table_page_cap", "scanned_table_unsupported"]) expect(html).not.toContain(code);
  expect(html).toContain('open=""');
});
