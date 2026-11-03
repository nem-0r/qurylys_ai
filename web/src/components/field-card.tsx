"use client";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api/client";
import type { ExtractedField, ReviewInput } from "@/lib/api/types";
import { displayFieldValue } from "@/lib/field-values";
import { FieldValueInputs, correctionValue } from "./field-value-inputs";
import { ru } from "@/lib/i18n";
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
    ru.fields[field.field_name as keyof typeof ru.fields] ?? field.field_name;
  const value = (v: string | null) => {
    const display = displayFieldValue(v, field.value_type);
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
              ok: "Проверено правилом",
              warning: "Нужна проверка",
              error: "Замечание",
              unchecked: "Не проверено",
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
        <p>
          Новое извлечение: {value(field.candidate_value)} · Текущее:{" "}
          {value(field.current_value)}
        </p>
      )}
      <div className="field-meta">
        <span>
          {ru.analyzer.types[
            field.value_type as keyof typeof ru.analyzer.types
          ] ?? field.value_type}
        </span>
        <span>
          {ru.analyzer.methods[
            field.method as keyof typeof ru.analyzer.methods
          ] ?? field.method}
        </span>
      </div>
      {field.reviews.length > 0 && (
        <p className="small muted">
          {ru.analyzer.originalValue}: {value(field.normalized_value)}
        </p>
      )}
      <div className="field-actions">
        <Button
          variant="ghost"
          size="sm"
          disabled={!field.evidence.length}
          onClick={onSource}
        >
          {field.evidence.length ? ru.analyzer.source : ru.analyzer.noSource}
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
            {ru.analyzer.approve}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              mutation.reset();
              setEdit(true);
            }}
          >
            {ru.analyzer.edit}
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
          >
            Отклонить
          </Button>
        </div>
      </div>
      <ApiProblem error={mutation.error} />
      {mutation.error instanceof ApiError && mutation.error.status === 409 && (
        <p role="status">
          Данные обновлены. Проверьте актуальное значение и повторите решение.
        </p>
      )}
      <details className="review-history">
        <summary>
          {ru.analyzer.history} ({field.reviews.length.toLocaleString("ru-RU")})
        </summary>
        {!field.reviews.length ? (
          <p>{ru.analyzer.noHistory}</p>
        ) : (
          <ol>
            {field.reviews.map((r) => (
              <li key={r.id}>
                <strong>
                  {r.action === "approve"
                    ? ru.analyzer.approved
                    : r.action === "reject"
                      ? "Отклонено"
                      : ru.analyzer.corrected}
                </strong>{" "}
                · {r.reviewer} ·{" "}
                <time>{new Date(r.created_at).toLocaleString("ru-RU")}</time>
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
          title={ru.analyzer.editTitle}
          description={ru.analyzer.editHelp}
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
              <p className="small muted">
                Введите десятичное число с точкой, без разделителей тысяч.
              </p>
            )}
            <label>
              {ru.analyzer.reason}
              <select name="reason_code" required>
                <option value="wrong_value">Неверное значение</option>
                <option value="ocr_error">Ошибка OCR</option>
                <option value="wrong_field">Неверное поле</option>
                <option value="formatting">Форматирование</option>
                <option value="other">Другое</option>
              </select>
            </label>
            <label>
              Комментарий
              <textarea name="comment" maxLength={2000} />
            </label>
            <ApiProblem error={mutation.error} />
            <div className="dialog-actions">
              <Button
                type="button"
                variant="outline"
                onClick={() => setEdit(false)}
              >
                {ru.common.cancel}
              </Button>
              <Button disabled={mutation.isPending}>{ru.common.save}</Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </article>
  );
}
