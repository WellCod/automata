"use client";

import { shutdownDate, useModelShutdowns } from "@/lib/api/models";

/**
 * Opção de modelo com o que impede ou desaconselha a escolha. A que já está salva nunca é
 * desabilitada: o seletor precisa mostrar o que a versão usa.
 */
export function ModelOption({
  id,
  current,
  blockedBy,
  disabled = false,
}: {
  id: string;
  current: string | null | undefined;
  // motivo de quem chama, como "sem visão"
  blockedBy?: string;
  disabled?: boolean;
}) {
  const shutdown = useModelShutdowns().data?.[id];
  const retired = shutdown?.retired === true;
  const notes = [
    blockedBy,
    retired ? "desligado" : shutdown?.shutdown_on && `sai em ${shutdownDate(shutdown)}`,
  ].filter(Boolean);
  return (
    <option value={id} disabled={disabled || ((retired || !!blockedBy) && id !== current)}>
      {notes.length > 0 ? `${id} (${notes.join(", ")})` : id}
    </option>
  );
}
