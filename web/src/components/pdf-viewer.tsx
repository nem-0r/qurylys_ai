"use client";
import { formatNumber } from "@/lib/number-format";
import { useI18n } from "./i18n-provider";

import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy, RenderTask } from "pdfjs-dist";
import { ChevronLeft, ChevronRight, Minus, Plus, RotateCw } from "lucide-react";
import { scalePdfBbox, type HighlightRect, type PdfBbox, type PdfEvidence } from "@/lib/bbox";

export interface PdfViewerProps {
  fileUrl: string;
  evidence?: PdfEvidence;
  sourcePage?: number;
  /** Annotation bounds in PDF points; dimensions come from the loaded original. */
  sourceBbox?: PdfBbox;
  /** Changes only for an intentional source selection, including reselecting it. */
  selectionKey?: number;
  pages?: import("@/lib/api/types").DocumentPage[];
  /** Annotation: click = page only, drag = rectangle. Coordinates are PDF points, top-left origin. */
  onPick?: (pick: PdfPick) => void;
  /** Annotation unit that owns a gesture and its preview. */
  pickKey?: string | null;
  /** Annotation: successfully painted current page, or null while unavailable. */
  onPageChange?: (page: number | null) => void;
}
export interface PdfPick {
  page: number;
  bbox?: [number, number, number, number];
  pageWidth: number;
  pageHeight: number;
}

export function PdfViewer(props: PdfViewerProps) {
  // Each original owns its load/render state and ResizeObserver. Reopening a
  // previous URL must never reuse an already destroyed PDF.js document.
  return <PdfDocumentViewer key={props.fileUrl} {...props} />;
}

function PdfDocumentViewer({
  fileUrl,
  evidence,
  sourcePage,
  sourceBbox,
  selectionKey,
  pages,
  onPick,
  pickKey,
  onPageChange,
}: PdfViewerProps) {
  const { t } = useI18n();
  const stageRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const highlightRef = useRef<HTMLDivElement>(null);
  const focusedSource = useRef({ key: "", handled: false });
  const [loaded, setLoaded] = useState<{ key: string; document: PDFDocumentProxy }>();
  const [view, setView] = useState({ page: 1, zoom: 1 });
  const { page, zoom } = view;
  const [size, setSize] = useState({ width: 600 });
  const [attempt, setAttempt] = useState(0);
  const resourceKey = JSON.stringify([fileUrl, attempt]);
  const document = loaded?.key === resourceKey ? loaded.document : undefined;
  const [loadError, setLoadError] = useState<string>();
  // Match the actual render request, even when navigating 1 -> 2 -> 1 while a
  // cancelled task has already touched the shared canvas's backing store.
  const [paint, setPaint] = useState<{ key: string; view: typeof view; size: typeof size; width: number; points?: { width: number; height: number }; error?: boolean }>();
  const [drag, setDrag] = useState<{ x0: number; y0: number; x1: number; y1: number; pointerId: number; paint: NonNullable<typeof paint> }>();
  const [picked, setPicked] = useState<{ page: number; bbox?: [number, number, number, number]; pageWidth: number; pageHeight: number }>();
  const pickEnabled = !!onPick;
  const [pickOwner, setPickOwner] = useState({ key: pickKey, enabled: pickEnabled });
  // Focus or edit availability can change while a pointer is held down. Reset
  // the gesture and preview before a new unit or save/retry can reuse them.
  if (pickOwner.key !== pickKey || pickOwner.enabled !== pickEnabled) {
    setPickOwner({ key: pickKey, enabled: pickEnabled });
    setDrag(undefined);
    setPicked(undefined);
  }
  const rendered = paint?.key === resourceKey && paint.view === view && paint.size === size ? paint : undefined;
  // A gesture belongs to one painted canvas and one pointer. Navigation, zoom
  // and resize must never reinterpret old screen coordinates as new evidence.
  const currentDrag = drag?.paint === rendered ? drag : undefined;
  const renderedWidth = rendered?.width ?? 0;
  const error = loadError === resourceKey || !!rendered?.error;
  const loading = !error && (!document || !rendered);
  const targetPage = evidence?.page ?? sourcePage;
  // A source link can outlive its extraction/PDF version. Only the loaded
  // original establishes bounds; keeping page 1 visible must not imply that it
  // is the requested source.
  const unavailableSourcePage = !!document && targetPage !== undefined &&
    (!Number.isInteger(targetPage) || targetPage < 1 || targetPage > document.numPages);
  // Query refreshes and locale changes recreate evidence objects. Compare source
  // values so they neither undo manual navigation nor steal keyboard focus.
  const sourceKey = JSON.stringify([targetPage, evidence?.bbox, evidence?.pageWidth, evidence?.pageHeight, sourceBbox, selectionKey]);
  const pageOnlySource = evidence === undefined && sourceBbox === undefined;

  useEffect(() => {
    let disposed = false;
    let task: ReturnType<typeof import("pdfjs-dist").getDocument> | undefined;
    void import("pdfjs-dist")
      .then((pdfjs) => {
        if (disposed) return;
        pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
        setView((current) => current.page === 1 ? current : { ...current, page: 1 });
        task = pdfjs.getDocument({ url: fileUrl });
        return task.promise.then((loaded) => {
          if (!disposed) setLoaded({ key: resourceKey, document: loaded });
        });
      })
      .catch(() => {
        if (!disposed) {
          setLoadError(resourceKey);
        }
      });
    return () => {
      disposed = true;
      void task?.destroy();
    };
  }, [fileUrl, resourceKey]);

  useEffect(() => {
    // Navigation state alone is not evidence: the new canvas may still be
    // loading or may have failed. Revoke the old page until paint succeeds.
    onPageChange?.(loading || error ? null : page);
    return () => onPageChange?.(null);
  }, [page, loading, error, onPageChange]);

  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    let frame = 0;
    const observer = new ResizeObserver(([entry]) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const width = Math.max(120, entry.contentRect.width - 48);
        setSize((current) => current.width === width ? current : { width });
      });
    });
    observer.observe(stage);
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
    };
  }, []);

  useEffect(() => {
    if (
      !document ||
      !targetPage ||
      !Number.isInteger(targetPage) ||
      targetPage < 1 ||
      targetPage > document.numPages
    )
      return;
    let disposed = false;
    queueMicrotask(() => {
      if (!disposed) setView((current) => current.page === targetPage ? current : { ...current, page: targetPage });
    });
    return () => { disposed = true; };
  }, [document, targetPage, sourceKey]);

  useEffect(() => {
    if (!document) return;
    let disposed = false;
    let render: RenderTask | undefined;
    void document
      .getPage(page)
      .then(async (pdfPage) => {
        if (disposed || !canvasRef.current) return;
        const viewport = pdfPage.getViewport({ scale: 1 });
        const width = Math.min(size.width, 900) * zoom;
        const scaled = pdfPage.getViewport({ scale: width / viewport.width });
        const canvas = canvasRef.current;
        const pixelRatio = window.devicePixelRatio || 1;
        canvas.width = Math.ceil(scaled.width * pixelRatio);
        canvas.height = Math.ceil(scaled.height * pixelRatio);
        canvas.style.width = `${scaled.width}px`;
        canvas.style.height = `${scaled.height}px`;
        const context = canvas.getContext("2d");
        if (!context) throw new Error("Canvas unavailable");
        render = pdfPage.render({
          canvas,
          canvasContext: context,
          viewport: scaled,
          transform:
            pixelRatio === 1 ? undefined : [pixelRatio, 0, 0, pixelRatio, 0, 0],
        });
        await render.promise;
        if (!disposed) setPaint({ key: resourceKey, view, size, width: scaled.width, points: { width: viewport.width, height: viewport.height } });
      })
      .catch(() => {
        if (!disposed) {
          setPaint({ key: resourceKey, view, size, width: 0, error: true });
        }
      });
    return () => {
      disposed = true;
      render?.cancel();
    };
  }, [document, page, zoom, view, size, resourceKey]);

  useEffect(() => {
    // A source selection owns one focus transfer after its first successful paint.
    // Repainting for zoom/resize or manually revisiting its page is navigation,
    // so it must leave focus on the control the reader is using.
    const key = JSON.stringify([resourceKey, sourceKey]);
    if (focusedSource.current.key !== key) focusedSource.current = { key, handled: false };
    if (loading || error || targetPage !== page || focusedSource.current.handled) return;
    const frame = requestAnimationFrame(() => {
      // Page-only citations have no defensible highlight. Focus the labelled
      // rendered page instead, with the same one-time navigation ownership.
      const source = pageOnlySource ? canvasRef.current : highlightRef.current;
      if (!source) return;
      focusedSource.current.handled = true;
      source.scrollIntoView({
        block: "center",
        inline: "center",
        behavior: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
      });
      source.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(frame);
  }, [resourceKey, sourceKey, targetPage, pageOnlySource, page, loading, error]);

  let highlight: HighlightRect | undefined;
  let invalidEvidence = false;
  const sourceBounds = evidence?.bbox ?? sourceBbox;
  if (targetPage === page && sourceBounds && renderedWidth > 0) {
    try {
      highlight = scalePdfBbox(
        sourceBounds,
        pages?.find((p) => p.page_no === page)?.width ?? evidence?.pageWidth ?? rendered!.points!.width,
        pages?.find((p) => p.page_no === page)?.height ?? evidence?.pageHeight ?? rendered!.points!.height,
        renderedWidth,
      );
    } catch {
      invalidEvidence = true;
    }
  }

  function pointer(event: React.PointerEvent<HTMLDivElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    return { x: Math.min(Math.max(event.clientX - box.left, 0), box.width), y: Math.min(Math.max(event.clientY - box.top, 0), box.height) };
  }
  function finishPick(event: React.PointerEvent<HTMLDivElement>) {
    if (!currentDrag || !rendered?.points || renderedWidth <= 0) { setDrag(undefined); return; }
    if (event.pointerId !== currentDrag.pointerId) return;
    const end = pointer(event);
    const scale = rendered.points.width / renderedWidth;
    const moved = Math.hypot(end.x - currentDrag.x0, end.y - currentDrag.y0) >= 6;
    const pick: PdfPick = { page, pageWidth: rendered.points.width, pageHeight: rendered.points.height };
    if (moved) {
      const bounds = [Math.min(currentDrag.x0, end.x) * scale, Math.min(currentDrag.y0, end.y) * scale, Math.max(currentDrag.x0, end.x) * scale, Math.max(currentDrag.y0, end.y) * scale]
        .map((v) => Math.round(v * 10) / 10) as [number, number, number, number];
      // Straight gestures, edge clamping and rounding can collapse an axis.
      // Retain the known page without claiming an unusable source rectangle.
      if (bounds[2] > bounds[0] && bounds[3] > bounds[1]) pick.bbox = bounds;
    }
    setDrag(undefined);
    setPicked(pick);
    onPick?.(pick);
  }
  let pickedRect: HighlightRect | undefined;
  if (picked?.bbox && picked.page === page && renderedWidth > 0) {
    try { pickedRect = scalePdfBbox(picked.bbox, picked.pageWidth, picked.pageHeight, renderedWidth); } catch { /* Page geometry changed. */ }
  }
  const dragRect = currentDrag && { left: Math.min(currentDrag.x0, currentDrag.x1), top: Math.min(currentDrag.y0, currentDrag.y1), width: Math.abs(currentDrag.x1 - currentDrag.x0), height: Math.abs(currentDrag.y1 - currentDrag.y0) };

  return (
    <section className="pdf-viewer" aria-label={t.pdf.source}>
      <div className="pdf-toolbar">
        <div className="pdf-controls">
          <button
            className="button"
            aria-label={t.pdf.previous}
            disabled={!document || page <= 1}
            onClick={() => setView((current) => ({ ...current, page: Math.max(1, current.page - 1) }))}
          >
            <ChevronLeft size={16} />
          </button>
          <PdfPageNavigation page={page} total={document?.numPages} onPage={(next) => setView((current) => ({ ...current, page: next }))} />
          <button
            className="button"
            aria-label={t.pdf.next}
            disabled={!document || page >= document.numPages}
            onClick={() => setView((current) => ({ ...current, page: Math.min(document!.numPages, current.page + 1) }))}
          >
            <ChevronRight size={16} />
          </button>
        </div>
        <div className="pdf-controls">
          <button
            className="button"
            aria-label={t.pdf.zoomOut}
            disabled={zoom <= 0.5}
            onClick={() => setView((current) => ({ ...current, zoom: Math.max(0.5, current.zoom - 0.25) }))}
          >
            <Minus size={16} />
          </button>
          <span className="tabular-nums">
            {formatNumber(Math.round(zoom * 100))}%
          </span>
          <button
            className="button"
            aria-label={t.pdf.zoomIn}
            disabled={zoom >= 2}
            onClick={() => setView((current) => ({ ...current, zoom: Math.min(2, current.zoom + 0.25) }))}
          >
            <Plus size={16} />
          </button>
        </div>
      </div>
      {unavailableSourcePage && <p className="notice" role="alert">{t.pdf.sourcePageUnavailable}</p>}
      <div ref={stageRef} className="pdf-stage" aria-busy={loading} tabIndex={0} role="region" aria-label={t.analyzer.title}>
        {loading && !error && (
          <p className="pdf-message" role="status">
            {t.pdf.loading}
          </p>
        )}
        {error && (
          <div className="pdf-error" role="alert">
            <p>{t.pdf.error}</p>
            <button
              className="button"
              onClick={() => setAttempt((value) => value + 1)}
            >
              <RotateCw size={16} />
              {t.pdf.retry}
            </button>
          </div>
        )}
        {invalidEvidence && (
          <p className="pdf-error" role="alert">
            {t.pdf.invalidEvidence}
          </p>
        )}
        <div
          className="pdf-page"
          style={{
            position: "relative",
            width: renderedWidth || undefined,
            display: error ? "none" : "inline-block",
            visibility: loading ? "hidden" : "visible",
          }}
        >
          <canvas
            ref={canvasRef}
            tabIndex={-1}
            style={{ display: "block" }}
            aria-label={`${t.pdf.page} ${page}`}
          />
          {onPick && !loading && !error && renderedWidth > 0 && (
            <div
              className="pdf-pick-layer"
              data-testid="pdf-pick-layer"
              style={{ position: "absolute", inset: 0, cursor: "crosshair", touchAction: "none" }}
              onPointerDown={(event) => {
                if (event.button !== 0 || !rendered || currentDrag) return;
                const start = pointer(event);
                try { event.currentTarget.setPointerCapture?.(event.pointerId); } catch { /* Capture is an enhancement. */ }
                setDrag({ x0: start.x, y0: start.y, x1: start.x, y1: start.y, pointerId: event.pointerId, paint: rendered });
              }}
              onPointerMove={(event) => {
                if (!currentDrag || event.pointerId !== currentDrag.pointerId) return;
                const now = pointer(event);
                setDrag({ ...currentDrag, x1: now.x, y1: now.y });
              }}
              onPointerUp={finishPick}
              onPointerCancel={(event) => { if (event.pointerId === currentDrag?.pointerId) setDrag(undefined); }}
              onLostPointerCapture={(event) => { if (event.pointerId === currentDrag?.pointerId) setDrag(undefined); }}
            >
              {pickedRect && !dragRect && <div className="pdf-highlight" style={{ position: "absolute", pointerEvents: "none", ...pickedRect }} />}
              {dragRect && <div className="pdf-highlight" style={{ position: "absolute", pointerEvents: "none", ...dragRect }} />}
            </div>
          )}
          {!loading && highlight && (
            <div
              ref={highlightRef}
              className="pdf-highlight"
              role="img"
              tabIndex={-1}
              aria-label={t.pdf.source}
              style={{
                position: "absolute",
                pointerEvents: "none",
                ...highlight,
              }}
            />
          )}
        </div>
      </div>
    </section>
  );
}

function PdfPageNavigation({ page, total, onPage }: { page: number; total?: number; onPage: (page: number) => void }) {
  const { t } = useI18n();
  const [input, setInput] = useState({ page, value: String(page) });
  // Synchronize source selection and arrow navigation without remounting the
  // input: a keyboard submission must retain focus on the same control.
  if (input.page !== page) setInput({ page, value: String(page) });
  return <form className="pdf-page-form" onSubmit={(event) => {
    event.preventDefault();
    const field = event.currentTarget.elements.namedItem("pdf-page") as HTMLInputElement;
    const next = field.valueAsNumber;
    if (total && field.checkValidity() && Number.isInteger(next) && next >= 1 && next <= total) onPage(next);
  }}>
    <label className="inline-label">{t.pdf.page}
      <input name="pdf-page" type="number" min={1} max={total} step={1} required disabled={!total}
        value={input.value} onChange={(event) => setInput({ page, value: event.target.value })} />
    </label>
    <span className="tabular-nums">{t.pdf.of} {formatNumber(total)}</span>
    <button className="button" type="submit" disabled={!total}>{t.pdf.goToPage}</button>
  </form>;
}
