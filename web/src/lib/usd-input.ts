/** Valor em dólar digitado com vírgula ou ponto; vazio é "sem limite", texto é recusado. */
export function parseUsd(typed: string): number | null {
  const text = typed.trim().replace(",", ".");
  if (!text) return null;
  const value = Number(text);
  // sem isto, um texto virava null no JSON e apagava o limite
  if (!Number.isFinite(value) || value <= 0)
    throw new Error("Informe o limite só com números, por exemplo 5 ou 0,50.");
  return value;
}

export function usdText(value: number | null | undefined): string {
  return value == null ? "" : String(value).replace(".", ",");
}
