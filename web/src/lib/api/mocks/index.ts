import type {
  ChatMessage,
  DocumentRecord,
  Experiment,
  ExtractedField,
  Finding,
  Job,
  Project,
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
    language: "mixed",
  },
];
const documents: DocumentRecord[] = [
  {
    id: "demo-contract",
    project_id: "demo-project",
    name: ru.fixtures.document,
    kind: "contract",
    language: "ru",
    file_url: "/demo-contract.pdf",
  },
];
const jobs: Job[] = [
  { id: "demo-job", document_id: "demo-contract", status: "COMPLETED" },
];
const fields: Record<string, ExtractedField[]> = {
  "demo-contract": [
    {
      id: "f-number",
      key: "contract_number",
      value: "DEMO-001",
      type: "string",
      method: "rule",
      validation: "valid",
      evidence: {
        page: 1,
        bbox: [48, 141, 330, 164],
        pageWidth: 595,
        pageHeight: 842,
      },
      reviews: [],
    },
    {
      id: "f-amount",
      key: "total_amount",
      value: "1 000 000.00",
      type: "decimal",
      method: "rule",
      validation: "review",
      evidence: {
        page: 1,
        bbox: [48, 285, 400, 310],
        pageWidth: 595,
        pageHeight: 842,
      },
      reviews: [],
    },
    {
      id: "f-currency",
      key: "currency",
      value: "KZT",
      type: "string",
      method: "rule",
      validation: "valid",
      evidence: {
        page: 1,
        bbox: [48, 285, 400, 310],
        pageWidth: 595,
        pageHeight: 842,
      },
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
  async createProject(
    input: Pick<Project, "name" | "description" | "language">,
  ) {
    const project: Project = {
      ...input,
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
    kind: DocumentRecord["kind"],
  ): Promise<UploadResponse> {
    const documentId = id(),
      jobId = id();
    documents.push({
      id: documentId,
      project_id: projectId,
      name: file.name,
      kind,
      language: "ru",
      file_url: URL.createObjectURL(file),
    });
    jobs.push({
      id: jobId,
      document_id: documentId,
      status: "PENDING",
      message: ru.fixtures.pending,
    });
    fields[documentId] = [];
    return { document_id: documentId, job_id: jobId };
  },
  async document(documentId: string) {
    const doc = documents.find((d) => d.id === documentId);
    if (!doc) throw new Error("Document not found");
    return copy(doc);
  },
  async pages(documentId: string) {
    return documentId === "demo-contract"
      ? [{ page: 1, width: 595, height: 842 }]
      : [];
  },
  async fields(documentId: string) {
    return copy(fields[documentId] ?? []);
  },
  async jobs(documentId: string) {
    return copy(jobs.filter((j) => j.document_id === documentId));
  },
  async review(documentId: string, fieldId: string, input: ReviewInput) {
    const field = fields[documentId]?.find((f) => f.id === fieldId);
    if (!field) throw new Error("Field not found");
    if (
      input.action === "correct" &&
      (!input.value?.trim() || !input.reason?.trim())
    )
      throw new Error("Value and reason required");
    const review = { ...input, id: id(), created_at: new Date().toISOString() };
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
          .map((f) => ({ document_id: d.id, field_id: f.id, key: f.key })),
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
