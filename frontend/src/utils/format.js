// The API sends naive UTC timestamps ("2026-12-16T08:56:32.954000"); treat them as UTC.
export function parseApiDate(value) {
  if (!value) return null;
  const text = String(value);
  const hasZone = /[zZ]|[+-]\d\d:?\d\d$/.test(text);
  const date = new Date(hasZone ? text : `${text}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDateTime(value) {
  const date = parseApiDate(value);
  if (!date) return "-";
  return date.toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function formatStatus(value) {
  return String(value || "").replace(/_/g, " ");
}
