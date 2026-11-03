import { describe, expect, it } from "vitest";
import { JOB_STATUSES } from "./api/types";
import { JOB_BADGES } from "./status";
describe("job status badges", () => {
  it("covers the eight API states exactly", () =>
    expect(Object.keys(JOB_BADGES).sort()).toEqual([...JOB_STATUSES].sort()));
  it.each(JOB_STATUSES)(
    "%s has a readable label and semantic tone",
    (status) => {
      expect(JOB_BADGES[status].label.length).toBeGreaterThan(3);
      expect(["neutral", "info", "success", "warning", "danger"]).toContain(
        JOB_BADGES[status].tone,
      );
    },
  );
  it("keeps failures and partial completion distinct from success", () => {
    expect(JOB_BADGES.FAILED.tone).toBe("danger");
    expect(JOB_BADGES.PARTIALLY_COMPLETED.tone).toBe("warning");
    expect(JOB_BADGES.COMPLETED.tone).toBe("success");
  });
});
