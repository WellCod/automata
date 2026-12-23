// Números do painel em pt-BR, iguais em toda tela: vírgula decimal e unidade separada
const durationFormat = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });

export function formatDuration(ms: number | null): string {
  if (ms === null) return "—";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${durationFormat.format(ms / 1000)} s`;
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

// Duas casas a partir de 1 dólar e até oito para valores menores que US$ 0,0001.
// A precisão extra distingue microcustos de um custo realmente igual a zero.
export function formatTotalUsd(value: number | null): string {
  if (value === null) return "—";
  const magnitude = Math.abs(value);
  return value.toLocaleString("pt-BR", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: magnitude >= 1 ? 2 : magnitude >= 0.0001 ? 4 : 8,
  });
}
