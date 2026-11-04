"use client";
import { useI18n } from "./i18n-provider";
import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api/client";
import type { ExtractedField, ReviewInput } from "@/lib/api/types";
import { displayFieldValue } from "@/lib/field-values";
import { FieldValueInputs, correctionValue } from "./field-value-inputs";
import { ApiProblem } from "./api-problem";
import { FieldReviewHistory } from "./field-review-history";
import { Badge, EvidenceBadge, MethodBadge } from "./ui/badge";
import { locatedFieldEvidence } from "@/lib/evidence";
import { VALIDATION_TONES } from "@/lib/status";
import { Button } from "./ui/button";
import { Dialog, DialogContent } from "./ui/dialog";
interface FieldCardProps {
  field: ExtractedField;
  documentId: string;
  onSource: () => void;
  active: boolean;
}
type EditingSnapshot = Pick<ExtractedField, "review_seq" | "current_value" | "value_type">;
type FieldDecision = { documentId: string; fieldId: string; input: ReviewInput };
export function FieldCard(props: FieldCardProps) {
  // A different document/extraction field owns a separate form and pending receipt.
  return <FieldCardContent key={`${props.documentId}:${props.field.id}`} {...props} />;
}
function FieldCardContent({
  field,
  documentId,
  onSource,
  active,
}: FieldCardProps) {
  const { t, locale } = useI18n();
  // Freeze the displayed value/type/version for this editing visit, not every query refresh.
  const [edit, setEdit] = useState<EditingSnapshot | null>(null);
  const sending = useRef(false);
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: (action: FieldDecision) => api.review(action.documentId, action.fieldId, action.input),
    retry: false,
    onSuccess: async (_review, action) => {
      await client.invalidateQueries({ queryKey: ["fields", action.documentId] });
      setEdit(null);
    },
    onError: async (error, action) => {
      if (error instanceof ApiError && error.status === 409)
        await client.invalidateQueries({ queryKey: ["fields", action.documentId] });
    },
    onSettled: () => { sending.current = false; },
  });
  const conflict = mutation.error instanceof ApiError && mutation.error.status === 409;
  const changed = edit !== null && (
    conflict || edit.review_seq !== field.review_seq ||
    edit.current_value !== field.current_value || edit.value_type !== field.value_type
  );
  const latestReview = field.reviews.at(-1);
  const approved = latestReview?.action === "approve";
  function send(input: ReviewInput) {
    // DOM events can repeat before React renders mutation.isPending.
    if (sending.current || (input.action === "approve" && approved)) return;
    sending.current = true;
    mutation.mutate({ documentId, fieldId: field.id, input });
  }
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
  const located = locatedFieldEvidence(field);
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
          tone={VALIDATION_TONES[field.validation_status]}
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
        <MethodBadge method={field.method} />
      </div>
      <div className="field-statuses">
        <EvidenceBadge field={field} />
        {field.current_value === null && field.normalized_value === null && field.review_seq === 0 && <Badge>{t.ui.notFound}</Badge>}
        {field.review_seq === 0 && <Badge>{t.ui.reviewPending}</Badge>}
        {latestReview && <Badge tone={latestReview?.action === "approve" ? "success" : latestReview?.action === "correct" ? "info" : "danger"}>
          {latestReview?.action === "approve" ? t.analyzer.approved : latestReview?.action === "correct" ? t.analyzer.corrected : t.ui.rejected}
        </Badge>}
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
          disabled={!located}
          onClick={onSource}
        >
          {located ? t.analyzer.source : t.analyzer.noSource}
        </Button>
        <div>
          <Button
            variant="outline"
            size="sm"
            disabled={mutation.isPending || field.current_value === null || approved}
            onClick={() =>
              send({
                action: "approve",
                expected_seq: field.review_seq,
              })
            }
          >
            {approved ? t.analyzer.approved : t.analyzer.approve}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={mutation.isPending}
            onClick={() => {
              if (sending.current) return;
              mutation.reset();
              setEdit({ review_seq: field.review_seq, current_value: field.current_value, value_type: field.value_type });
            }}
          >
            {t.analyzer.edit}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={mutation.isPending}
            onClick={() =>
              send({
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
      <FieldReviewHistory field={field} documentId={documentId} />
      <Dialog open={edit !== null} onOpenChange={(open) => { if (!open) setEdit(null); }}>
        <DialogContent
          title={t.analyzer.editTitle}
          description={t.analyzer.editHelp}
        >
          {edit && <form
            className="form-stack"
            aria-busy={mutation.isPending}
            onSubmit={(e) => {
              e.preventDefault();
              if (changed || sending.current) return;
              const data = new FormData(e.currentTarget);
              send({
                action: "correct",
                expected_seq: edit.review_seq,
                value: correctionValue(data),
                reason_code: data.get(
                  "reason_code",
                ) as ReviewInput["reason_code"],
                comment: String(data.get("comment")).trim(),
              });
            }}
          >
            {changed && <p role="alert">{t.analyzer.reviewChanged}</p>}
            <fieldset className="form-stack field-edit-inputs" disabled={mutation.isPending}>
              <FieldValueInputs
                type={edit.value_type}
                value={edit.current_value}
              />
              {edit.value_type === "decimal" && (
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
            </fieldset>
            <ApiProblem error={mutation.error} />
            <div className="dialog-actions">
              <Button
                type="button"
                variant="outline"
                onClick={() => setEdit(null)}
              >
                {t.common.cancel}
              </Button>
              <Button disabled={mutation.isPending || changed}>{t.common.save}</Button>
            </div>
          </form>}
        </DialogContent>
      </Dialog>
    </article>
  );
}
