"use client";
import { useI18n } from "./i18n-provider";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api/client";
import type { ExtractedField, ReviewInput } from "@/lib/api/types";
import { displayFieldValue } from "@/lib/field-values";
import { FieldValueInputs, correctionValue } from "./field-value-inputs";
import { ApiProblem } from "./api-problem";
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
  const { t, formatLocale, locale } = useI18n();
  const [edit, setEdit] = useState(false);
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: (input: ReviewInput) => api.review(documentId, field.id, input),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["fields", documentId] });
      setEdit(false);
    },
    onError: async (error) => {
      if (error instanceof ApiError && error.status === 409)
        await client.invalidateQueries({ queryKey: ["fields", documentId] });
    },
  });
  const label =
    t.fields[field.field_name as keyof typeof t.fields] ?? field.field_name;
  const value = (v: string | null) => {
    const display = displayFieldValue(v, field.value_type, locale);
    return (
      <span className={display.raw ? "field-raw" : undefined} title={display.title}>
        {display.text}
      </span>
    );
  };
  const evidenceTexts = [
    ...new Set(
      field.evidence.map((e) => e.text_span).filter((text) => text?.trim()),
    ),
  ];
  return (
    <article
      className={`field-card ${active ? "field-active" : ""}`}
      id={field.id}
    >
      <div className="field-heading">
        <h3>{label}</h3>
        <Badge
          tone={
            field.validation_status === "error"
              ? "danger"
              : field.validation_status === "ok"
                ? "success"
                : "warning"
          }
        >
          {
            {
              ok: t.ui.checked,
              warning: t.ui.needsReview,
              error: t.ui.finding,
              unchecked: t.ui.unchecked,
            }[field.validation_status]
          }
        </Badge>
      </div>
      <div className="field-value tabular-nums">
        {value(field.current_value)}
      </div>
      {evidenceTexts.map((text) => (
        <p className="small muted field-evidence" key={text}>
          {text}
        </p>
      ))}
      {field.candidate_value !== null && (
        <p>{t.ui.newExtraction}{" "}{value(field.candidate_value)}{" "}{t.ui.currentValue}{" "}
          {value(field.current_value)}
        </p>
      )}
      <div className="field-meta">
        <span>
          {t.analyzer.types[
            field.value_type as keyof typeof t.analyzer.types
          ] ?? field.value_type}
        </span>
        <span>
          {t.analyzer.methods[
            field.method as keyof typeof t.analyzer.methods
          ] ?? field.method}
        </span>
      </div>
      {field.reviews.length > 0 && (
        <p className="small muted">
          {t.analyzer.originalValue}: {value(field.normalized_value)}
        </p>
      )}
      <div className="field-actions">
        <Button
          variant="ghost"
          size="sm"
          disabled={!field.evidence.length}
          onClick={onSource}
        >
          {field.evidence.length ? t.analyzer.source : t.analyzer.noSource}
        </Button>
        <div>
          <Button
            variant="outline"
            size="sm"
            disabled={mutation.isPending || field.current_value === null}
            onClick={() =>
              mutation.mutate({
                action: "approve",
                expected_seq: field.review_seq,
              })
            }
          >
            {t.analyzer.approve}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              mutation.reset();
              setEdit(true);
            }}
          >
            {t.analyzer.edit}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={mutation.isPending}
            onClick={() =>
              mutation.mutate({
                action: "reject",
                expected_seq: field.review_seq,
                reason_code: "wrong_value",
              })
            }
          >{t.ui.reject}</Button>
        </div>
      </div>
      <ApiProblem error={mutation.error} />
      {mutation.error instanceof ApiError && mutation.error.status === 409 && (
        <p role="status">{t.ui.refreshed}</p>
      )}
      <details className="review-history">
        <summary>
          {t.analyzer.history} ({field.reviews.length.toLocaleString(formatLocale)})
        </summary>
        {!field.reviews.length ? (
          <p>{t.analyzer.noHistory}</p>
        ) : (
          <ol>
            {field.reviews.map((r) => (
              <li key={r.id}>
                <strong>
                  {r.action === "approve"
                    ? t.analyzer.approved
                    : r.action === "reject"
                      ? t.ui.rejected
                      : t.analyzer.corrected}
                </strong>{" "}
                · {r.reviewer} ·{" "}
                <time>{new Date(r.created_at).toLocaleString(formatLocale)}</time>
                {r.action === "correct" && <p>{value(r.corrected_value)}</p>}
                <p>
                  {r.reason_code} {r.comment}
                </p>
              </li>
            ))}
          </ol>
        )}
      </details>
      <Dialog open={edit} onOpenChange={setEdit}>
        <DialogContent
          title={t.analyzer.editTitle}
          description={t.analyzer.editHelp}
        >
          <form
            key={field.review_seq}
            className="form-stack"
            onSubmit={(e) => {
              e.preventDefault();
              const data = new FormData(e.currentTarget);
              mutation.mutate({
                action: "correct",
                expected_seq: field.review_seq,
                value: correctionValue(data),
                reason_code: data.get(
                  "reason_code",
                ) as ReviewInput["reason_code"],
                comment: String(data.get("comment")).trim(),
              });
            }}
          >
            <FieldValueInputs
              type={field.value_type}
              value={field.current_value}
            />
            {field.value_type === "decimal" && (
              <p className="small muted">{t.ui.decimalHint}</p>
            )}
            <label>
              {t.analyzer.reason}
              <select name="reason_code" required>
                <option value="wrong_value">{t.ui.wrongValue}</option>
                <option value="ocr_error">{t.ui.ocrError}</option>
                <option value="wrong_field">{t.ui.wrongField}</option>
                <option value="formatting">{t.ui.formatting}</option>
                <option value="other">{t.ui.other}</option>
              </select>
            </label>
            <label>{t.ui.comment}<textarea name="comment" maxLength={2000} />
            </label>
            <ApiProblem error={mutation.error} />
            <div className="dialog-actions">
              <Button
                type="button"
                variant="outline"
                onClick={() => setEdit(false)}
              >
                {t.common.cancel}
              </Button>
              <Button disabled={mutation.isPending}>{t.common.save}</Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </article>
  );
}
