"use client";
import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { UploadCloud } from "lucide-react";
import { ApiProblem } from "./api-problem";
import { JobProgress } from "./job-progress";
import { api, USE_MOCKS } from "@/lib/api/client";
import type { DocumentRecord } from "@/lib/api/types";
import { ru } from "@/lib/i18n";
export function UploadDropzone({ projectId }: { projectId: string }) {
  const [kind, setKind] = useState<DocumentRecord["doc_type"]>("contract");
  const [error, setError] = useState("");
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: (file: File) => api.upload(projectId, file, kind),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["documents", projectId] });
      await client.invalidateQueries({ queryKey: ["projects"] });
    },
  });
  async function upload(file?: File) {
    if (!file || mutation.isPending) return;
    setError("");
    mutation.reset();
    if (
      file.size > 25 * 1024 * 1024 ||
      file.size === 0 ||
      !file.name.toLowerCase().endsWith(".pdf")
    ) {
      setError(ru.projects.uploadError);
      return;
    }
    if ((await file.slice(0, 5).text()) !== "%PDF-") {
      setError(ru.projects.uploadError);
      return;
    }
    mutation.mutate(file);
  }
  return (
    <section className="upload-panel">
      <div className="upload-heading">
        <h2>{ru.projects.upload}</h2>
        <label className="inline-label">
          {ru.projects.kind}
          <select
            value={kind}
            onChange={(e) =>
              setKind(e.target.value as DocumentRecord["doc_type"])
            }
          >
            <option value="contract">{ru.projects.contract}</option>
            <option value="boq">{ru.projects.boq}</option>
          </select>
        </label>
      </div>
      <button
        className={`dropzone ${drag ? "dragging" : ""}`}
        disabled={mutation.isPending}
        onClick={() => input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          void upload(e.dataTransfer.files[0]);
        }}
      >
        <span className="upload-icon">
          <UploadCloud size={25} strokeWidth={1.4} />
        </span>
        <strong>
          {mutation.isPending ? ru.common.loading : ru.projects.drop}
        </strong>
        <span>{ru.projects.dropHint}</span>
      </button>
      <input
        ref={input}
        className="sr-only"
        tabIndex={-1}
        type="file"
        accept="application/pdf,.pdf"
        aria-label={ru.projects.upload}
        onChange={(e) => {
          void upload(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <ApiProblem error={mutation.error} />
      {mutation.data && <JobProgress initial={mutation.data.job} />}
      {mutation.isSuccess && !error && (
        <p className="success" role="status">
          {ru.projects.uploaded}
        </p>
      )}
      {USE_MOCKS && <p className="muted small">{ru.projects.processingNote}</p>}
    </section>
  );
}
