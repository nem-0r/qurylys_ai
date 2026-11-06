import type { ChatRequest } from "../chat-types";
import { syntheticChat } from "./chat";
import { validationMock } from "./validation";
import boqFixture from "./boq.json";
import type {
  BoqLinesResponse,
  CursorPage,
  DocumentRecord,
  ExtractedField,
  Job,
  Project,
  ProjectCreate,
  Review,
  ReviewInput,
  UploadResponse,
} from "../types";
import { ru } from "@/lib/i18n";
import { ApiError } from "../client";
const projects: Project[] = [
  {
    id: "demo-project",
    name: ru.fixtures.project,
    description: ru.fixtures.description,
    created_at: "2026-01-01T00:00:00Z",
    allow_hosted_llm: false,
    document_count: 2,
  },
];
const documents: DocumentRecord[] = [
  {
    id: "demo-boq", project_id: "demo-project", filename_original: ru.fixtures.boq,
    sha256: "229e6c34c03a4c46627f8432f052d37d92b668778c0d5e332d7ae05c1a6e06a0", size_bytes: 70000, page_count: boqFixture.pages.length,
    status: "COMPLETED", created_at: "2026-01-01T00:00:00Z", doc_type: "boq", language: "kk",
    file_url: "/demo-boq.pdf",
  },
  {
    id: "demo-contract",
    project_id: "demo-project",
    filename_original: ru.fixtures.document,
    sha256: "demo",
    size_bytes: 1000,
    page_count: 1,
    status: "COMPLETED",
    created_at: "2026-01-01T00:00:00Z",
    doc_type: "contract",
    language: "ru",
    file_url: "/demo-contract.pdf",
  },
];
function makeJob(document_id: string, status: Job["status"] = "QUEUED"): Job {
  return {
    id: crypto.randomUUID(),
    document_id,
    status,
    scope: "document",
    kind: "process",
    cancel_requested: false,
    attempts: 0,
    error: null,
    stage_timings: null,
    created_at: new Date().toISOString(),
    finished_at: null,
  };
}
const jobs: Job[] = [makeJob("demo-contract", "COMPLETED"), makeJob("demo-boq", "COMPLETED")];
function documentOut(document: DocumentRecord): DocumentRecord {
  const latest = jobs.find((job) => job.document_id === document.id);
  return {
    ...document,
    // Demo uploads are never pretend-indexed or processed.
    index_status: "not_indexed",
    latest_job: latest ? { id: latest.id, kind: latest.kind, status: latest.status, finished_at: latest.finished_at } : null,
  };
}
const fields: Record<string, ExtractedField[]> = {
  "demo-contract": [
    {
      id: "f-number",
      field_name: "contract_number",
      current_value: "DEMO-001",
      value_type: "string",
      method: "rule",
      validation_status: "ok",
      evidence: [
        {
          page_no: 1,
          bbox: [48, 141, 330, 164],
          page_width: 595,
          page_height: 842,
          source: "text_layer",
          text_span: null,
        },
      ],
      raw_value: "DEMO-001",
      normalized_value: "DEMO-001",
      candidate_value: null,
      review_seq: 0,
      rule_id: null,
      uncalibrated_confidence: null,
      evidence_status: "located",
      reviews: [],
    },
    {
      id: "f-amount",
      field_name: "total_amount",
      current_value: "1000000.00",
      value_type: "decimal",
      method: "rule",
      validation_status: "warning",
      evidence: [
        {
          page_no: 1,
          bbox: [48, 285, 400, 310],
          page_width: 595,
          page_height: 842,
          source: "text_layer",
          text_span: null,
        },
      ],
      raw_value: "1000000.00",
      normalized_value: "1000000.00",
      candidate_value: null,
      review_seq: 0,
      rule_id: null,
      uncalibrated_confidence: null,
      evidence_status: "located",
      reviews: [],
    },
    {
      id: "f-currency",
      field_name: "currency",
      current_value: "KZT",
      value_type: "string",
      method: "rule",
      validation_status: "ok",
      evidence: [
        {
          page_no: 1,
          bbox: [48, 285, 400, 310],
          page_width: 595,
          page_height: 842,
          source: "text_layer",
          text_span: null,
        },
      ],
      raw_value: "KZT",
      normalized_value: "KZT",
      candidate_value: null,
      review_seq: 0,
      rule_id: null,
      uncalibrated_confidence: null,
      evidence_status: "located",
      reviews: [],
    },
  ],
};
const copy = <T>(value: T): T => structuredClone(value);
const id = () => crypto.randomUUID();
export const mockApi = {
  async projects() {
    return copy(projects);
  },
  async createProject(input: ProjectCreate) {
    const project: Project = {
      ...input,
      allow_hosted_llm: input.allow_hosted_llm ?? false,
      document_count: 0,
      id: id(),
      created_at: new Date().toISOString(),
    };
    projects.push(project);
    return copy(project);
  },
  async updateProject(projectId: string, input: Partial<ProjectCreate>) {
    const project = projects.find((p) => p.id === projectId);
    if (!project) throw new Error("Project not found");
    Object.assign(project, input);
    return copy(project);
  },
  async archiveProject(projectId: string, archived: boolean) {
    const project = projects.find((p) => p.id === projectId);
    if (!project) throw new Error("Project not found");
    if (!!project.archived_at !== archived) project.archived_at = archived ? new Date().toISOString() : null;
    return copy(project);
  },
  async project(projectId: string) {
    const project = projects.find((p) => p.id === projectId);
    if (!project) throw new Error("Project not found");
    return copy(project);
  },
  async documents(projectId: string) {
    return copy(documents.filter((d) => d.project_id === projectId).map(documentOut));
  },
  async upload(
    projectId: string,
    file: File,
    kind: DocumentRecord["doc_type"],
  ): Promise<UploadResponse> {
    const documentId = id(),
      jobId = id();
    documents.push({
      id: documentId,
      project_id: projectId,
      filename_original: file.name,
      doc_type: kind,
      sha256: "mock",
      size_bytes: file.size,
      page_count: null,
      status: "QUEUED",
      created_at: new Date().toISOString(),
      language: "ru",
      file_url: URL.createObjectURL(file),
    });
    const job = { ...makeJob(documentId), id: jobId };
    jobs.unshift(job);
    fields[documentId] = [];
    const project = projects.find((p) => p.id === projectId);
    if (project) project.document_count++;
    return { document_id: documentId, job_id: jobId, job };
  },
  async document(documentId: string) {
    const doc = documents.find((d) => d.id === documentId);
    if (!doc) throw new Error("Document not found");
    return copy(documentOut(doc));
  },
  async pages(documentId: string) {
    if (documentId === "demo-boq") return copy(boqFixture.pages);
    return documentId === "demo-contract"
      ? [
          {
            page_no: 1,
            width: 595,
            height: 842,
            rotation: 0,
            has_text_layer: true,
            is_probably_scanned: false,
          },
        ]
      : [];
  },
  async fields(documentId: string) {
    return copy((fields[documentId] ?? []).map((field) => ({
      ...field, reviews: field.reviews.slice(-20), reviews_truncated: field.reviews.length > 20,
    })));
  },
  async fieldReviewsPage(documentId: string, fieldId: string, cursor: string | null = null): Promise<CursorPage<Review>> {
    const field = fields[documentId]?.find((item) => item.id === fieldId);
    if (!field) throw new ApiError(404, { status: 404, title: "Field not found" });
    // Sequence cursors exclude newly appended decisions from subsequent older pages.
    const before = cursor === null ? Infinity : Number(cursor);
    if (cursor !== null && (!/^[1-9]\d*$/.test(cursor) || !Number.isSafeInteger(before)))
      throw new ApiError(400, { status: 400, title: "Invalid review cursor" });
    const older = field.reviews.filter((review) => review.seq < before).toReversed();
    const items = older.slice(0, 50);
    return copy({ items, next_cursor: older.length > items.length ? String(items.at(-1)!.seq) : null });
  },
  async boqLines(documentId: string): Promise<BoqLinesResponse> {
    await this.document(documentId);
    if (documentId === "demo-boq") return copy(boqFixture.data);
    // The contract fixture has no table; uploads are never pretend-processed.
    return { extraction_run_id: documentId === "demo-contract" ? "demo-run" : null, lines: [] };
  },
  async jobs(documentId: string) {
    return copy(jobs.filter((j) => j.document_id === documentId));
  },
  async job(jobId: string) {
    const job = jobs.find((j) => j.id === jobId);
    if (!job) throw new Error("Job not found");
    return copy(job);
  },
  async cancelJob(jobId: string) {
    const job = jobs.find((j) => j.id === jobId);
    if (!job) throw new ApiError(404, { status: 404, title: "Job not found" });
    if (["COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED"].includes(job.status)) {
      throw new ApiError(409, { status: 409, type: "job-terminal", title: "Job already finished", detail: `Job is ${job.status}` });
    }
    job.cancel_requested = true;
    if (job.status !== "PROCESSING") {
      job.status = "CANCELLED";
      job.finished_at = new Date().toISOString();
    }
    return copy(job);
  },
  async reprocess(documentId: string) {
    const job = makeJob(documentId);
    jobs.unshift(job);
    return copy(job);
  },
  async review(documentId: string, fieldId: string, input: ReviewInput) {
    const field = fields[documentId]?.find((f) => f.id === fieldId);
    if (!field) throw new Error("Field not found");
    if (
      input.action === "correct" &&
      (!input.value?.trim() || !input.reason_code)
    )
      throw new Error("Value and reason required");
    if (input.expected_seq !== field.review_seq)
      throw new Error("Review sequence conflict");
    const resulting =
      input.action === "correct"
        ? input.value!
        : input.action === "reject"
          ? null
          : field.current_value;
    const review: Review = {
      id: id(),
      field_id: fieldId,
      seq: ++field.review_seq,
      action: input.action,
      corrected_value: input.value ?? null,
      resulting_value: resulting,
      reason_code: input.reason_code ?? null,
      comment: input.comment ?? null,
      reviewer: "local",
      created_at: new Date().toISOString(),
    };
    field.current_value = resulting;
    field.reviews.push(review);
    return copy(review);
  },
  ...validationMock,
  async chat(projectId: string, input: ChatRequest) {
    const documentId = documents.find(
      (d) => d.project_id === projectId && d.id === "demo-contract",
    )?.id;
    return syntheticChat(input, documentId);
  },
};
