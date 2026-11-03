/** Format exact API decimals without converting through a binary float. */
export function formatDecimal(value: string): string {
  const match = /^([+-]?)(\d+)(?:\.(\d+))?$/.exec(value);
  if (!match) return value;
  const [, sign, integer, fraction] = match;
  return (
    sign +
    integer.replace(/\B(?=(\d{3})+(?!\d))/g, "\u00a0") +
    (fraction === undefined ? "" : `,${fraction}`)
  );
}
export function formatFieldValue(value: string | null, type: string): string {
  return value === null
    ? "Не найдено"
    : type === "decimal"
      ? formatDecimal(value)
      : value;
}
