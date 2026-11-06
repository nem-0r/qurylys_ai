"use client";
import { useI18n } from "./i18n-provider";

import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy, RenderTask } from "pdfjs-dist";
import { ChevronLeft, ChevronRight, Minus, Plus, RotateCw } from "lucide-react";
import { scalePdfBbox, type HighlightRect, type PdfEvidence } from "@/lib/bbox";

export interface PdfViewerProps {
  fileUrl: string;
  evidence?: PdfEvidence;
  sourcePage?: number;
  /** Changes only for an intentional source selection, including reselecting it. */
  selectionKey?: number;
  pages?: import("@/lib/api/types").DocumentPage[];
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
  selectionKey,
  pages,
}: PdfViewerProps) {
  const { t, formatLocale } = useI18n();
  const stageRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const highlightRef = useRef<HTMLDivElement>(null);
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
  const [paint, setPaint] = useState<{ key: string; view: typeof view; size: typeof size; width: number; error?: boolean }>();
  const rendered = paint?.key === resourceKey && paint.view === view && paint.size === size ? paint : undefined;
  const renderedWidth = rendered?.width ?? 0;
  const error = loadError === resourceKey || !!rendered?.error;
  const loading = !error && (!document || !rendered);
  const targetPage = evidence?.page ?? sourcePage;
  // Query refreshes and locale changes recreate evidence objects. Compare source
  // values so they neither undo manual navigation nor steal keyboard focus.
  const sourceKey = JSON.stringify([targetPage, evidence?.bbox, evidence?.pageWidth, evidence?.pageHeight, selectionKey]);
  const evidencePage = evidence?.page;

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
        if (!disposed) setPaint({ key: resourceKey, view, size, width: scaled.width });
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
    if (loading || error || evidencePage !== page) return;
    const frame = requestAnimationFrame(() => {
      highlightRef.current?.scrollIntoView({
        block: "center",
        inline: "center",
        behavior: "smooth",
      });
      highlightRef.current?.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(frame);
  }, [sourceKey, evidencePage, page, loading, error]);

  let highlight: HighlightRect | undefined;
  let invalidEvidence = false;
  if (evidence?.page === page && renderedWidth > 0) {
    try {
      highlight = scalePdfBbox(
        evidence.bbox,
        pages?.find((p) => p.page_no === page)?.width ?? evidence.pageWidth,
        pages?.find((p) => p.page_no === page)?.height ?? evidence.pageHeight,
        renderedWidth,
      );
    } catch {
      invalidEvidence = true;
    }
  }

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
          <span className="tabular-nums">
            {t.pdf.page} {page.toLocaleString(formatLocale)} {t.pdf.of}{" "}
            {document?.numPages.toLocaleString(formatLocale) ?? "—"}
          </span>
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
            {Math.round(zoom * 100).toLocaleString(formatLocale)}%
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
            style={{ display: "block" }}
            aria-label={`${t.pdf.page} ${page}`}
          />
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
