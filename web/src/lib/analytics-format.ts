import { formatTotalUsd } from "@/lib/format";

type Coverage = { cost_events?: number; unpriced_events?: number };
export const resourceKinds: Record<string, string> = {
  agent: "Agente",
  team: "Time",
  workflow: "Workflow",
};
export const inputClass =
  "border-border bg-background text-foreground focus-visible:ring-ring min-h-9 min-w-0 rounded-md border px-2 text-sm focus-visible:ring-2 focus-visible:outline-none";
const dates = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeZone: "UTC" });
const numbers = new Intl.NumberFormat("pt-BR");
const rates = new Intl.NumberFormat("pt-BR", { style: "percent", maximumFractionDigits: 1 });

export function numberLabel(number: number) {
  return numbers.format(number);
}

export function rateLabel(rate: number) {
  return rates.format(rate);
}

export function dateLabel(date: string) {
  return dates.format(new Date(date + "T00:00:00Z"));
}

export function costLabel(cost: number | null, coverage?: Coverage): string {
  const missing = coverage?.unpriced_events ?? 0;
  if (cost === null) return (coverage?.cost_events ?? 0) > 0 ? "Desconhecido" : "—";
  return formatTotalUsd(cost) + (missing ? " · parcial" : "");
}

export function coverageLabel(coverage: Coverage) {
  const events = coverage.cost_events ?? 0;
  return (
    numberLabel(events - (coverage.unpriced_events ?? 0)) +
    " de " +
    numberLabel(events) +
    " com preço"
  );
}
