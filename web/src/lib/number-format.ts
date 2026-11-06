/** Both supported UIs require NBSP grouping and a decimal comma.
 * Do not depend on kk-KZ ICU defaults: browsers may use comma grouping.
 * Exact monetary API strings still go through decimal.ts, never Number().
 */
const counts = new Intl.NumberFormat("ru-RU");
export function formatNumber(value: number | undefined, options?: Intl.NumberFormatOptions): string {
  if (value === undefined || !Number.isFinite(value)) return "—";
  const formatter = options ? new Intl.NumberFormat("ru-RU", options) : counts;
  return formatter.formatToParts(value).map((part) =>
    part.type === "group" ? "\u00a0" : part.type === "decimal" ? "," : part.value,
  ).join("");
}
