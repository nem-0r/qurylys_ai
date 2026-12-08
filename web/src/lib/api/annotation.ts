import { apiFetch, ApiError } from "./client";
import type {
  AdjudicationCreate, Agreement, AnnotationForm, AnnotationTask, Assignment, AnnotatorRole,
  Dispute, LabelIn, LabelOut, LabelsSaved, LabelsSubmit, ScoreRun, TaskCreate, TaskDetail,
} from "./annotation-types";

const key = encodeURIComponent;
async function json<T>(path: string, init?: RequestInit): Promise<T> {
  return (await apiFetch(`/eval${path}`, init)).json() as Promise<T>;
}
const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

/** A failed response is not proof that the transaction rolled back. */
export const uncertainAnnotationWrite = (error: unknown): boolean =>
  !(error instanceof ApiError) || error.status >= 500 || error.status === 408;

/** Save an editable assignment within the API's 2000-label request bound.
 * Earlier portions are drafts; only the last may submit the merged server heads.
 * Partial writes are real: callers must retain acknowledged units on any failure.
 * `uncertain` identifies only the attempted portion whose response may be lost;
 * it must never advance a confirmed saved baseline.
 * This is deliberately separate from the atomic raw endpoint (e.g. corrections).
 */
export async function saveLabelBatches(
  taskId: string, documentId: string, input: LabelsSubmit,
  acknowledge: (labels: LabelIn[]) => void,
  uncertain?: (labels: LabelIn[]) => void,
): Promise<LabelsSaved> {
  const saved: LabelOut[] = [];
  // Send an empty request too: the server may finalize already saved heads.
  for (let offset = 0; offset < Math.max(1, input.labels.length); offset += 2000) {
    const last = offset + 2000 >= input.labels.length;
    const part = { ...input, labels: input.labels.slice(offset, offset + 2000), submit: last && input.submit };
    let result: LabelsSaved;
    try {
      result = await annotationApi.saveLabels(taskId, documentId, part);
    } catch (error) {
      if (uncertainAnnotationWrite(error)) uncertain?.(part.labels);
      throw error;
    }
    acknowledge(part.labels);
    if (result.submitted && !last) {
      // An identical draft can return submitted=true after another tab submits.
      // Remaining values were never acknowledged; reload the authoritative form.
      throw new ApiError(409, { status: 409, title: "Assignment already submitted", type: "urn:qurylys:assignment-already-submitted" });
    }
    // Final submit can return copies of every earlier draft head, far more
    // than the request bound. Spread arguments can throw after the DB commit.
    for (const label of result.saved) saved.push(label);
    if (last) return { saved, submitted: result.submitted };
  }
  throw new Error("Unreachable annotation batch state");
}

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
  export: async (taskId: string, signal?: AbortSignal): Promise<Blob> =>
    (await apiFetch(`/eval/tasks/${key(taskId)}/export`, { signal })).blob(),
};
