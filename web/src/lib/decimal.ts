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

/** Display amounts with at least two decimals, dropping only redundant zeros. */
export function formatAmount(value: string): string {
  const match = /^([+-]?\d+)(?:\.(\d+))?$/.exec(value);
  if (!match) return value;
  const fraction = (match[2] ?? "").replace(/0+$/, "").padEnd(2, "0");
  return formatDecimal(`${match[1]}.${fraction}`);
}
