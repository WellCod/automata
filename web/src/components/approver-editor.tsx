"use client";

import { useCan, useUsers } from "@/lib/api/users";
import type { components } from "@/lib/api/schema.d.ts";

export type ApproverPolicy = components["schemas"]["ApproverPolicy"];

// o owner decide sempre; marcar só ele tira a decisão de quem pediu
const ONLY_OWNER: ApproverPolicy = { roles: ["owner"], user_ids: [], block_requester: false };

/** Pessoas que podem aprovar além do owner: só quem roda agentes. */
function PeoplePicker({
  value,
  onChange,
}: {
  value: string[];
  onChange: (userIds: string[]) => void;
}) {
  const { data: users, isError } = useUsers();
  if (isError)
    return (
      <p className="text-destructive text-[12px]" role="alert">
        Não foi possível carregar os usuários.
      </p>
    );
  if (!users) return null;
  const editors = users.filter((user) => user.role === "editor" && user.is_active);
  // quem saiu ou mudou de papel não aparece na lista, e a API recusa salvar com ele
  const unavailable = value.filter((id) => !editors.some((user) => user.id === id));
  return (
    <div role="group" aria-label="Pessoas que aprovam" className="flex flex-wrap gap-x-4 gap-y-1">
      {editors.length === 0 && (
        <p className="text-muted-foreground text-[12px]">Nenhum editor ativo para designar.</p>
      )}
      {unavailable.length > 0 && (
        <button
          type="button"
          className="text-destructive min-h-6 text-[12px] underline"
          onClick={() => onChange(value.filter((id) => !unavailable.includes(id)))}
        >
          Remover {unavailable.length} que não pode mais aprovar
        </button>
      )}
      {editors.map((user) => (
        <label key={user.id} className="text-foreground flex items-center gap-1.5 text-[13px]">
          <input
            type="checkbox"
            checked={value.includes(user.id)}
            onChange={(e) =>
              onChange(
                e.target.checked ? [...value, user.id] : value.filter((id) => id !== user.id),
              )
            }
          />
          {user.email}
        </label>
      ))}
    </div>
  );
}

/** Quem decide a aprovação das ferramentas (ADR-0050). Só o owner muda; a API confere. */
export function ApproverEditor({
  value,
  onChange,
}: {
  value: ApproverPolicy | null;
  onChange: (policy: ApproverPolicy | null) => void;
}) {
  const canChange = useCan("mcp_servers:write");
  const roles = value?.roles ?? [];
  const userIds = value?.user_ids ?? [];
  const anyEditor = roles.includes("editor");

  return (
    <div className="flex flex-col gap-1.5">
      <label className="text-foreground flex flex-wrap items-center gap-2 text-[13px]">
        Quem aprova as ferramentas com confirmação
        <select
          aria-label="Quem aprova as ferramentas"
          disabled={!canChange}
          value={value ? "designated" : "requester"}
          onChange={(e) => onChange(e.target.value === "designated" ? ONLY_OWNER : null)}
          className="border-border text-foreground focus:border-accent rounded border bg-[var(--input)] px-2 py-1 text-[13px] focus:outline-none"
        >
          <option value="requester">Quem pediu, ou o owner</option>
          <option value="designated">Pessoas designadas</option>
        </select>
      </label>
      {value && canChange && (
        <div className="flex flex-col gap-2 pl-6">
          <label className="text-foreground flex items-center gap-2 text-[13px]">
            <input
              type="checkbox"
              checked={anyEditor}
              onChange={(e) =>
                onChange({ ...value, roles: e.target.checked ? ["owner", "editor"] : ["owner"] })
              }
            />
            Qualquer editor
          </label>
          {!anyEditor && (
            <PeoplePicker
              value={userIds}
              onChange={(user_ids) => onChange({ ...value, user_ids })}
            />
          )}
          <label className="text-foreground flex items-center gap-2 text-[13px]">
            <input
              type="checkbox"
              checked={value.block_requester ?? false}
              onChange={(e) => onChange({ ...value, block_requester: e.target.checked })}
            />
            Quem pediu não pode aprovar
          </label>
        </div>
      )}
      <p className="text-muted-foreground text-[12px]">
        {canChange
          ? "O owner sempre pode decidir, menos o que ele mesmo pediu quando essa opção está marcada. A pessoa designada vê a ferramenta e os argumentos, sem a conversa. Em time, vale a escolha do líder."
          : "Só o owner muda quem aprova."}
      </p>
    </div>
  );
}
