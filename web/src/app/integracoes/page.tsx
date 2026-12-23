"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound } from "lucide-react";
import { useId, useState } from "react";
import client from "@/lib/api/client";
import { fetchAllConfigs } from "@/lib/api/configs";
import { apiErrorMessage } from "@/lib/api/errors";
import { mcpSnippet } from "@/lib/mcp-snippet";
import type { components } from "@/lib/api/schema.d.ts";
import { CallerBudgetEditor } from "@/components/caller-budget";
import { PersonLimitField, PersonLimitText } from "@/components/person-limit";
import { parseUsd } from "@/lib/usd-input";
import {
  AccessForm,
  CredentialList,
  isUsable,
  RenewForm,
} from "@/components/integration-credentials";
import { IntegrationKit } from "@/components/integration-kit";
import { IntegrationWebhook } from "@/components/integration-webhook";
import { Button } from "@/components/ui/button";
import { useCan } from "@/lib/api/users";

type Integration = components["schemas"]["IntegrationResponse"];
type Issued = components["schemas"]["IssuedIntegration"];

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground focus:border-accent focus:outline-none";

type ConfigKind = "agent" | "team" | "workflow";

// o token só chama o que está publicado
function usePublished(kind: ConfigKind) {
  return useQuery({
    queryKey: ["configs", "published", kind],
    queryFn: () => fetchAllConfigs({ kind, status: "published" }, "Falha ao carregar"),
  });
}

// a suíte pode rodar no rascunho: entram configs com qualquer status
function useTestable(kind: ConfigKind) {
  return useQuery({
    queryKey: ["configs", "testable", kind],
    queryFn: () => fetchAllConfigs({ kind }, "Falha ao carregar"),
  });
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("pt-BR");
}

function IssuedToken({ issued, onClose }: { issued: Issued; onClose: () => void }) {
  const [copied, setCopied] = useState<string | null>(null);
  const snippet = issued.mcp_url ? mcpSnippet(issued.mcp_url, issued.token) : null;

  async function copy(label: string, text: string) {
    await navigator.clipboard.writeText(text);
    setCopied(label);
  }

  return (
    <div
      role="alertdialog"
      aria-label="Token emitido"
      className="flex flex-col gap-3 rounded border border-amber-500/50 p-4"
    >
      <p className="text-foreground text-sm font-medium">
        Copie o token agora: ele não será mostrado de novo
      </p>
      <code className="border-border bg-muted text-foreground block overflow-x-auto rounded border p-2 text-[12px] break-all">
        {issued.token}
      </code>
      {snippet && (
        <>
          <p className="text-muted-foreground text-[13px]">Configuração para clientes MCP</p>
          <pre className="border-border bg-muted text-foreground overflow-x-auto rounded border p-2 text-[12px]">
            {snippet}
          </pre>
          {!!issued.resources?.length && (
            <ul
              className="text-muted-foreground space-y-1 text-xs"
              aria-label="Recursos liberados no token"
            >
              {issued.resources.map((resource) => (
                <li key={resource.id}>
                  <span className="text-foreground font-medium">{resource.name}</span>
                  {" · "}
                  <code>{resource.id}</code>
                  <p>{resource.description}</p>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => void copy("token", issued.token)} variant="strong">
          Copiar token
        </Button>
        {snippet && (
          <Button onClick={() => void copy("config", snippet)}>Copiar configuração</Button>
        )}
        <Button onClick={onClose} variant="muted">
          Já copiei
        </Button>
        <span aria-live="polite" className="text-accent text-[11px]">
          {copied === "token" && "Token copiado"}
          {copied === "config" && "Configuração copiada"}
        </span>
      </div>
    </div>
  );
}

function NewIntegration({ onIssued }: { onIssued: (issued: Issued) => void }) {
  const id = useId();
  const queryClient = useQueryClient();
  const { data: agents } = usePublished("agent");
  const { data: teams } = usePublished("team");
  const { data: workflows } = usePublished("workflow");
  const [name, setName] = useState("");
  const [days, setDays] = useState(30);
  const [agentIds, setAgentIds] = useState<string[]>([]);
  const [teamIds, setTeamIds] = useState<string[]>([]);
  const [workflowIds, setWorkflowIds] = useState<string[]>([]);
  const [evalIds, setEvalIds] = useState<string[]>([]);
  const [dataSubjects, setDataSubjects] = useState(false);
  const [personLimit, setPersonLimit] = useState("");
  const { data: testableAgents } = useTestable("agent");
  const { data: testableTeams } = useTestable("team");
  const { data: testableWorkflows } = useTestable("workflow");
  const testable = [
    ...(testableAgents ?? []),
    ...(testableTeams ?? []),
    ...(testableWorkflows ?? []),
  ];

  const issue = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/integrations", {
        body: {
          name: name.trim(),
          agent_ids: agentIds,
          team_ids: teamIds,
          workflow_ids: workflowIds,
          eval_ids: evalIds,
          data_subjects: dataSubjects,
          person_monthly_usd: parseUsd(personLimit),
          expires_in_days: days,
        },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao emitir token"));
      return result.data!;
    },
    onSuccess: (issued) => {
      setName("");
      setAgentIds([]);
      setTeamIds([]);
      setWorkflowIds([]);
      setEvalIds([]);
      setDataSubjects(false);
      setPersonLimit("");
      void queryClient.invalidateQueries({ queryKey: ["integrations"] });
      onIssued(issued);
    },
  });

  function toggle(list: string[], set: (next: string[]) => void, value: string, on: boolean) {
    set(on ? [...list, value] : list.filter((item) => item !== value));
  }

  const nothingSelected =
    [agentIds, teamIds, workflowIds, evalIds].every((ids) => ids.length === 0) && !dataSubjects;

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        issue.mutate();
      }}
      className="border-border bg-card flex flex-col gap-4 rounded border p-4"
      aria-label="Nova integração"
    >
      <div className="grid gap-4 sm:grid-cols-[1fr_140px]">
        <div className="flex flex-col gap-1">
          <label htmlFor={`${id}-name`} className="text-foreground text-[13px] font-medium">
            Sistema consumidor
          </label>
          <input
            id={`${id}-name`}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Ex.: atendimento-zendesk"
            className={inputCls}
          />
        </div>
        <div className="flex flex-col gap-1">
          <label htmlFor={`${id}-days`} className="text-foreground text-[13px] font-medium">
            Validade (dias)
          </label>
          <input
            id={`${id}-days`}
            type="number"
            min={1}
            max={90}
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className={inputCls}
          />
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <fieldset className="flex flex-col gap-1.5">
          <legend className="text-foreground mb-1 text-[13px] font-medium">Agentes</legend>
          {agents?.length === 0 && (
            <p className="text-muted-foreground text-[11px]">Nenhum agente publicado.</p>
          )}
          {agents?.map((agent) => (
            <label key={agent.id} className="flex items-center gap-2 text-[13px]">
              <input
                type="checkbox"
                checked={agentIds.includes(agent.id)}
                onChange={(e) => toggle(agentIds, setAgentIds, agent.id, e.target.checked)}
              />
              <span className="text-foreground">{agent.name}</span>
            </label>
          ))}
        </fieldset>
        <fieldset className="flex flex-col gap-1.5">
          <legend className="text-foreground mb-1 text-[13px] font-medium">Times</legend>
          {teams?.length === 0 && (
            <p className="text-muted-foreground text-[11px]">Nenhum time publicado.</p>
          )}
          {teams?.map((team) => (
            <label key={team.id} className="flex items-center gap-2 text-[13px]">
              <input
                type="checkbox"
                checked={teamIds.includes(team.id)}
                onChange={(e) => toggle(teamIds, setTeamIds, team.id, e.target.checked)}
              />
              <span className="text-foreground">{team.name}</span>
            </label>
          ))}
        </fieldset>
        <fieldset className="flex flex-col gap-1.5">
          <legend className="text-foreground mb-1 text-[13px] font-medium">Workflows</legend>
          {workflows?.length === 0 && (
            <p className="text-muted-foreground text-[11px]">Nenhum workflow publicado.</p>
          )}
          {workflows?.map((workflow) => (
            <label key={workflow.id} className="flex items-center gap-2 text-[13px]">
              <input
                type="checkbox"
                checked={workflowIds.includes(workflow.id)}
                onChange={(e) => toggle(workflowIds, setWorkflowIds, workflow.id, e.target.checked)}
              />
              <span className="text-foreground">{workflow.name}</span>
            </label>
          ))}
        </fieldset>
      </div>

      <fieldset className="flex flex-col gap-1.5">
        <legend className="text-foreground mb-1 text-[13px] font-medium">
          Suíte de testes (CI)
        </legend>
        <p className="text-muted-foreground text-[11px]">
          O token roda e lê o resultado da suíte do que for marcado, para o pipeline de quem os
          consome. Cada execução gasta tokens até o token ser revogado; casos e gate continuam só no
          painel.
        </p>
        {testable.map((config) => (
          <label key={config.id} className="flex items-center gap-2 text-[13px]">
            <input
              type="checkbox"
              checked={evalIds.includes(config.id)}
              onChange={(e) => toggle(evalIds, setEvalIds, config.id, e.target.checked)}
            />
            <span className="text-foreground">{config.name}</span>
          </label>
        ))}
      </fieldset>

      <fieldset className="flex flex-col gap-1.5">
        <legend className="text-foreground mb-1 text-[13px] font-medium">
          Pedidos de titular (LGPD)
        </legend>
        <label className="flex items-center gap-2 text-[13px]">
          <input
            type="checkbox"
            checked={dataSubjects}
            onChange={(e) => setDataSubjects(e.target.checked)}
          />
          <span className="text-foreground">
            Consultar, exportar e apagar os próprios dados de conversa pelo sistema da empresa
          </span>
        </label>
        {dataSubjects && (
          <p className="text-[11px] text-amber-600 dark:text-amber-400">
            O token pede pelo próprio titular, que reúne todas as conversas da integração. Para
            separar clientes finais, use uma integração por sistema.
          </p>
        )}
      </fieldset>

      <PersonLimitField
        audience="integration"
        value={personLimit}
        onChange={setPersonLimit}
        className={inputCls}
      />

      {issue.isError && (
        <p className="text-destructive text-[13px]" role="alert">
          {issue.error.message}
        </p>
      )}
      <div className="flex justify-end">
        <Button
          type="submit"
          disabled={issue.isPending || !name.trim() || nothingSelected}
          variant="strong"
        >
          {issue.isPending ? "Emitindo…" : "Emitir token"}
        </Button>
      </div>
    </form>
  );
}

function EditAccess({ item, onClose }: { item: Integration; onClose: () => void }) {
  const { data: agents } = usePublished("agent");
  const { data: teams } = usePublished("team");
  const { data: workflows } = usePublished("workflow");
  const { data: testableAgents } = useTestable("agent");
  const { data: testableTeams } = useTestable("team");
  const { data: testableWorkflows } = useTestable("workflow");
  // sem as listas, um config liberado apareceria pelo id
  if (!agents || !teams || !workflows || !testableAgents || !testableTeams || !testableWorkflows)
    return <p className="text-muted-foreground w-full text-[13px]">Carregando…</p>;
  return (
    <AccessForm
      integration={item}
      agents={agents}
      teams={teams}
      workflows={workflows}
      testable={[...testableAgents, ...testableTeams, ...testableWorkflows]}
      onClose={onClose}
    />
  );
}

function IntegrationRow({ item, names }: { item: Integration; names: Record<string, string> }) {
  const queryClient = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const [open, setOpen] = useState<"renew" | "access" | "webhook" | "kit" | null>(null);
  const [renewed, setRenewed] = useState<Issued | null>(null);
  const revoke = useMutation({
    mutationFn: async () => {
      const result = await client.DELETE("/api/v1/integrations/{integration_id}", {
        params: { path: { integration_id: item.id } },
      });
      if (result.error) throw new Error("Falha ao revogar");
    },
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["integrations"] }),
  });
  const usable = item.credentials.some(isUsable);
  const status = item.revoked_at ? "revogada" : usable ? "ativa" : "sem credencial válida";
  const resources = [...item.agent_ids, ...item.team_ids, ...item.workflow_ids].map(
    (configId) => names[configId] ?? configId,
  );
  const suites = item.eval_ids.map((i) => names[i] ?? i);

  return (
    <li className="border-border bg-card flex flex-wrap items-center justify-between gap-3 rounded border px-4 py-3">
      <div className="flex min-w-0 flex-col gap-0.5">
        <span className="text-foreground text-[13px] font-medium">
          {item.name}{" "}
          <span
            className={`ml-1 text-[11px] ${status === "ativa" ? "text-accent" : "text-muted-foreground"}`}
          >
            {status}
          </span>
          {status === "ativa" && !item.on_current_key && (
            <span
              className="ml-1 text-[11px] text-amber-600 dark:text-amber-400"
              title="Assinado com a chave JWT anterior ou antes do kid: renove antes de tirar a chave anterior"
            >
              chave anterior
            </span>
          )}
        </span>
        {resources.length > 0 && (
          <span className="text-muted-foreground text-[13px]">
            Pode chamar: {resources.join(", ")}
          </span>
        )}
        {suites.length > 0 && (
          <span className="text-muted-foreground text-[13px]">
            Roda a suíte de: {suites.join(", ")}
          </span>
        )}
        {item.data_subjects && (
          <span className="text-[13px] text-amber-600 dark:text-amber-400">
            Pede dados de titulares
          </span>
        )}
        <PersonLimitText value={item.person_monthly_usd} />
        {item.webhook && (
          <span className="text-muted-foreground text-[13px]">Avisa: {item.webhook.host}</span>
        )}
        <span className="text-muted-foreground text-[11px]">
          criada por {item.created_by} em {formatDate(item.created_at)}
        </span>
        <CredentialList integration={item} />
        {!item.revoked_at && (
          <CallerBudgetEditor subject={`integration:${item.id}`} label={item.name} />
        )}
      </div>
      {!item.revoked_at &&
        (confirm ? (
          <div className="flex gap-2">
            <Button
              onClick={() => revoke.mutate()}
              disabled={revoke.isPending}
              variant="destructive"
            >
              Confirmar revogação
            </Button>
            <Button onClick={() => setConfirm(false)} variant="muted">
              Manter
            </Button>
          </div>
        ) : (
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setOpen("renew")} aria-label={`Renovar ${item.name}`}>
              Renovar
            </Button>
            {resources.length > 0 && (
              <Button
                onClick={() => setOpen("kit")}
                variant="muted"
                aria-label={`Como chamar ${item.name}`}
              >
                Como chamar
              </Button>
            )}
            <Button
              onClick={() => setOpen("webhook")}
              variant="muted"
              aria-label={`Webhook de ${item.name}`}
            >
              Webhook
            </Button>
            <Button
              onClick={() => setOpen("access")}
              variant="muted"
              aria-label={`Editar acesso de ${item.name}`}
            >
              Editar acesso
            </Button>
            <Button onClick={() => setConfirm(true)} variant="subtleDestructive">
              Revogar
            </Button>
          </div>
        ))}
      {revoke.isError && (
        <p className="text-destructive w-full text-[13px]" role="alert">
          {revoke.error.message}
        </p>
      )}
      {open === "renew" && (
        <RenewForm
          integration={item}
          onIssued={(issued) => {
            setOpen(null);
            setRenewed(issued);
          }}
          onCancel={() => setOpen(null)}
        />
      )}
      {open === "kit" && !item.revoked_at && (
        <IntegrationKit integration={item} names={names} onClose={() => setOpen(null)} />
      )}
      {open === "webhook" && !item.revoked_at && (
        <IntegrationWebhook integration={item} onClose={() => setOpen(null)} />
      )}
      {open === "access" && <EditAccess item={item} onClose={() => setOpen(null)} />}
      {renewed && (
        <div className="w-full">
          <IssuedToken issued={renewed} onClose={() => setRenewed(null)} />
        </div>
      )}
    </li>
  );
}

export default function IntegrationsPage() {
  const canIssue = useCan("integrations:write");
  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-border bg-background sticky top-0 z-10 flex h-11 flex-none items-center border-b px-6">
        <h1 className="text-foreground text-sm font-medium">Integrações</h1>
      </header>
      <main className="mx-auto flex w-full max-w-4xl flex-col gap-4 px-6 py-6">
        <p className="text-muted-foreground text-[13px]">
          Tokens para sistemas externos e assistentes de IA chamarem agentes, times e workflows pela
          API ou como ferramentas via MCP. Cada token só enxerga e executa o que foi liberado nele.
          Só owners emitem e revogam.
        </p>
        {canIssue ? (
          <IntegrationsManager />
        ) : (
          <p role="status" className="text-foreground text-[13px]">
            Seu papel não emite tokens. Peça a um owner do painel a integração de que precisa.
          </p>
        )}
      </main>
    </div>
  );
}

function IntegrationsManager() {
  const [issued, setIssued] = useState<Issued | null>(null);
  const { data: agents } = useTestable("agent");
  const { data: teams } = useTestable("team");
  const { data: workflows } = useTestable("workflow");
  const names = Object.fromEntries(
    [...(agents ?? []), ...(teams ?? []), ...(workflows ?? [])].map((config) => [
      config.id,
      config.name,
    ]),
  );
  const { data, isPending, isError } = useQuery({
    queryKey: ["integrations"],
    queryFn: async () => {
      const result = await client.GET("/api/v1/integrations");
      if (result.error) throw new Error("Falha ao carregar integrações");
      return result.data!;
    },
  });

  return (
    <>
      {issued && <IssuedToken issued={issued} onClose={() => setIssued(null)} />}
      <NewIntegration onIssued={setIssued} />

      {isPending && <p className="text-muted-foreground text-[13px]">Carregando…</p>}
      {isError && (
        <p className="text-destructive text-[13px]" role="alert">
          Não foi possível carregar as integrações. Apenas owners têm acesso.
        </p>
      )}
      {data && data.length === 0 && (
        <div className="border-border flex flex-col items-center gap-2 rounded border border-dashed px-6 py-8 text-center">
          <KeyRound className="text-accent h-5 w-5" aria-hidden />
          <p className="text-foreground text-sm">Nenhuma integração emitida</p>
        </div>
      )}
      {data && data.length > 0 && (
        <ul className="flex flex-col gap-2" aria-label="Integrações">
          {data.map((item) => (
            <IntegrationRow key={item.id} item={item} names={names} />
          ))}
        </ul>
      )}
    </>
  );
}
