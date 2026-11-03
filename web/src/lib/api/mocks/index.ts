import type {
  ChatMessage,
  DocumentRecord,
  Experiment,
  ExtractedField,
  Finding,
  Job,
  Project,
  ProjectCreate,
  Review,
  ReviewInput,
  UploadResponse,
} from "../types";
import { ru } from "@/lib/i18n";
const projects: Project[] = [
  {
    id: "demo-project",
    name: ru.fixtures.project,
    description: ru.fixtures.description,
    created_at: "2026-01-01T00:00:00Z",
    allow_hosted_llm: false,
    document_count: 1,
  },
];
const documents: DocumentRecord[] = [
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
const jobs: Job[] = [makeJob("demo-contract", "COMPLETED")];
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
const findings: Finding[] = [
  {
    id: "finding-demo",
    category: "missing",
    severity: "warning",
    explanation: ru.fixtures.finding,
    field_ids: ["completion_deadline"],
    provenance: ru.fixtures.provenance,
    review_status: "open",
    document_id: "demo-contract",
  },
];
const experiments: Experiment[] = [
  {
    id: "demo-experiment",
    name: ru.research.sampleName,
    status: "planned",
    path: "A",
    model: ru.research.modelUnset,
    prompt_version: "draft-01",
    params: { temperature: 0 },
    frozen: false,
    results: [],
  },
];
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
  async project(projectId: string) {
    const project = projects.find((p) => p.id === projectId);
    if (!project) throw new Error("Project not found");
    return copy(project);
  },
  async documents(projectId: string) {
    return copy(documents.filter((d) => d.project_id === projectId));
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
    return copy(doc);
  },
  async pages(documentId: string) {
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
    return copy(fields[documentId] ?? []);
  },
  async jobs(documentId: string) {
    return copy(jobs.filter((j) => j.document_id === documentId));
  },
  async job(jobId: string) {
    const job = jobs.find((j) => j.id === jobId);
    if (!job) throw new Error("Job not found");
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
  async findings(projectId: string) {
    return copy(
      findings.filter((f) =>
        documents.some(
          (d) => d.id === f.document_id && d.project_id === projectId,
        ),
      ),
    );
  },
  async chat(projectId: string, message: string): Promise<ChatMessage> {
    const pending = documents
      .filter((d) => d.project_id === projectId)
      .flatMap((d) =>
        (fields[d.id] ?? [])
          .filter((f) => !f.reviews.length)
          .map((f) => ({
            document_id: d.id,
            field_id: f.id,
            key: f.field_name,
          })),
      );
    return {
      id: id(),
      role: "assistant",
      content: ru.assistant.demoReply,
      tools: [
        {
          id: id(),
          name: "list_unreviewed_fields",
          args: { project_id: projectId, question: message },
          result: { synthetic: true, fields: pending },
          status: "completed",
        },
      ],
      sources: pending.map((f) => ({
        document_id: f.document_id,
        field_id: f.field_id,
      })),
    };
  },
  async experiments() {
    return copy(experiments);
  },
  async experiment(experimentId: string) {
    const experiment = experiments.find((e) => e.id === experimentId);
    if (!experiment) throw new Error("Experiment not found");
    return copy(experiment);
  },
};
