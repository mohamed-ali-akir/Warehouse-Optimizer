const fr = (digits: number) =>
  new Intl.NumberFormat("fr-FR", { minimumFractionDigits: digits, maximumFractionDigits: digits });

export function formatMeters(value: number): string {
  return `${fr(0).format(value)} m`;
}

export function formatPct(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `${fr(digits).format(value)} %`;
}

export function formatMs(value: number): string {
  return value < 1 ? `${fr(2).format(value)} ms` : `${fr(0).format(value)} ms`;
}

export function formatNumber(value: number, digits = 0): string {
  return fr(digits).format(value);
}

/** "2026-01-05" -> "lun. 05/01" */
export function formatDay(iso: string): string {
  const d = new Date(`${iso}T00:00:00`);
  const weekday = d.toLocaleDateString("fr-FR", { weekday: "short" });
  const day = d.toLocaleDateString("fr-FR", { day: "2-digit", month: "2-digit" });
  return `${weekday} ${day}`;
}

/**
 * Distance change for a gain in % (positive gain = shorter route):
 * 59.2 -> "−59,2 %", -8.5 -> "+8,5 %", 0 -> "0,0 %".
 */
export function formatGain(gainPct: number | null | undefined, digits = 1): string {
  if (gainPct === null || gainPct === undefined || Number.isNaN(gainPct)) return "—";
  if (gainPct === 0) return formatPct(0, digits);
  return `${gainPct > 0 ? "−" : "+"}${formatPct(Math.abs(gainPct), digits)}`;
}
