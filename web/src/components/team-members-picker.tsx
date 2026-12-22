"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import client from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type TeamMemberValue = { agent_id: string; version_id: string | null };

interface Props {
  value: TeamMemberValue[];
  onChange: (value: TeamMemberValue[]) => void;
  error?: string;
}

const hintCls = "text-muted-foreground text-[11px]";
// a partir daqui a lista não cabe na tela e a busca ajuda
const SEARCH_FROM = 8;

/** Texto sem acento e em minúscula, para buscar "cobranca" e achar "Cobrança". */
function searchable(text: string): string {
  return text
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase();
}

const selectCls =
  "rounded border border-border bg-[var(--input)] px-2 py-1 text-[12px] text-foreground focus:border-accent focus:outline-none";

// teto da API por página
const PAGE_SIZE = 100;

/** Todos os agentes publicados: numa instância grande, a primeira página esconderia membros. */
export function usePublishedAgents() {
  return useQuery({
    queryKey: ["configs", "published-agents"],
    queryFn: async () => {
      const agents: components["schemas"]["AgentConfigResponse"][] = [];
      for (let page = 1; ; page++) {
        const result = await client.GET("/api/v1/configs", {
          params: { query: { kind: "agent", status: "published", page, page_size: PAGE_SIZE } },
        });
        if (result.error) throw new Error("Falha ao carregar agentes");
        agents.push(...result.data!.items);
        if (result.data!.items.length < PAGE_SIZE) return agents;
      }
    },
  });
}

function PinnedVersion({
  agentId,
  value,
  onChange,
  label,
}: {
  agentId: string;
  value: string | null;
  onChange: (versionId: string | null) => void;
  label: string;
}) {
  const { data: versions } = useQuery({
    queryKey: ["versions", agentId],
    queryFn: async () => {
      const result = await client.GET("/api/v1/configs/{config_id}/versions", {
        params: { path: { config_id: agentId } },
      });
      if (result.error) throw new Error("Falha ao carregar versões");
      return result.data!;
    },
  });
  const published = (versions ?? []).filter((version) => version.status === "published");
  return (
    <select
      value={value ?? ""}
      onChange={(e) => onChange(e.target.value || null)}
      className={selectCls}
      aria-label={`Versão de ${label}`}
    >
      <option value="">Versão vigente</option>
      {published.map((version) => (
        <option key={version.id} value={version.id}>
          Fixar v{version.version_number}
        </option>
      ))}
    </select>
  );
}

export function TeamMembersPicker({ value, onChange, error }: Props) {
  const { data: agents, isPending, isError } = usePublishedAgents();
  const [search, setSearch] = useState("");
  const selected = new Map(value.map((member) => [member.agent_id, member]));
  const term = searchable(search.trim());
  // quem já é membro continua visível: a busca não pode esconder o que será salvo
  const visible = (agents ?? []).filter(
    (agent) =>
      selected.has(agent.id) || searchable(`${agent.name} ${agent.description}`).includes(term),
  );

  function toggle(agentId: string, checked: boolean) {
    onChange(
      checked
        ? [...value, { agent_id: agentId, version_id: null }]
        : value.filter((member) => member.agent_id !== agentId),
    );
  }

  function pin(agentId: string, versionId: string | null) {
    onChange(
      value.map((member) =>
        member.agent_id === agentId ? { ...member, version_id: versionId } : member,
      ),
    );
  }

  return (
    <fieldset className="border-border flex flex-col gap-3 rounded border px-4 pt-3 pb-4">
      <legend className="text-foreground px-1 text-[13px] font-medium">
        Membros<span className="text-destructive ml-0.5">*</span>
      </legend>
      <p className={hintCls}>
        A descrição de cada agente é o que o líder lê para decidir a quem delegar. Só agentes
        publicados entram no time.
      </p>
      {isPending && <p className={hintCls}>Carregando agentes…</p>}
      {isError && (
        <p className="text-destructive text-[13px]" role="alert">
          Não foi possível carregar os agentes.
        </p>
      )}
      {agents && agents.length === 0 && (
        <p className={hintCls}>
          Nenhum agente publicado.{" "}
          <Link href="/" className="text-accent underline-offset-2 hover:underline">
            Publique um agente
          </Link>{" "}
          antes de montar o time.
        </p>
      )}
      {agents && agents.length >= SEARCH_FROM && (
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Buscar por nome ou descrição"
          aria-label="Buscar agente"
          className={selectCls}
        />
      )}
      {agents && agents.length > 0 && visible.length === 0 && (
        <p className={hintCls}>Nenhum agente com esse texto.</p>
      )}
      <ul className="flex flex-col gap-2">
        {visible.map((agent) => {
          const member = selected.get(agent.id);
          return (
            <li
              key={agent.id}
              className="border-border flex items-start justify-between gap-3 rounded border px-3 py-2"
            >
              <label className="flex min-w-0 items-start gap-2">
                <input
                  type="checkbox"
                  className="mt-0.5"
                  checked={member !== undefined}
                  onChange={(e) => toggle(agent.id, e.target.checked)}
                />
                <span className="min-w-0">
                  <span className="text-foreground block text-[13px]">{agent.name}</span>
                  <span className={`${hintCls} block`}>{agent.description}</span>
                </span>
              </label>
              {member && (
                <PinnedVersion
                  agentId={agent.id}
                  value={member.version_id}
                  onChange={(versionId) => pin(agent.id, versionId)}
                  label={agent.name}
                />
              )}
            </li>
          );
        })}
      </ul>
      {error && (
        <p className="text-destructive text-[11px]" role="alert">
          {error}
        </p>
      )}
    </fieldset>
  );
}
