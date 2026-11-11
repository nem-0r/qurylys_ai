import { apiFetch } from "./client";
import type {
  AdjudicationCreate, Agreement, AnnotationForm, AnnotationTask, Assignment, AnnotatorRole,
  Dispute, LabelOut, LabelsSaved, LabelsSubmit, ScoreRun, TaskCreate, TaskDetail,
} from "./annotation-types";

const key = encodeURIComponent;
async function json<T>(path: string, init?: RequestInit): Promise<T> {
  return (await apiFetch(`/eval${path}`, init)).json() as Promise<T>;
}
const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

/** Product annotation API. No mock mode: labels only exist in the real backend database. */
export const annotationApi = {
  tasks: (projectId?: string): Promise<AnnotationTask[]> =>
    json(`/tasks${projectId ? `?project_id=${key(projectId)}` : ""}`),
  createTask: (input: TaskCreate): Promise<AnnotationTask> => json("/tasks", post(input)),
  task: (id: string): Promise<TaskDetail> => json(`/tasks/${key(id)}`),
  assign: (taskId: string, input: { document_id: string; annotator: string; role: AnnotatorRole }): Promise<Assignment> =>
    json(`/tasks/${key(taskId)}/assignments`, post(input)),
  form: (taskId: string, documentId: string, annotator: string, role: AnnotatorRole): Promise<AnnotationForm> =>
    json(`/tasks/${key(taskId)}/documents/${key(documentId)}/form?annotator=${key(annotator)}&role=${role}`),
  saveLabels: (taskId: string, documentId: string, input: LabelsSubmit): Promise<LabelsSaved> =>
    json(`/tasks/${key(taskId)}/documents/${key(documentId)}/labels`, post(input)),
  disputes: (taskId: string): Promise<Dispute[]> => json(`/tasks/${key(taskId)}/disputes`),
  adjudicate: (taskId: string, input: AdjudicationCreate): Promise<LabelOut> =>
    json(`/tasks/${key(taskId)}/adjudications`, post(input)),
  agreement: (taskId: string): Promise<Agreement> => json(`/tasks/${key(taskId)}/agreement`),
  score: (taskId: string, methodFilter?: string | null): Promise<ScoreRun> =>
    json(`/tasks/${key(taskId)}/score`, post(methodFilter ? { method_filter: methodFilter } : {})),
  scores: (taskId: string): Promise<ScoreRun[]> => json(`/tasks/${key(taskId)}/scores`),
};
