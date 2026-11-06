import type { ResearchAnalysis } from "../research-types";

/** Synthetic v2 snapshot for previews/tests only; mock execution has no measured scores. */
export const researchAnalysisMock: ResearchAnalysis = {
  run_id: "synthetic-v2", analysis_run_ids: ["synthetic-analysis-v2"],
  is_pilot: true, label: "SYNTHETIC PILOT · analysis v2",
  scoring_version: "1.2.0", analysis_plan_sha256: "a".repeat(64),
  code_commit: "c0e3707", created_at: "2026-11-06T00:00:00Z",
  variants: ["ALL", "EXCL_INFRA"], // Sensitivity variants are discovered in persisted rows.
  condition_accuracy: ["ALL", "EXCL_INFRA", "ALL_BOQ5", "EXCL_INFRA_BOQ5"].flatMap((analysis_variant) =>
    (analysis_variant.endsWith("_BOQ5") ? ["boq"] : ["contract", "boq"]).flatMap((doc_type) =>
      ["RU_S", "RU_V", "KZ_S", "KZ_V", "MIX_S", "MIX_V"].map((condition) => ({
        analysis_variant, doc_type, condition, field_name: "__macro__", n_docs: "2",
        accuracy: "0.75", ci_low: "0.5", ci_high: "1",
      })))),
  contrasts: ["ALL", "EXCL_INFRA", "ALL_BOQ5", "EXCL_INFRA_BOQ5"].flatMap((analysis_variant) =>
    (analysis_variant.endsWith("_BOQ5") ? ["boq"] : ["contract", "boq"]).flatMap((doc_type) =>
      ["S1", "S2", "S3", "C1", "C2", "C3", "X1", "X2", "X3", "X4"].map((contrast_id) => ({
        analysis_variant, doc_type, contrast_id,
        family: analysis_variant.endsWith("_BOQ5") ? "sensitivity" : contrast_id.startsWith("S") ? "primary" : contrast_id.startsWith("C") ? "secondary" : "exploratory",
        field_name: "__macro__", estimate_pp: "-12.345678901234", ci_low_pp: "-25", ci_high_pp: "0",
        B: "2000", bootstrap_seed: "1152921504606846975", p_boot: "0.5", p_holm: "",
        decision: analysis_variant.endsWith("_BOQ5") ? "" : "pilot_not_confirmatory",
        n_docs: "2", n_neg: "1", n_zero: "1", n_pos: "0",
      })))),
};
