"use client";
import { useI18n } from "./i18n-provider";
import { enumLabel } from "@/lib/enum-label";
import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api/client";
import type { ExtractedField, ReviewInput } from "@/lib/api/types";
import { displayFieldValue } from "@/lib/field-values";
import { FieldValueInputs, correctionValue } from "./field-value-inputs";
import { ApiProblem } from "./api-problem";
import { FieldReviewHistory } from "./field-review-history";
import { FieldValidationFindings } from "./field-validation-findings";
import { Badge, EvidenceBadge, MethodBadge } from "./ui/badge";
import { locatedFieldEvidence } from "@/lib/evidence";
import { fieldFlagBadges } from "@/lib/field-flags";
import { statusTone, VALIDATION_TONES } from "@/lib/status";
import { Button } from "./ui/button";
import { Dialog, DialogContent } from "./ui/dialog";
interface FieldCardProps {
  field: ExtractedField;
  documentId: string;
  projectId?: string;
  onSource: () => void;
  active: boolean;
  reviewBlocked?: boolean;
  retryFields?: () => void;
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
  projectId,
  onSource,
  active,
  reviewBlocked = false,
  retryFields,
}: FieldCardProps) {
  const { t, locale } = useI18n();
  // Freeze the displayed value/type/version for this editing visit, not every query refresh.
  const [edit, setEdit] = useState<EditingSnapshot | null>(null);
  const sending = useRef(false);
  const editButton = useRef<HTMLButtonElement>(null);
  const card = useRef<HTMLElement>(null);
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: (action: FieldDecision) => api.review(action.documentId, action.fieldId, action.input),
    retry: false,
    onSuccess: async (_review, action) => {
      await client.invalidateQueries({ queryKey: ["fields", action.documentId] }).catch(() => {});
      if (action.input.action === "correct") {
        // A correction now creates a fresh validation snapshot, including failures.
        await Promise.all([
          client.invalidateQueries({ queryKey: ["findings"] }).catch(() => {}),
          client.invalidateQueries({ queryKey: ["finding"] }).catch(() => {}),
        ]);
      }
      setEdit(null);
    },
    onError: async (error, action) => {
      // A transport/5xx failure may arrive after the append-only decision and
      // its revalidation committed. Reconcile reads, never replay the write.
      const uncertain = !(error instanceof ApiError) || error.status >= 500;
      if (uncertain || (error instanceof ApiError && error.status === 409)) {
        await Promise.all([
          client.invalidateQueries({ queryKey: ["fields", action.documentId] }).catch(() => {}),
          ...(action.input.action === "correct" ? [
            client.invalidateQueries({ queryKey: ["findings"] }).catch(() => {}),
            client.invalidateQueries({ queryKey: ["finding"] }).catch(() => {}),
          ] : []),
        ]);
      }
    },
    onSettled: () => { sending.current = false; },
  });
  const conflict = mutation.error instanceof ApiError && mutation.error.status === 409;
  const uncertain = !!mutation.error && (!(mutation.error instanceof ApiError) || mutation.error.status >= 500);
  const uncertaintyNotice = uncertain && <p role="status" className="small warning">
    {locale === "kk"
      ? "Шешімге жауап алынбады. Ол сақталған болуы мүмкін. Өрісті және тексеру нәтижесін жаңартып тексеріңіз; шешімді автоматты түрде қайталамаймыз."
      : "Ответ на решение не получен. Оно могло сохраниться. Проверьте обновлённое поле и результаты проверки; решение автоматически не повторяется."}
  </p>;
  const changed = edit !== null && (
    conflict || edit.review_seq !== field.review_seq ||
    edit.current_value !== field.current_value || edit.value_type !== field.value_type
  );
  const latestReview = field.reviews.at(-1);
  const approved = latestReview?.action === "approve";
  function send(input: ReviewInput) {
    // DOM events can repeat before React renders mutation.isPending.
    if (reviewBlocked || sending.current || (input.action === "approve" && approved)) return;
    sending.current = true;
    mutation.mutate({ documentId, fieldId: field.id, input });
  }
  const label =
    enumLabel(t.fields, field.field_name, t.ui.unknownField);
  const value = (v: string | null) => {
    const display = field.field_name === "doc_subtype" && v !== null
      ? { text: enumLabel(t.analyzer.docSubtypes, v, t.ui.unknownType), raw: false, title: undefined }
      : displayFieldValue(v, field.value_type, locale);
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
      ref={card}
      tabIndex={-1}
      className={`field-card ${active ? "field-active" : ""}`}
      id={field.id}
    >
      <div className="field-heading">
        <h3>{label}</h3>
        {latestReview ? <Badge tone={statusTone({ approve: "success", correct: "info", reject: "danger" }, latestReview.action)}>
          {enumLabel({ approve: t.analyzer.approved, correct: t.analyzer.corrected, reject: t.ui.rejected }, latestReview.action, t.ui.unknownResult)}
        </Badge> : null}
        <Badge
          tone={statusTone(VALIDATION_TONES, field.validation_status)}
        >
          {enumLabel({ ok: t.ui.checked, warning: t.ui.needsReview, error: t.ui.finding, unchecked: t.ui.unchecked }, field.validation_status, t.ui.unknownStatus)}
        </Badge>
      </div>
      <div className="field-value tabular-nums">
        {latestReview?.action === "reject" && field.current_value === null ? t.ui.rejected : value(field.current_value)}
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
          {enumLabel(t.analyzer.types, field.value_type, t.ui.unknownType)}
        </span>
        <MethodBadge method={field.method} />
      </div>
      <div className="field-statuses">
        <EvidenceBadge field={field} />
        {field.current_value === null && field.normalized_value === null && field.review_seq === 0 && <Badge>{t.ui.notFound}</Badge>}
        {field.review_seq === 0 && <Badge>{t.ui.reviewPending}</Badge>}
        {fieldFlagBadges(field, locale).map((flag) => (
          <Badge key={flag.kind} tone={flag.tone}>{flag.text}</Badge>
        ))}
      </div>
      {projectId && (field.validation_status === "warning" || field.validation_status === "error") && (
        <FieldValidationFindings projectId={projectId} field={field} />
      )}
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
            disabled={reviewBlocked || mutation.isPending || field.current_value === null || approved}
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
            ref={editButton}
            variant="ghost"
            size="sm"
            disabled={reviewBlocked || mutation.isPending}
            onClick={() => {
              if (reviewBlocked || sending.current) return;
              mutation.reset();
              setEdit({ review_seq: field.review_seq, current_value: field.current_value, value_type: field.value_type });
            }}
          >
            {t.analyzer.edit}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={reviewBlocked || mutation.isPending}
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
      {mutation.isSuccess && mutation.variables.input.action === "correct" && mutation.data.revalidation && (
        <p role="status" className={mutation.data.revalidation.status === "completed" ? "small success" : "small warning"}>
          {locale === "kk"
            ? mutation.data.revalidation.status === "completed" ? "Түзету сақталды. Детерминдік тексеру жаңартылды."
              : mutation.data.revalidation.status === "incomplete" ? "Түзету сақталды. Қайта тексеру аяқталды, бірақ кейбір деректер толық емес. Тексеру бөлімін ашыңыз."
                : "Түзету сақталды. Қайта тексерудің сәтті аяқталғаны расталмады. Тексеру бөлімінде тексеруді қайта іске қосыңыз; түзетуді қайта жіберудің қажеті жоқ."
            : mutation.data.revalidation.status === "completed" ? "Исправление сохранено. Детерминированная проверка обновлена."
              : mutation.data.revalidation.status === "incomplete" ? "Исправление сохранено. Повторная проверка завершена, но часть исходных данных неполная. Откройте раздел проверки."
                : "Исправление сохранено. Успешное завершение повторной проверки не подтверждено. Запустите проверку в разделе проверки; отправлять исправление повторно не нужно."}
        </p>
      )}
      <ApiProblem error={mutation.error} />
      {uncertaintyNotice}
      {mutation.error instanceof ApiError && mutation.error.status === 409 && (
        <p role="status">{t.ui.refreshed}</p>
      )}
      <FieldReviewHistory field={field} documentId={documentId} />
      <Dialog open={edit !== null} onOpenChange={(open) => { if (!open) setEdit(null); }}>
        <DialogContent
          title={t.analyzer.editTitle}
          description={t.analyzer.editHelp}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            // While a decision is pending the opener is disabled. Keep a stable
            // position in this field without moving focus again on completion.
            const target = editButton.current?.disabled ? card.current : editButton.current;
            if (target?.isConnected) target.focus();
          }}
        >
          {edit && <form
            className="form-stack"
            tabIndex={-1}
            aria-label={t.analyzer.editTitle}
            aria-busy={mutation.isPending}
            onSubmit={(e) => {
              e.preventDefault();
              if (reviewBlocked || changed || sending.current) return;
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
            {retryFields && <div role="status">
              <p>{t.analyzer.fieldsRefreshUncertain}</p>
              <Button type="button" variant="outline" disabled={mutation.isPending} onClick={(event) => {
                event.currentTarget.form?.focus();
                retryFields();
              }}>{t.common.retry}</Button>
            </div>}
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
            {uncertaintyNotice}
            <div className="dialog-actions">
              <Button
                type="button"
                variant="outline"
                onClick={() => setEdit(null)}
              >
                {t.common.cancel}
              </Button>
              <Button disabled={reviewBlocked || mutation.isPending || changed}>{t.common.save}</Button>
            </div>
          </form>}
        </DialogContent>
      </Dialog>
    </article>
  );
}
