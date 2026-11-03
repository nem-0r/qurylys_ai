"use client";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, History, LocateFixed, Pencil } from "lucide-react";
import { api } from "@/lib/api/client";
import type { ExtractedField, ReviewInput } from "@/lib/api/types";
import { ru } from "@/lib/i18n";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Dialog, DialogContent } from "./ui/dialog";
export function FieldCard({
  field,
  documentId,
  onSource,
  active,
}: {
  field: ExtractedField;
  documentId: string;
  onSource: () => void;
  active: boolean;
}) {
  const [edit, setEdit] = useState(false);
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: (input: ReviewInput) => api.review(documentId, field.id, input),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["fields", documentId] });
      setEdit(false);
    },
  });
  const correction = field.reviews.filter((r) => r.action === "correct").at(-1);
  const value = correction?.value ?? field.value;
  const latest = field.reviews.at(-1);
  return (
    <article
      className={`field-card ${active ? "field-active" : ""}`}
      id={field.id}
    >
      <div className="field-heading">
        <h3>{ru.fields[field.key]}</h3>
        <Badge
          tone={
            field.validation === "invalid"
              ? "danger"
              : field.validation === "review"
                ? "warning"
                : "success"
          }
        >
          {ru.analyzer.validation[field.validation]}
        </Badge>
      </div>
      <div className="field-value tabular-nums">{value}</div>
      <div className="field-meta">
        <span>{ru.analyzer.types[field.type]}</span>
        <span className={`method method-${field.method}`}>
          {ru.analyzer.methods[field.method]}
        </span>
        {latest && (
          <span className="success">
            {latest.action === "approve"
              ? ru.analyzer.approved
              : ru.analyzer.corrected}
          </span>
        )}
      </div>
      {correction && (
        <p className="small muted">
          {ru.analyzer.originalValue}: {field.value}
        </p>
      )}
      <div className="field-actions">
        <Button
          variant="ghost"
          size="sm"
          disabled={!field.evidence}
          onClick={onSource}
        >
          <LocateFixed size={14} />
          {field.evidence ? ru.analyzer.source : ru.analyzer.noSource}
        </Button>
        <div>
          <Button
            variant="outline"
            size="sm"
            disabled={mutation.isPending || latest?.action === "approve"}
            onClick={() => mutation.mutate({ action: "approve" })}
          >
            <Check size={14} />
            {ru.analyzer.approve}
          </Button>
          <Button
            variant="ghost"
            size="icon"
            aria-label={`${ru.analyzer.edit}: ${ru.fields[field.key]}`}
            onClick={() => setEdit(true)}
          >
            <Pencil size={14} />
          </Button>
        </div>
      </div>
      {mutation.isError && (
        <p className="error" role="alert">
          {ru.common.error}
        </p>
      )}
      <details className="review-history">
        <summary>
          <History size={13} />
          {ru.analyzer.history}
          <span className="count">{field.reviews.length}</span>
        </summary>
        {!field.reviews.length ? (
          <p className="small muted">{ru.analyzer.noHistory}</p>
        ) : (
          <ol>
            {field.reviews.map((review) => (
              <li key={review.id}>
                <strong>
                  {review.action === "approve"
                    ? ru.analyzer.approved
                    : ru.analyzer.corrected}
                </strong>
                <time>
                  {new Date(review.created_at).toLocaleString("ru-RU")}
                </time>
                {review.action === "correct" && (
                  <p>
                    {review.value}
                    <br />
                    <span className="muted">{review.reason}</span>
                  </p>
                )}
              </li>
            ))}
          </ol>
        )}
      </details>
      <Dialog open={edit} onOpenChange={setEdit}>
        <DialogContent
          title={ru.analyzer.editTitle}
          description={ru.analyzer.editHelp}
        >
          <form
            className="form-stack"
            onSubmit={(e) => {
              e.preventDefault();
              const data = new FormData(e.currentTarget);
              mutation.mutate({
                action: "correct",
                value: String(data.get("value")).trim(),
                reason: String(data.get("reason")).trim(),
              });
            }}
          >
            <label>
              {ru.analyzer.value}
              <input
                name="value"
                defaultValue={value}
                required
                maxLength={2000}
              />
            </label>
            <label>
              {ru.analyzer.reason}
              <textarea
                name="reason"
                placeholder={ru.analyzer.reasonPlaceholder}
                required
                maxLength={2000}
              />
            </label>
            {mutation.isError && (
              <p role="alert" className="error">
                {ru.common.error}
              </p>
            )}
            <div className="dialog-actions">
              <Button
                type="button"
                variant="outline"
                onClick={() => setEdit(false)}
              >
                {ru.common.cancel}
              </Button>
              <Button disabled={mutation.isPending}>
                {mutation.isPending ? ru.common.loading : ru.common.save}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </article>
  );
}
