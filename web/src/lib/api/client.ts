import type {
  ChatMessage,
  DocumentPage,
  DocumentRecord,
  Experiment,
  ExtractedField,
  Finding,
  Job,
  Project,
  Review,
  ReviewInput,
  UploadResponse,
} from "./types";
export const USE_MOCKS = process.env.NEXT_PUBLIC_USE_MOCKS === "true";
export const API_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/$/, "");
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}/api/v1${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      ...init?.headers,
    },
  });
  if (!response.ok)
    throw new ApiError(response.status, `API ${response.status}`);
  return response.json() as Promise<T>;
}
const key = encodeURIComponent;
const mocks = async () => (await import("./mocks")).mockApi;
export const api = {
  projects: async (): Promise<Project[]> =>
    USE_MOCKS ? (await mocks()).projects() : request("/projects"),
  createProject: async (
    input: Pick<Project, "name" | "description" | "language">,
  ): Promise<Project> =>
    USE_MOCKS
      ? (await mocks()).createProject(input)
      : request("/projects", { method: "POST", body: JSON.stringify(input) }),
  project: async (id: string): Promise<Project> =>
    USE_MOCKS ? (await mocks()).project(id) : request(`/projects/${key(id)}`),
  // Collection GET is provisional: the brief specifies upload but not document discovery.
  documents: async (projectId: string): Promise<DocumentRecord[]> =>
    USE_MOCKS
      ? (await mocks()).documents(projectId)
      : request(`/projects/${key(projectId)}/documents`),
  upload: async (
    projectId: string,
    file: File,
    kind: DocumentRecord["kind"],
  ): Promise<UploadResponse> => {
    if (USE_MOCKS) return (await mocks()).upload(projectId, file, kind);
    const body = new FormData();
    body.append("file", file);
    body.append("kind", kind);
    return request(`/projects/${key(projectId)}/documents`, {
      method: "POST",
      body,
    });
  },
  document: async (id: string): Promise<DocumentRecord> =>
    USE_MOCKS ? (await mocks()).document(id) : request(`/documents/${key(id)}`),
  pages: async (id: string): Promise<DocumentPage[]> =>
    USE_MOCKS
      ? (await mocks()).pages(id)
      : request(`/documents/${key(id)}/pages`),
  fields: async (id: string): Promise<ExtractedField[]> =>
    USE_MOCKS
      ? (await mocks()).fields(id)
      : request(`/documents/${key(id)}/fields`),
  jobs: async (id: string): Promise<Job[]> =>
    USE_MOCKS
      ? (await mocks()).jobs(id)
      : request(`/documents/${key(id)}/jobs`),
  file: (document: DocumentRecord) =>
    USE_MOCKS
      ? (document.file_url ?? "")
      : `${API_URL}/api/v1/documents/${key(document.id)}/file`,
  review: async (
    documentId: string,
    fieldId: string,
    input: ReviewInput,
  ): Promise<Review> => {
    if (
      input.action === "correct" &&
      (!input.value?.trim() || !input.reason?.trim())
    ) {
      throw new Error("Correction requires a value and a reason");
    }
    return USE_MOCKS
      ? (await mocks()).review(documentId, fieldId, input)
      : request(
          `/documents/${key(documentId)}/fields/${key(fieldId)}/reviews`,
          { method: "POST", body: JSON.stringify(input) },
        );
  },
  findings: async (id: string): Promise<Finding[]> =>
    USE_MOCKS
      ? (await mocks()).findings(id)
      : request(`/projects/${key(id)}/findings`),
  chat: async (id: string, message: string): Promise<ChatMessage> =>
    USE_MOCKS
      ? (await mocks()).chat(id, message)
      : request(`/projects/${key(id)}/chat`, {
          method: "POST",
          body: JSON.stringify({ message }),
        }),
  experiments: async (): Promise<Experiment[]> =>
    USE_MOCKS
      ? (await mocks()).experiments()
      : request("/research/experiments"),
  experiment: async (id: string): Promise<Experiment> =>
    USE_MOCKS
      ? (await mocks()).experiment(id)
      : request(`/research/experiments/${key(id)}`),
};
