"use client";
import { formatNumber } from "@/lib/number-format";
import { useEffect, useRef, useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { api } from "@/lib/api/client";
import type { ExtractedField } from "@/lib/api/types";
import { enumLabel, reviewReasonLabel } from "@/lib/enum-label";
import { displayFieldValue } from "@/lib/field-values";
import { DisplayDate } from "./display-date";
import { useI18n } from "./i18n-provider";
import { ApiProblem } from "./api-problem";
import { Button } from "./ui/button";

export function FieldReviewHistory({ field, documentId }: { field: ExtractedField; documentId: string }) {
  const { t, locale } = useI18n();
  const [open, setOpen] = useState(false);
  const list = useRef<HTMLOListElement>(null);
  const pageTrigger = useRef<{ button: HTMLButtonElement; seq: number } | null>(null);
  const truncated = field.reviews_truncated || field.review_seq > field.reviews.length;
  const history = useInfiniteQuery({
    // A refreshed sequence starts its own snapshot; older pages cannot fill a newer card.
    queryKey: ["field-review-history", documentId, field.id, field.review_seq],
    initialPageParam: null as string | null,
    queryFn: async ({ pageParam, signal }) => {
      const page = await api.fieldReviewsPage(documentId, field.id, pageParam, signal);
      if (page.next_cursor && page.next_cursor === pageParam)
        throw new Error(t.analyzer.historyPaginationError);
      return page;
    },
    getNextPageParam: (last, _pages, _param, params) =>
      last.next_cursor && !params.includes(last.next_cursor) ? last.next_cursor : undefined,
    enabled: open && Boolean(truncated),
    // Decisions are append-only; this key's sequence never needs background refetching.
    staleTime: Infinity,
    retry: false,
  });
  const fetched = history.data?.pages.flatMap((page) => page.items);
  // Inline decisions are already known at this snapshot. Concurrent appends can
  // fill a fetched page entirely with newer decisions; keep the known history
  // until older pages arrive, preferring fetched copies for overlapping IDs.
  const reviews = [...new Map([...field.reviews, ...(fetched ?? [])]
    .filter((review) => review.seq <= field.review_seq)
    .map((review) => [review.id, review])).values()].sort((a, b) => b.seq - a.seq);
  const incomplete = Boolean(truncated) && !history.isFetching && !history.error &&
    Boolean(history.data) && !history.hasNextPage && reviews.length < field.review_seq;
  const count = (n: number) => formatNumber(n);
  const retry = () => history.isFetchNextPageError ? history.fetchNextPage({ cancelRefetch: false }) : history.refetch({ cancelRefetch: false });
  useEffect(() => {
    const trigger = pageTrigger.current;
    if (!trigger || history.isFetching) return;
    pageTrigger.current = null;
    // The final page removes its control. Restore focus only for the keyboard
    // request that owned it, never after navigation, collapse, or a focus move.
    if (open && trigger.seq === field.review_seq && !history.error && !history.hasNextPage &&
        (document.activeElement === trigger.button || document.activeElement === document.body)) {
      list.current?.focus();
    }
  }, [field.review_seq, history.isFetching, history.hasNextPage, history.error, open]);

  return <details className="review-history" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>{t.analyzer.history} ({count(field.review_seq)})</summary>
    {field.review_seq === 0 ? <p>{t.analyzer.noHistory}</p> : <>
      <p className="small muted">{t.analyzer.historyNewestFirst}</p>
      {Boolean(truncated) && <p role="status">
        {t.analyzer.historyLoaded}: {count(reviews.length)} / {count(field.review_seq)}
        {history.isFetching && <> · {t.common.loading}</>}
      </p>}
      <ol ref={list} tabIndex={-1} aria-label={t.analyzer.history} reversed start={reviews[0]?.seq ?? field.review_seq}>
        {reviews.map((review) => {
          const value = displayFieldValue(review.corrected_value, field.value_type, locale);
          return <li key={review.id} value={review.seq}>
            <strong>{enumLabel({ approve: t.analyzer.approved, reject: t.ui.rejected, correct: t.analyzer.corrected }, review.action, t.ui.unknownResult)}</strong>
            {" · "}{review.reviewer}{" · "}
            <DisplayDate value={review.created_at} />
            {review.action === "correct" && <p><span className={value.raw ? "field-raw" : undefined} title={value.title}>{value.text}</span></p>}
            <p>{review.reason_code && reviewReasonLabel(review.reason_code, t)} {review.comment}</p>
          </li>;
        })}
      </ol>
      <ApiProblem error={history.error} />
      {incomplete && <p role="alert">{t.analyzer.historyIncomplete}</p>}
      {history.error || incomplete ? <Button size="sm" variant="outline" disabled={history.isFetching} onClick={(event) => {
        if (document.activeElement === event.currentTarget) pageTrigger.current = { button: event.currentTarget, seq: field.review_seq };
        void retry();
      }}>{t.common.retry}</Button>
        : history.hasNextPage && <Button size="sm" variant="outline" disabled={history.isFetching} onClick={(event) => {
          if (document.activeElement === event.currentTarget) pageTrigger.current = { button: event.currentTarget, seq: field.review_seq };
          void history.fetchNextPage({ cancelRefetch: false });
        }}>{t.analyzer.olderReviews}</Button>}
    </>}
  </details>;
}
