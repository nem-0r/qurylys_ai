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
  pages?: import("@/lib/api/types").DocumentPage[];
}

export function PdfViewer({
  fileUrl,
  evidence,
  sourcePage,
  pages,
}: PdfViewerProps) {
  const { t, formatLocale } = useI18n();
  const stageRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const highlightRef = useRef<HTMLDivElement>(null);
  const [document, setDocument] = useState<PDFDocumentProxy>();
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(1);
  const [containerWidth, setContainerWidth] = useState(600);
  const [renderedWidth, setRenderedWidth] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let disposed = false;
    let task: ReturnType<typeof import("pdfjs-dist").getDocument> | undefined;
    void import("pdfjs-dist")
      .then((pdfjs) => {
        if (disposed) return;
        pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
        setLoading(true);
        setError(false);
        setDocument(undefined);
        setPage(1);
        task = pdfjs.getDocument({ url: fileUrl });
        return task.promise.then((loaded) => {
          if (!disposed) setDocument(loaded);
        });
      })
      .catch(() => {
        if (!disposed) {
          setError(true);
          setLoading(false);
        }
      });
    return () => {
      disposed = true;
      void task?.destroy();
    };
  }, [fileUrl, attempt]);

  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    let frame = 0;
    const observer = new ResizeObserver(([entry]) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() =>
        setContainerWidth(Math.max(120, entry.contentRect.width - 48)),
      );
    });
    observer.observe(stage);
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
    };
  }, []);

  useEffect(() => {
    const targetPage = evidence?.page ?? sourcePage;
    if (
      !document ||
      !targetPage ||
      targetPage < 1 ||
      targetPage > document.numPages
    )
      return;
    queueMicrotask(() => setPage(targetPage));
  }, [document, evidence, sourcePage]);

  useEffect(() => {
    if (!document) return;
    let disposed = false;
    let render: RenderTask | undefined;
    void document
      .getPage(page)
      .then(async (pdfPage) => {
        if (disposed || !canvasRef.current) return;
        setLoading(true);
        setError(false);
        const viewport = pdfPage.getViewport({ scale: 1 });
        const width = Math.min(containerWidth, 900) * zoom;
        const scaled = pdfPage.getViewport({ scale: width / viewport.width });
        const canvas = canvasRef.current;
        const pixelRatio = window.devicePixelRatio || 1;
        canvas.width = Math.ceil(scaled.width * pixelRatio);
        canvas.height = Math.ceil(scaled.height * pixelRatio);
        canvas.style.width = `${scaled.width}px`;
        canvas.style.height = `${scaled.height}px`;
        const context = canvas.getContext("2d");
        if (!context) throw new Error("Canvas unavailable");
        setRenderedWidth(scaled.width);
        render = pdfPage.render({
          canvas,
          canvasContext: context,
          viewport: scaled,
          transform:
            pixelRatio === 1 ? undefined : [pixelRatio, 0, 0, pixelRatio, 0, 0],
        });
        await render.promise;
        if (!disposed) setLoading(false);
      })
      .catch(() => {
        if (!disposed) {
          setError(true);
          setLoading(false);
        }
      });
    return () => {
      disposed = true;
      render?.cancel();
    };
  }, [document, page, zoom, containerWidth]);

  useEffect(() => {
    if (loading || evidence?.page !== page) return;
    const frame = requestAnimationFrame(() => {
      highlightRef.current?.scrollIntoView({
        block: "center",
        inline: "center",
        behavior: "smooth",
      });
      highlightRef.current?.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(frame);
  }, [evidence, page, loading]);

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
            onClick={() => setPage(page - 1)}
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
            onClick={() => setPage(page + 1)}
          >
            <ChevronRight size={16} />
          </button>
        </div>
        <div className="pdf-controls">
          <button
            className="button"
            aria-label={t.pdf.zoomOut}
            disabled={zoom <= 0.5}
            onClick={() => setZoom((value) => Math.max(0.5, value - 0.25))}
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
            onClick={() => setZoom((value) => Math.min(2, value + 0.25))}
          >
            <Plus size={16} />
          </button>
        </div>
      </div>
      <div ref={stageRef} className="pdf-stage" aria-busy={loading}>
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
