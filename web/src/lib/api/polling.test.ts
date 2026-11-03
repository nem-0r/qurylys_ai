import { describe, expect, it } from "vitest";
import { jobPollInterval } from "./polling";
import { JOB_STATUSES, type Job } from "./types";
describe("job polling", () => {
  it.each(JOB_STATUSES)("handles %s", (status) => {
    const interval = jobPollInterval({ status } as Job, 1);
    expect(interval).toBe(
      ["COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED"].includes(
        status,
      )
        ? false
        : 1000,
    );
  });
  it("backs off with a cap and polls before first response", () => {
    expect(jobPollInterval(undefined, 0)).toBe(1000);
    expect(jobPollInterval(undefined, 3)).toBe(4000);
    expect(jobPollInterval(undefined, 100)).toBe(30000);
  });
});
