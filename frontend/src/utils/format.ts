// frontend/src/utils/format.ts

export function formatNumber(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";

  return new Intl.NumberFormat("pt-BR", {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits
  }).format(value);
}

export function formatCompact(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";

  return new Intl.NumberFormat("pt-BR", {
    notation: "compact",
    maximumFractionDigits: 1
  }).format(value);
}

export function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";

  const sign = value > 0 ? "+" : "";
  return `${sign}${new Intl.NumberFormat("pt-BR", {
    maximumFractionDigits: 2,
    minimumFractionDigits: 2
  }).format(value)}%`;
}

export function formatSignedNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";

  const sign = value > 0 ? "+" : value < 0 ? "-" : "";
  return `${sign}${formatNumber(Math.abs(value), 0)}`;
}

export function deltaClass(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "text-globospot-muted";
  if (value > 0) return "text-globospot-green";
  if (value < 0) return "text-globospot-red";
  return "text-globospot-muted";
}

export function bytesToHuman(value: number | null | undefined): string {
  if (!value) return "—";

  const units = ["B", "KB", "MB", "GB"];
  let n = value;
  let i = 0;

  while (n >= 1024 && i < units.length - 1) {
    n /= 1024;
    i += 1;
  }

  return `${n.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

export function minuteToHHMM(minute: number): string {
  const m = ((minute % 1440) + 1440) % 1440;
  const hh = Math.floor(m / 60);
  const mm = m % 60;

  return `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
}