"use client";
import { useI18n } from "./i18n-provider";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { UploadCloud } from "lucide-react";
import { ApiProblem } from "./api-problem";
import { JobProgress } from "./job-progress";
import { api, USE_MOCKS } from "@/lib/api/client";
import type { DocumentRecord } from "@/lib/api/types";
class UploadValidationError extends Error {
  constructor(public reason: "invalid" | "unreadable") {
    super(reason);
  }
}
type UploadInput = { file: File; projectId: string; kind: DocumentRecord["doc_type"] };

export function UploadDropzone({ projectId }: { projectId: string }) {
  // Receipts, selections and pending header reads belong to one project visit.
  return <ProjectUpload key={projectId} projectId={projectId} />;
}
function ProjectUpload({ projectId }: { projectId: string }) {
  const { t } = useI18n();
  const [kind, setKind] = useState<DocumentRecord["doc_type"]>("contract");
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const busy = useRef(false);
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);
  const client = useQueryClient();
  const mutation = useMutation({
    retry: false,
    mutationFn: async ({ file, projectId: targetProjectId, kind: selectedKind }: UploadInput) => {
      if (file.size > 25 * 1024 * 1024 || file.size === 0 || !file.name.toLowerCase().endsWith(".pdf")) {
        throw new UploadValidationError("invalid");
      }
      let header: string;
      try {
        header = await file.slice(0, 5).text();
      } catch {
        throw new UploadValidationError("unreadable");
      }
      if (header !== "%PDF-") throw new UploadValidationError("invalid");
      // Navigating away cancels local validation, not an already accepted request.
      if (!active.current) throw new Error("Upload form closed before request");
      return api.upload(targetProjectId, file, selectedKind);
    },
    onSuccess: async (_receipt, submitted) => {
      await client.invalidateQueries({ queryKey: ["documents", submitted.projectId] });
      await client.invalidateQueries({ queryKey: ["projects"] });
    },
    onSettled: () => { busy.current = false; },
  });
  function upload(file?: File) {
    // A ref closes the gap between a DOM event and React's pending render.
    if (!file || busy.current) return;
    busy.current = true;
    mutation.mutate({ file, projectId, kind });
  }
  const validationError = mutation.error instanceof UploadValidationError ? mutation.error : null;
  return (
    <section className="upload-panel" aria-busy={mutation.isPending}>
      <div className="upload-heading">
        <h2>{t.projects.upload}</h2>
        <label className="inline-label">
          {t.projects.kind}
          <select
            value={kind}
            disabled={mutation.isPending}
            onChange={(e) =>
              setKind(e.target.value as DocumentRecord["doc_type"])
            }
          >
            <option value="contract">{t.projects.contract}</option>
            <option value="boq">{t.projects.boq}</option>
          </select>
        </label>
      </div>
      <button
        className={`dropzone ${drag ? "dragging" : ""}`}
        disabled={mutation.isPending}
        onClick={() => input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          if (!busy.current) setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          upload(e.dataTransfer.files[0]);
        }}
      >
        <span className="upload-icon">
          <UploadCloud size={25} strokeWidth={1.4} />
        </span>
        <strong>
          {mutation.isPending ? t.common.loading : t.projects.drop}
        </strong>
        <span>{t.projects.dropHint}</span>
      </button>
      <input
        ref={input}
        className="sr-only"
        tabIndex={-1}
        type="file"
        disabled={mutation.isPending}
        accept="application/pdf,.pdf"
        aria-label={t.projects.upload}
        onChange={(e) => {
          upload(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
      {validationError && (
        <p className="error" role="alert">
          {validationError.reason === "unreadable" ? t.projects.uploadReadError : t.projects.uploadError}
        </p>
      )}
      <ApiProblem error={validationError ? null : mutation.error} />
      {mutation.data && <JobProgress initial={mutation.data.job} projectId={projectId} />}
      {mutation.isSuccess && (
        <p className="success" role="status">
          {t.projects.uploaded}
        </p>
      )}
      {USE_MOCKS && <p className="muted small">{t.projects.processingNote}</p>}
    </section>
  );
}
