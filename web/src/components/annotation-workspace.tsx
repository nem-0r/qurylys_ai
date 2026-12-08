"use client";
import Link from "next/link";
import { useUnsavedDeparture } from "./use-unsaved-departure";
import { useSearchParams } from "next/navigation";
import { Fragment, useCallback, useEffect, useId, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api/client";
import { annotationApi, saveLabelBatches, uncertainAnnotationWrite } from "@/lib/api/annotation";
import { invalidateAnnotationPublication } from "@/lib/annotation-cache";
import type { AnnotationEvidence, AnnotationForm, AnnotatorRole, LabelsSubmit, SystemValues } from "@/lib/api/annotation-types";
import {
  BOQ_COLUMNS, cellsFromLabels, labelErrorsOf, labelsFromCells, lineKeysOf, missingToKey, missingUnits, NO_LINES,
  nextLineKey, pointsEvidence, splitUnitKey, unitKey, type Cell, type Cells, type UnitError,
} from "@/lib/annotation";
import { annotationCopy, fieldLabel, labelErrorText, rowKindLabel, type AnnotationCopy } from "@/lib/annotation-copy";
import { formatNumber } from "@/lib/number-format";
import { AnnotationProblem, problemSlug } from "./annotation-problem";
import { ErrorState, Loading, PageHeading } from "./feedback";
import { useI18n } from "./i18n-provider";
import { PdfViewer, type PdfPick } from "./pdf-viewer";
import { useAccessRefusal } from "./use-access-refusal";
import { useDocumentSource } from "./use-document-source";
import { ModeBadge } from "./annotation-page";
import { Ident } from "./ident";
import { Button } from "./ui/button";

const hintFor = (copy: AnnotationCopy, type: string): string | undefined =>
  type === "date" ? copy.hintDate : type === "decimal" ? copy.hintAmount : type === "deadline" ? copy.hintDeadline : type === "party" ? copy.hintParty : undefined;

/** Include incomplete cells too: notes/evidence must never disappear silently. */
function draftSnapshot(cells: Cells, lines: readonly string[]): string {
  return JSON.stringify([Object.entries(cells).filter(([, cell]) =>
    cell.flag !== "value" || cell.raw || cell.comment || cell.evidence)
    .sort(([a], [b]) => a.localeCompare(b)).map(([key, cell]) =>
      [key, cell.flag, cell.raw, cell.comment ?? "", cell.evidence ?? null]), [...lines].sort()]);
}

/** Route entry: reads ?document=&annotator=&role=. */
export function AnnotationWorkspacePage({ taskId }: { taskId: string }) {
  const params = useSearchParams();
  const documentId = params.get("document") ?? "";
  const annotator = params.get("annotator") ?? "";
  const role = params.get("role") === "B" ? "B" : "A";
  return <AnnotationWorkspace taskId={taskId} documentId={documentId} annotator={annotator} role={role} />;
}

/**
 * BLIND GUARANTEE: this screen only reads the task form (which has `system: null` for blind tasks) and the
 * document's own metadata/original PDF. It never calls extraction fields, BoQ lines, findings, validation or
 * page-analysis endpoints, and ignores `form.system` unless the form itself reports mode "assisted".
 */
export function AnnotationWorkspace({ taskId, documentId, annotator, role }: { taskId: string; documentId: string; annotator: string; role: AnnotatorRole }) {
  return <Workspace key={JSON.stringify([taskId, documentId, annotator, role])} taskId={taskId} documentId={documentId} annotator={annotator} role={role} />;
}

function Workspace({ taskId, documentId, annotator, role }: { taskId: string; documentId: string; annotator: string; role: AnnotatorRole }) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const form = useQuery({
    queryKey: ["annotation-form", taskId, documentId, annotator, role],
    queryFn: () => annotationApi.form(taskId, documentId, annotator, role),
    enabled: !!documentId && !!annotator,
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
  // A previous visit may have committed only part of a save. Do not initialize
  // a new editor from that invalidated cache while its replacement GET runs:
  // editable forms intentionally retain their initial local cells on refresh.
  const [awaitingFreshForm, setAwaitingFreshForm] = useState(form.isStale);
  if (awaitingFreshForm && form.isSuccess && !form.isStale) setAwaitingFreshForm(false);
  const document = useQuery({ queryKey: ["document", documentId], queryFn: () => api.document(documentId), enabled: !!documentId });
  const refusal = useAccessRefusal(["annotation-form", taskId, documentId, annotator, role], form.error);
  const documentRefusal = useAccessRefusal(["document", documentId], document.error);
  const original = useDocumentSource(refusal || documentRefusal ? undefined : document.data);
  const retryDocument = () => { void document.refetch(); };
  const retryForm = () => {
    if (documentRefusal) retryDocument();
    if (refusal || !form.data || form.isError || awaitingFreshForm) void form.refetch();
  };
  if (!documentId || !annotator) return <ErrorState retry={() => undefined} error={new ApiError(404, { status: 404, title: "Not found" })} />;
  if (form.isPending || (awaitingFreshForm && !form.isError)) return <Loading />;
  if (refusal || documentRefusal || !form.data || awaitingFreshForm) return (
    <>
      <PageHeading title={copy.workspace} description="" action={<Link className="button button-outline" href={`/research/annotation/${encodeURIComponent(taskId)}`}>{copy.workspaceBack}</Link>} />
      <AnnotationProblem error={refusal ?? documentRefusal ?? form.error} />
      <Button type="button" variant="outline" disabled={form.isFetching || document.isFetching} onClick={retryForm}>{copy.refresh}</Button>
    </>
  );
  return (
    <>
      <PageHeading
        eyebrow={copy.workspace}
        title={document.data?.filename_original ?? documentId}
        description={form.data.mode === "blind" ? copy.blindBanner : copy.assistedBanner}
        action={<Link className="button button-outline" href={`/research/annotation/${encodeURIComponent(taskId)}`}>{copy.workspaceBack}</Link>}
      />
      <p className="ann-who">
        {copy.annotatorLine}: <strong>{annotator}</strong> · {copy.roleLabel}: <strong>{role}</strong> · <ModeBadge mode={form.data.mode} /> · <Ident value={form.data.guideline_version} />
      </p>
      {form.isError && <div className="notice" role="status">
        <p>{copy.formRefreshFailed}</p>
        <Button type="button" variant="outline" disabled={form.isFetching || document.isFetching} onClick={retryForm}>{copy.refresh}</Button>
      </div>}
      {document.isError && document.data && <div className="notice" role="status">
        <p>{copy.documentRefreshFailed}</p>
        <Button type="button" variant="outline" disabled={document.isFetching} onClick={retryDocument}>{copy.refresh}</Button>
      </div>}
      <WorkspaceEditor
        // Editable drafts survive refreshes; read-only values must match the
        // authoritative submitted snapshot, including submissions in another tab.
        key={JSON.stringify([taskId, documentId, annotator, role, form.data.submitted ? form.data.labels.map((label) => label.id) : null])}
        taskId={taskId} documentId={documentId} annotator={annotator} role={role} form={form.data} readBlocked={form.isError || document.isError}
        pdf={
          document.isError && !document.data ? { error: true, retry: retryDocument } : original.source?.url ? { url: original.source.url } : original.source?.error ? { error: true, retry: original.retry } : undefined
        }
      />
    </>
  );
}

type PdfState = { url: string; error?: undefined; retry?: undefined } | { error: true; retry: () => void; url?: undefined } | undefined;

function WorkspaceEditor({ taskId, documentId, annotator, role, form, pdf, readBlocked }: {
  taskId: string; documentId: string; annotator: string; role: AnnotatorRole; form: AnnotationForm; pdf: PdfState; readBlocked: boolean;
}) {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const client = useQueryClient();
  const container = useRef<HTMLDivElement>(null);
  const addLineButton = useRef<HTMLButtonElement>(null);
  const isBoq = form.schema === "boq_v1";
  const [cells, setCells] = useState<Cells>(() => cellsFromLabels(form.labels));
  const [persistedUnits, setPersistedUnits] = useState(() => new Set(form.labels.map((label) => unitKey(label.field_name, label.line_key))));
  const [uncertainCells, setUncertainCells] = useState<Cells>({});
  const uncertainUnits = new Set(Object.keys(uncertainCells));
  const savedLines = new Set([...persistedUnits, ...form.labels.map((label) => unitKey(label.field_name, label.line_key))]
    .map((key) => splitUnitKey(key).lineKey).filter(Boolean));
  const uncertainLines = new Set([...uncertainUnits].map((key) => splitUnitKey(key).lineKey).filter(Boolean));
  const [lines, setLines] = useState<string[]>(() => lineKeysOf(cellsFromLabels(form.labels)));
  const allocatedLines = useRef(lines);
  const [savedDraft, setSavedDraft] = useState(() => ({ cells, lines }));
  const sentDraft = useRef(savedDraft);
  const savedSnapshot = draftSnapshot(savedDraft.cells, savedDraft.lines);
  const dirty = draftSnapshot(cells, lines) !== savedSnapshot ||
    (uncertainUnits.size > 0 && draftSnapshot({ ...savedDraft.cells, ...uncertainCells }, savedDraft.lines) !== savedSnapshot);
  useUnsavedDeparture(dirty, copy.leaveUnsaved);
  const [newLinePage, setNewLinePage] = useState<number>(form.sampled_pages?.[0] ?? 1);
  const [active, setActive] = useState<string | null>(null);
  const [page, setPage] = useState<number | null>(null);
  const [nav, setNav] = useState<{ evidence: AnnotationEvidence; key: number } | undefined>(() =>
    isBoq && form.sampled_pages?.length ? { evidence: pointsEvidence(form.sampled_pages[0]), key: 0 } : undefined);
  const [missing, setMissing] = useState<string[]>([]);
  const missingHelpId = useId();
  const [notice, setNotice] = useState<string>();
  const [fieldErrors, setFieldErrors] = useState<Record<string, UnitError & { rejectedPage?: number }>>({});
  const [submitted, setSubmitted] = useState(form.submitted);
  const readOnly = submitted || form.submitted;
  // Blind forms never carry system values; ignore them even if a faulty server sent some.
  const system: SystemValues | null = form.mode === "assisted" ? form.system : null;
  const missingKeys = new Set(missing.map(missingToKey).filter((k): k is string => !!k));

  const patch = useCallback((key: string, change: Partial<Cell>) => {
    setCells((current) => ({ ...current, [key]: { ...(current[key] ?? { flag: "value" as const, raw: "" }), ...change } }));
    // A comment/evidence edit or whitespace does not resolve a missing
    // decision. Keep every other reported gap visible until it is corrected.
    if ((change.flag && change.flag !== "value") || change.raw?.trim()) {
      setMissing((current) => current.filter((item) => missingToKey(item) !== key));
    }
    setNotice(undefined);
    setFieldErrors((current) => {
      const error = current[key];
      if (!error) return current;
      // A rejected value and its evidence are independent. Notes or PDF
      // selections cannot correct an invalid date/amount; changing the value
      // cannot repair an out-of-range evidence page. Evidence text/box edits
      // on that same page cannot repair it either. Compare the rejected POST
      // page, so the error stays attached to the actual refused snapshot.
      const relevantEdit = error.code === "evidence-page"
        ? Object.hasOwn(change, "evidence") && change.evidence?.page_no !== error.rejectedPage
        : Object.hasOwn(change, "raw") || Object.hasOwn(change, "flag");
      if (!relevantEdit) return current;
      const rest = { ...current };
      delete rest[key];
      return rest;
    });
  }, []);
  const errorText = (key: string) => fieldErrors[key] ? labelErrorText(copy, fieldErrors[key].code) : undefined;
  const errorDescription = (key: string, fieldErrorId: string) =>
    fieldErrors[key] ? fieldErrorId : missingKeys.has(key) ? missingHelpId : undefined;
  const toggle = (key: string, flag: "not_present" | "ambiguous") => {
    setActive(key);
    const current = cells[key];
    patch(key, { flag: current?.flag === flag ? "value" : flag });
  };
  function onPick(pick: PdfPick) {
    if (readOnly || save.isPending) return;
    if (!active) return setNotice(copy.pickNeedsField);
    patch(active, { evidence: pointsEvidence(pick.page, pick.bbox) });
    setNotice(undefined);
  }
  const attachPage = (key: string) => {
    if (page === null || !pdf?.url) return;
    const previous = cells[key]?.evidence;
    // Coordinates and spans belong to their original page only.
    patch(key, { evidence: previous?.page_no === page ? previous : pointsEvidence(page) });
  };
  const clearEvidence = (key: string) => patch(key, { evidence: undefined });
  const goTo = (evidence: AnnotationEvidence) => setNav((current) => ({ evidence, key: (current?.key ?? 0) + 1 }));

  const sending = useRef(false);
  const acknowledgedParts = useRef(0);
  const save = useMutation({
    mutationFn: (input: LabelsSubmit) => saveLabelBatches(taskId, documentId, input, (labels) => {
      acknowledgedParts.current++;
      // Each confirmed portion changes the persisted baseline, even if a later
      // request fails. Keep the exact sent editor values (including whitespace
      // and inactive raw text) so only subsequent local edits trigger departure.
      const sent = sentDraft.current;
      setSavedDraft((current) => {
        const nextCells = { ...current.cells };
        for (const label of labels) {
          const key = unitKey(label.field_name, label.line_key);
          nextCells[key] = sent.cells[key];
        }
        return { cells: nextCells, lines: [...new Set([...current.lines, ...lineKeysOf(nextCells)])] };
      });
      // A later portion can fail. These heads already exist on the server,
      // so their rows cannot be removed or their values silently omitted.
      setPersistedUnits((current) => new Set([...current, ...labels.map((label) => unitKey(label.field_name, label.line_key))]));
      const confirmedKeys = new Set(labels.map((label) => unitKey(label.field_name, label.line_key)));
      setUncertainCells((current) => Object.fromEntries(Object.entries(current).filter(([key]) => !confirmedKeys.has(key))));
    }, (labels) => {
      // Lock only the portion actually sent, not any later unsent rows. These
      // units may exist already; omitting a cleared cell cannot delete a head.
      setUncertainCells((current) => {
        const next = { ...current };
        for (const label of labels) {
          const key = unitKey(label.field_name, label.line_key);
          const previous = current[key];
          const baseline = savedDraft.cells[key];
          // A later lost response cannot disprove an earlier commit. Retain a
          // possible head differing from the confirmed baseline until this
          // unit is acknowledged. One divergent snapshot suffices, keeping
          // memory bounded even after many failed attempts on the same cell.
          if (!previous || draftSnapshot({ [key]: previous }, []) ===
            draftSnapshot(baseline ? { [key]: baseline } : {}, [])) {
            next[key] = sentDraft.current.cells[key];
          }
        }
        return next;
      });
    }),
    onSuccess: async (result, input) => {
      setUncertainCells({});
      setSavedDraft(sentDraft.current);
      // A successful write persists even if the subsequent GET fails or is stale.
      setPersistedUnits((current) => new Set([...current, ...input.labels.map((label) => unitKey(label.field_name, label.line_key))]));
      setMissing([]);
      setFieldErrors({});
      // Another tab may have submitted before this draft request. The POST
      // status remains authoritative even if its follow-up GET fails or is stale.
      if (input.submit || result.submitted) {
        setSubmitted(true);
        setNotice(input.submit ? copy.submittedOk : undefined);
      } else setNotice(copy.draftSaved);
      await Promise.all([
        client.invalidateQueries({ queryKey: ["annotation-form", taskId, documentId, annotator, role], refetchType: "all" }),
        invalidateAnnotationPublication(client, taskId),
      ]);
    },
    onError: async (error, input) => {
      if (acknowledgedParts.current > 0) {
        setNotice(copy.partialDraftSaved);
      }
      if (uncertainAnnotationWrite(error)) setNotice(acknowledgedParts.current > 0
        ? `${copy.partialDraftSaved} ${copy.saveOutcomeUnknown}` : copy.saveOutcomeUnknown);
      if (acknowledgedParts.current > 0 || uncertainAnnotationWrite(error)) {
        // A lost response can follow a committed FIRST portion too. A transport,
        // decoding or server failure does not prove rollback. Require fresh
        // heads on the next visit, without overwriting this rejected draft or
        // treating uncertain writes as acknowledged for the saved baseline.
        await Promise.all([
          client.invalidateQueries({ queryKey: ["annotation-form", taskId, documentId, annotator, role], refetchType: "none" }),
          invalidateAnnotationPublication(client, taskId),
        ]);
      }
      if (error instanceof ApiError && problemSlug(error) === "assignment-already-submitted") {
        // The server refused this stale draft under its submission lock. Never
        // re-enable editing if the authoritative follow-up read fails.
        setSubmitted(true);
        setNotice(undefined);
        await Promise.all([
          client.invalidateQueries({ queryKey: ["annotation-form", taskId, documentId, annotator, role], refetchType: "all" }),
          invalidateAnnotationPublication(client, taskId),
        ]);
      }
      if (error instanceof ApiError && problemSlug(error) === "incomplete-submission") setMissing(error.problem.missing ?? []);
      if (error instanceof ApiError && problemSlug(error) === "invalid-label") {
        const rejectedPages = new Map(input.labels.map((label) => [unitKey(label.field_name, label.line_key), label.evidence?.page_no]));
        setFieldErrors(Object.fromEntries(Object.entries(labelErrorsOf(error.problem)).map(([key, issue]) => [key, {
          ...issue, rejectedPage: rejectedPages.get(key),
        }])));
      }
    },
    onSettled: () => { sending.current = false; },
    retry: false,
  });
  useEffect(() => {
    // onError runs while the mutation still disables the fieldset. Focus only
    // after React commits the unlocked controls, once per rejected request.
    if (save.isPending || !(save.error instanceof ApiError)) return;
    const slug = problemSlug(save.error);
    const gaps = slug === "incomplete-submission" ? save.error.problem.missing ?? [] : [];
    const keys = new Set(slug === "invalid-label" ? Object.keys(labelErrorsOf(save.error.problem))
      : gaps.map(missingToKey).filter((key): key is string => key !== null));
    // Backend errors may arrive in payload order rather than visual order.
    const first = [...container.current?.querySelectorAll<HTMLElement>("[data-unit]") ?? []]
      .find((input) => keys.has(input.dataset.unit ?? "") && !input.matches(":disabled"));
    if (first) first.focus();
    else if (gaps.includes(NO_LINES)) addLineButton.current?.focus();
  }, [save.isPending, save.error]);
  function startSave(final: boolean) {
    // Draft and final saves share a synchronous fence before the pending render.
    if (sending.current || readOnly || readBlocked) return;
    if (!final) {
      // Draft POSTs merge with prior heads: omitting a cleared cell does not
      // delete its saved value. Require an explicit replacement decision.
      const saved = new Set([...persistedUnits, ...form.labels.map((label) => unitKey(label.field_name, label.line_key))]);
      const unsaveable = Object.entries(cells).filter(([key, cell]) =>
        cell.flag === "value" && !cell.raw.trim() && (saved.has(key) || uncertainUnits.has(key) || cell.evidence || cell.comment?.trim()));
      if (unsaveable.length) {
        setMissing([]);
        setNotice(undefined);
        setFieldErrors(Object.fromEntries(unsaveable.map(([key]) => [key, {
          code: saved.has(key) ? "saved-value-cleared" : uncertainUnits.has(key) ? "uncertain-value-cleared" : "draft-value-required", message: "",
        }])));
        focusUnit(unsaveable[0][0]);
        return;
      }
    }
    // Same rule as the server, checked first so the annotator sees every gap without a round trip.
    const gaps = final ? missingUnits(form.schema, cells, lines) : [];
    if (gaps.length) {
      setMissing(gaps);
      setNotice(undefined);
      // Put keyboard users at the first decision they need to complete.
      const first = missingToKey(gaps[0]);
      if (first) focusUnit(first);
      else addLineButton.current?.focus();
      return;
    }
    const input = { annotator, role, labels: labelsFromCells(cells), submit: final };
    sentDraft.current = { cells, lines };
    acknowledgedParts.current = 0;
    sending.current = true;
    save.mutate(input);
  }
  function focusUnit(key: string) {
    container.current?.querySelector<HTMLElement>(`[data-unit="${CSS.escape(key)}"]`)?.focus();
  }
  function move(target: HTMLElement, direction: 1 | -1) {
    const col = target.dataset.col, row = Number(target.dataset.row);
    container.current?.querySelector<HTMLElement>(`[data-col="${CSS.escape(col ?? "")}"][data-row="${row + direction}"]`)?.focus();
  }
  function onKeyDown(event: React.KeyboardEvent<HTMLElement>, key: string) {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "Enter") {
      // Keep native form submission out of cell navigation, including Shift+Enter.
      event.preventDefault();
      move(event.currentTarget, event.shiftKey ? -1 : 1);
    } else if (event.altKey && event.code === "Digit0") {
      event.preventDefault();
      if (!readOnly) toggle(key, "not_present");
    } else if (event.altKey && event.code === "Slash") {
      event.preventDefault();
      if (!readOnly) toggle(key, "ambiguous");
    }
  }
  function addLine(targetPage: number, seed?: Partial<Record<string, string>>) {
    if (readOnly || readBlocked || sending.current) return;
    // Reserve before React renders: rapid additions must never share a cell key.
    const key = nextLineKey(allocatedLines.current, targetPage);
    allocatedLines.current = [...allocatedLines.current, key];
    setLines(allocatedLines.current);
    setCells((current) => {
      const next = { ...current, [unitKey("row_kind", key)]: { flag: "value" as const, raw: seed?.row_kind ?? "item" } };
      for (const column of BOQ_COLUMNS) if (seed?.[column]) next[unitKey(column, key)] = { flag: "value", raw: seed[column]! };
      return next;
    });
    setMissing((current) => current.filter((item) => item !== NO_LINES));
    setNotice(undefined);
    queueMicrotask(() => focusUnit(unitKey("item_code", key)));
  }
  function removeLine(key: string) {
    if (readOnly || readBlocked || sending.current || savedLines.has(key) || uncertainLines.has(key)) return;
    allocatedLines.current = allocatedLines.current.filter((k) => k !== key);
    setLines(allocatedLines.current);
    setCells((current) => Object.fromEntries(Object.entries(current).filter(([k]) => !k.endsWith(`|${key}`))));
    // A removed row cannot remain the target of a later PDF selection.
    setActive((current) => current?.endsWith(`|${key}`) ? null : current);
    setMissing((current) => current.filter((item) => !missingToKey(item)?.endsWith(`|${key}`)));
    setFieldErrors((current) => Object.fromEntries(Object.entries(current).filter(([k]) => !k.endsWith(`|${key}`))));
    setNotice(undefined);
    addLineButton.current?.focus();
  }

  const saveSlug = save.error ? problemSlug(save.error) : "";
  // Structured rejections are owned by the editable per-cell error state.
  // Once edited, do not resurrect the original immutable mutation response.
  // Legacy unstructured errors still need the generic localized fallback.
  const hasStructuredRejection = save.error instanceof ApiError && Object.keys(labelErrorsOf(save.error.problem)).length > 0;
  const hideGenericProblem = saveSlug === "incomplete-submission" || (saveSlug === "invalid-label" && hasStructuredRejection);
  const activeLabel = active ? describeUnit(copy, active) : undefined;
  const activeCell = active ? cells[active] : undefined;

  return (
    <div className="ann-workspace">
      <div className="ann-pdf" aria-label={copy.evidence}>
        {isBoq && !!form.sampled_pages?.length && (
          <div className="ann-actions" role="group" aria-label={copy.sampledPages}>
            <span>{copy.sampledPages}:</span>
            {form.sampled_pages.map((samplePage) => (
              <Button key={samplePage} type="button" size="sm" variant="outline" onClick={() => goTo(pointsEvidence(samplePage))}>
                {copy.evidencePage} {formatNumber(samplePage)}
              </Button>
            ))}
          </div>
        )}
        {pdf?.url ? (
          <PdfViewer fileUrl={pdf.url} pickKey={active} onPick={readOnly || save.isPending ? undefined : onPick} onPageChange={setPage} {...(nav ? { sourcePage: nav.evidence.page_no, sourceBbox: nav.evidence.bbox ?? undefined, selectionKey: nav.key } : {})} />
        ) : pdf?.error ? (
          <div className="error" role="alert"><p>{copy.pdfFailed}</p><Button type="button" variant="outline" onClick={pdf.retry}>{copy.refresh}</Button></div>
        ) : <p role="status">{copy.loadingDocument}</p>}
        <p className="muted">{copy.evidenceHint}</p>
      </div>
      <div className="ann-form" ref={container}>
        {readOnly && <p className="notice" role="status">{copy.alreadySubmitted}</p>}
        {system && <p className="notice" role="note">{copy.assistedBanner}</p>}
        <p className="muted">{copy.keyboardHint}</p>
        <form noValidate onSubmit={(e) => { e.preventDefault(); startSave(true); }} aria-label={isBoq ? copy.boqLines : copy.contractFields}>
          {!isBoq ? (
            <fieldset disabled={readOnly || save.isPending} className="ann-fields">
              <legend>{copy.contractFields}</legend>
              {form.fields.map((field, index) => {
                const key = unitKey(field.name);
                const cell = cells[key];
                const flag = cell?.flag ?? "value";
                const hint = system?.fields.find((f) => f.field_name === field.name);
                return (
                  <div key={field.name} className="ann-field" onFocusCapture={() => setActive(key)} data-invalid={missingKeys.has(key) || !!fieldErrors[key] || undefined}>
                    <label htmlFor={`ann-${field.name}`}>{fieldLabel(copy, field.name)}</label>
                    <input
                      id={`ann-${field.name}`} name={field.name} data-unit={key} data-col="v" data-row={index}
                      value={flag === "value" ? (cell?.raw ?? "") : flag === "not_present" ? copy.notPresentCell : copy.ambiguousCell}
                      readOnly={flag !== "value"} aria-invalid={missingKeys.has(key) || !!fieldErrors[key]} aria-describedby={errorDescription(key, `ann-err-${field.name}`)} placeholder={hintFor(copy, field.value_type)}
                      onFocus={() => setActive(key)} onChange={(e) => patch(key, { flag: "value", raw: e.target.value })}
                      onKeyDown={(e) => onKeyDown(e, key)}
                    />
                    {fieldErrors[key] && <p className="ann-field-error" id={`ann-err-${field.name}`} role="alert" data-error-code={fieldErrors[key].code}>{errorText(key)}</p>}
                    <div className="ann-flags">
                      <Button type="button" size="sm" variant="outline" aria-pressed={flag === "not_present"} onClick={() => toggle(key, "not_present")}>{copy.notPresent}</Button>
                      <Button type="button" size="sm" variant="outline" aria-pressed={flag === "ambiguous"} onClick={() => toggle(key, "ambiguous")}>{copy.ambiguous}</Button>
                    </div>
                    {!readOnly && <EvidenceChip copy={copy} evidence={cell?.evidence} onGo={goTo} />}
                    <textarea className="ann-comment" name={`comment-${field.name}`} rows={2} maxLength={2000} placeholder={copy.comment}
                      aria-label={`${copy.commentLabel}: ${fieldLabel(copy, field.name)}`} value={cell?.comment ?? ""}
                      onChange={(e) => patch(key, { comment: e.target.value })} />
                    {hint && (
                      <p className="ann-hint" data-system-hint>
                        <span className="badge badge-warning"><span>{copy.systemHint}</span></span>{" "}
                        <code>{hint.normalized_value ?? hint.raw_value ?? copy.noHint}</code>
                        {hint.raw_value && <Button type="button" size="sm" variant="ghost" onClick={() => patch(key, { flag: "value", raw: hint.raw_value! })}>{copy.useHint}</Button>}
                      </p>
                    )}
                  </div>
                );
              })}
            </fieldset>
          ) : (
            <fieldset disabled={readOnly || save.isPending} className="ann-fields">
              <legend>{copy.boqLines} · {copy.sampledPages}: {form.sampled_pages?.map((p) => formatNumber(p)).join(", ") ?? "—"}</legend>
              {!lines.length && <p className="muted">{copy.noLines}</p>}
              {!!lines.length && (
                <div className="table-scroll">
                  <table className="ann-grid-table">
                    <thead><tr>
                      <th scope="col">{copy.lineKey}</th>
                      {form.fields.map((f) => <th key={f.name} scope="col">{fieldLabel(copy, f.name)}</th>)}
                      <th scope="col"><span className="sr-only">{copy.removeLine}</span></th>
                    </tr></thead>
                    <tbody>
                      {lines.map((lineKey, row) => (
                        <Fragment key={lineKey}>
                        <tr>
                          <th scope="row"><code>{lineKey}</code></th>
                          {form.fields.map((field) => {
                            const key = unitKey(field.name, lineKey);
                            const cell = cells[key];
                            const flag = cell?.flag ?? "value";
                            const label = `${fieldLabel(copy, field.name)} ${lineKey}`;
                            return (
                              <td key={field.name} onFocusCapture={() => setActive(key)} data-invalid={missingKeys.has(key) || !!fieldErrors[key] || undefined}>
                                {field.name === "row_kind" && flag === "value" ? (
                                  <select aria-label={label} data-unit={key} data-col={field.name} data-row={row} value={cell?.raw ?? ""}
                                    aria-invalid={missingKeys.has(key) || !!fieldErrors[key]} aria-describedby={errorDescription(key, `ann-err-${key}`)} onFocus={() => setActive(key)} onKeyDown={(e) => onKeyDown(e, key)}
                                    onChange={(e) => patch(key, { flag: "value", raw: e.target.value })}>
                                    <option value="" />
                                    {(form.row_kinds ?? []).map((k) => <option key={k} value={k}>{rowKindLabel(copy, k)}</option>)}
                                  </select>
                                ) : (
                                  <input aria-label={label} data-unit={key} data-col={field.name} data-row={row}
                                    value={flag === "value" ? (cell?.raw ?? "") : flag === "not_present" ? copy.notPresentCell : copy.ambiguousCell}
                                    readOnly={flag !== "value"} aria-invalid={missingKeys.has(key) || !!fieldErrors[key]} aria-describedby={errorDescription(key, `ann-err-${key}`)}
                                    onFocus={() => setActive(key)} onKeyDown={(e) => onKeyDown(e, key)}
                                    onChange={(e) => patch(key, { flag: "value", raw: e.target.value })} />
                                )}
                                {fieldErrors[key] && <p className="ann-field-error" id={`ann-err-${key}`} role="alert" data-error-code={fieldErrors[key].code}>{errorText(key)}</p>}
                                <span className="ann-cell-flags">
                                  <button type="button" tabIndex={-1} aria-pressed={flag === "not_present"} aria-label={`${copy.notPresentShort}: ${label}`} onClick={() => toggle(key, "not_present")}>∅</button>
                                  <button type="button" tabIndex={-1} aria-pressed={flag === "ambiguous"} aria-label={`${copy.ambiguousShort}: ${label}`} onClick={() => toggle(key, "ambiguous")}>?</button>
                                  {cell?.evidence && <span className="muted">{copy.evidencePage} {cell.evidence.page_no}</span>}
                                </span>
                              </td>
                            );
                          })}
                          <td>
                            <Button type="button" size="sm" variant="ghost" disabled={savedLines.has(lineKey) || uncertainLines.has(lineKey)}
                              title={savedLines.has(lineKey) ? copy.removeLocked : uncertainLines.has(lineKey) ? copy.removeUncertainLocked : undefined} aria-label={`${copy.removeLine} ${lineKey}`}
                              onClick={() => removeLine(lineKey)}>×</Button>
                          </td>
                        </tr>
                        <tr className="ann-comment-row">
                          <td colSpan={form.fields.length + 2} onFocusCapture={() => setActive(unitKey("row_kind", lineKey))}>
                            <textarea className="ann-comment" name={`comment-${lineKey}`} rows={1} maxLength={2000} placeholder={`${copy.lineComment} ${lineKey}`}
                              aria-label={`${copy.lineComment} ${lineKey}`} value={cells[unitKey("row_kind", lineKey)]?.comment ?? ""}
                              onChange={(e) => patch(unitKey("row_kind", lineKey), { comment: e.target.value })} />
                          </td>
                        </tr>
                        </Fragment>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <div className="ann-actions">
                <label className="inline-label">{copy.addLineOnPage}
                  <select name="new-line-page" value={newLinePage} onChange={(e) => setNewLinePage(Number(e.target.value))}>
                    {(form.sampled_pages ?? []).map((p) => <option key={p} value={p}>{formatNumber(p)}</option>)}
                  </select>
                </label>
                <Button ref={addLineButton} type="button" variant="outline" aria-describedby={missing.includes(NO_LINES) ? missingHelpId : undefined} onClick={() => addLine(newLinePage)}>{copy.addLine}</Button>
              </div>
            </fieldset>
          )}
          {readOnly && Object.entries(cells).some(([, cell]) => cell.evidence) && (
            <div className="ann-evidence" role="group" aria-label={copy.evidence}>
              <strong>{copy.evidence}</strong>
              <ul>
                {Object.entries(cells).filter(([, cell]) => cell.evidence).map(([key, cell]) => (
                  <li key={key}>
                    {describeUnit(copy, key)}{" "}
                    <EvidenceChip copy={copy} evidence={cell.evidence} onGo={goTo} label={describeUnit(copy, key)} />
                  </li>
                ))}
              </ul>
            </div>
          )}
          {activeLabel && !readOnly && (
            <div className="ann-evidence" role="group" aria-label={`${copy.evidence}: ${activeLabel}`}>
              <strong>{copy.evidence}: {activeLabel}</strong>{" "}
              <EvidenceChip copy={copy} evidence={activeCell?.evidence} onGo={goTo} />
              <div className="ann-actions">
                <Button type="button" size="sm" variant="outline" disabled={save.isPending || page === null || !pdf?.url} onClick={() => attachPage(active!)}>{copy.evidenceAttachPage} ({page === null ? "—" : formatNumber(page)})</Button>
                <Button type="button" size="sm" variant="ghost" disabled={save.isPending || !activeCell?.evidence} onClick={() => clearEvidence(active!)}>{copy.evidenceClear}</Button>
              </div>
              <label>{copy.evidenceText}
                <input name="evidence-text" disabled={save.isPending || !activeCell?.evidence} value={activeCell?.evidence?.text ?? ""}
                  onChange={(e) => patch(active!, { evidence: { ...activeCell!.evidence!, text: e.target.value || null } })} maxLength={2000} />
              </label>
            </div>
          )}
          {system && isBoq && <SystemLines copy={copy} system={system} disabled={readOnly || save.isPending} onAdopt={addLine} />}
          {notice && <p className="notice" role="status">{notice}</p>}
          {!!missing.length && (
            <div className="error" role="alert" data-testid="missing-fields">
              <strong>{copy.missingTitle}</strong>
              <p id={missingHelpId}>{missing.includes(NO_LINES) ? copy.missingNoLines : copy.missingHelp}</p>
              <ul>
                {missing.map((item) => {
                  const key = missingToKey(item);
                  return (
                    <li key={item}>
                      {key ? <button type="button" className="link-button" onClick={() => focusUnit(key)}>{describeUnit(copy, key)}</button> : <span>{item === NO_LINES ? copy.missingNoLines : item}</span>}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
          {Object.keys(fieldErrors).length > 0 && <p className="error" role="alert">{copy.errFixFields}</p>}
          <AnnotationProblem error={hideGenericProblem ? null : save.error} />
          {!readOnly && (
            <div className="ann-actions">
              <Button type="button" variant="outline" disabled={save.isPending || readBlocked} onClick={() => startSave(false)}>{save.isPending ? copy.saving : copy.saveDraft}</Button>
              <Button type="submit" disabled={save.isPending || readBlocked}>{copy.submit}</Button>
            </div>
          )}
        </form>
      </div>
    </div>
  );
}

function describeUnit(copy: AnnotationCopy, key: string): string {
  const at = key.indexOf("|");
  const field = key.slice(0, at), line = key.slice(at + 1);
  return `${fieldLabel(copy, field)}${line ? ` · ${line}` : ""}`;
}

function EvidenceChip({ copy, evidence, onGo, label }: { copy: AnnotationCopy; evidence: AnnotationEvidence | undefined; onGo: (evidence: AnnotationEvidence) => void; label?: string }) {
  if (!evidence) return <span className="ann-chip muted">{copy.evidenceNone}</span>;
  return (
    <button type="button" className="ann-chip" onClick={() => onGo(evidence)} title={copy.evidenceGo} aria-label={label ? `${copy.evidenceGo}: ${label}, ${copy.evidencePage} ${formatNumber(evidence.page_no)}` : undefined}>
      {copy.evidencePage} {formatNumber(evidence.page_no)}{evidence.bbox ? ` · ${copy.evidenceBbox}` : ""}
    </button>
  );
}

function SystemLines({ copy, system, disabled, onAdopt }: { copy: AnnotationCopy; system: SystemValues; disabled: boolean; onAdopt: (page: number, seed: Partial<Record<string, string>>) => void }) {
  if (!system.boq_lines.length) return <p className="muted">{copy.systemHints}: {copy.noHint}</p>;
  return (
    <details className="ann-system" open>
      <summary><span className="badge badge-warning"><span>{copy.systemHint}</span></span> {copy.systemHints}</summary>
      <div className="table-scroll">
        <table>
          <thead><tr><th scope="col">{copy.lineKey}</th>{BOQ_COLUMNS.map((c) => <th key={c} scope="col">{fieldLabel(copy, c)}</th>)}<th scope="col" /></tr></thead>
          <tbody>
            {system.boq_lines.map((line) => (
              <tr key={`${line.page_no}:${line.row_index}`}>
                <th scope="row"><code>p{line.page_no}:r{line.row_index}</code></th>
                {BOQ_COLUMNS.map((c) => <td key={c}>{line[c] ?? "—"}</td>)}
                <td><Button type="button" size="sm" variant="ghost" disabled={disabled} onClick={() => onAdopt(line.page_no, { row_kind: line.row_kind, item_code: line.item_code ?? "", description: line.description ?? "", unit: line.unit ?? "", quantity: line.quantity ?? "", unit_price: line.unit_price ?? "", line_total: line.line_total ?? "" })}>{copy.useHint}</Button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
