"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";
import { PersonLimitField } from "@/components/person-limit";
import { Button } from "@/components/ui/button";
import { parseUsd, usdText } from "@/lib/usd-input";

type Integration = components["schemas"]["IntegrationResponse"];
type Credential = components["schemas"]["CredentialResponse"];
type Issued = components["schemas"]["IssuedIntegration"];

export interface ConfigOption {
  id: string;
  name: string;
}

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground focus:border-accent focus:outline-none";

const STATUS_LABELS: Record<Credential["status"], string> = {
  active: "ativa",
  overlap: "substituída, ainda vale",
  expired: "vencida",
  revoked: "revogada",
};

const DEFAULT_VALID_DAYS = 30;
const DEFAULT_OVERLAP_DAYS = 7;
const MAX_DAYS = 90;
// mesmos marcos do aviso de vencimento da API (ADR-0052)
const EXPIRY_WARNING_DAYS = 14;
const DAY_MS = 24 * 60 * 60 * 1000;

export function isUsable(credential: Credential): boolean {
  return credential.status === "active" || credential.status === "overlap";
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("pt-BR");
}

function daysUntil(iso: string): number {
  return Math.max(0, Math.ceil((new Date(iso).getTime() - Date.now()) / DAY_MS));
}

function daysLeftText(iso: string): string {
  const days = daysUntil(iso);
  return days === 1 ? "falta 1 dia" : `faltam ${days} dias`;
}

function CredentialItem({
  integration,
  credential,
  newest,
}: {
  integration: Integration;
  credential: Credential;
  newest: boolean;
}) {
  const queryClient = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const revoke = useMutation({
    mutationFn: async () => {
      const result = await client.DELETE(
        "/api/v1/integrations/{integration_id}/credentials/{credential_id}",
        { params: { path: { integration_id: integration.id, credential_id: credential.id } } },
      );
      if (result.error)
        throw new Error(apiErrorMessage(result.error, "Falha ao revogar a credencial"));
    },
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["integrations"] }),
  });
  const usable = isUsable(credential);
  // só a mais nova pede atenção: a substituída vence de propósito
  const expiring = newest && usable && daysUntil(credential.expires_at) <= EXPIRY_WARNING_DAYS;

  return (
    <li className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
      <span className="text-muted-foreground">
        Emitida em {formatDate(credential.created_at)} por {credential.created_by} ·{" "}
        {STATUS_LABELS[credential.status]}
        {usable && (
          <span className={expiring ? "text-amber-600 dark:text-amber-400" : undefined}>
            {" "}
            até {formatDate(credential.expires_at)} ({daysLeftText(credential.expires_at)})
          </span>
        )}
      </span>
      {usable &&
        (confirm ? (
          <span className="flex gap-2">
            <Button
              size="xs"
              variant="destructive"
              disabled={revoke.isPending}
              onClick={() => revoke.mutate()}
            >
              Confirmar revogação da credencial
            </Button>
            <Button size="xs" variant="muted" onClick={() => setConfirm(false)}>
              Manter credencial
            </Button>
          </span>
        ) : (
          <Button
            size="xs"
            variant="muted"
            onClick={() => setConfirm(true)}
            aria-label={`Revogar credencial de ${integration.name} emitida em ${formatDate(credential.created_at)}`}
          >
            Revogar credencial
          </Button>
        ))}
      {revoke.isError && (
        <p className="text-destructive w-full" role="alert">
          {revoke.error.message}
        </p>
      )}
    </li>
  );
}

/** Credenciais que ainda valem; as antigas ficam recolhidas. */
export function CredentialList({ integration }: { integration: Integration }) {
  const usable = integration.credentials.filter(isUsable);
  const past = integration.credentials.filter((credential) => !isUsable(credential));
  const newestId = usable[0]?.id;
  return (
    <div className="flex flex-col gap-1.5">
      {usable.length > 0 && (
        <ul className="flex flex-col gap-1.5" aria-label={`Credenciais de ${integration.name}`}>
          {usable.map((credential) => (
            <CredentialItem
              key={credential.id}
              integration={integration}
              credential={credential}
              newest={credential.id === newestId}
            />
          ))}
        </ul>
      )}
      {past.length > 0 && (
        <details className="text-[12px]">
          <summary className="text-muted-foreground cursor-pointer">
            Credenciais anteriores ({past.length.toLocaleString("pt-BR")})
          </summary>
          <ul className="mt-1.5 flex flex-col gap-1.5">
            {past.map((credential) => (
              <CredentialItem
                key={credential.id}
                integration={integration}
                credential={credential}
                newest={false}
              />
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function daysOutOfRange(days: number, minimum: number): boolean {
  return !Number.isInteger(days) || days < minimum || days > MAX_DAYS;
}

/** Emite outra credencial da mesma integração, com o prazo da anterior. */
export function RenewForm({
  integration,
  onIssued,
  onCancel,
}: {
  integration: Integration;
  onIssued: (issued: Issued) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const queryClient = useQueryClient();
  const [validDays, setValidDays] = useState(String(DEFAULT_VALID_DAYS));
  const [overlapDays, setOverlapDays] = useState(String(DEFAULT_OVERLAP_DAYS));
  const renew = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/integrations/{integration_id}/credentials", {
        params: { path: { integration_id: integration.id } },
        body: { expires_in_days: Number(validDays), overlap_days: Number(overlapDays) },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao renovar"));
      return result.data!;
    },
    onSuccess: (issued) => {
      void queryClient.invalidateQueries({ queryKey: ["integrations"] });
      onIssued(issued);
    },
  });
  const hasPrevious = integration.credentials.some(isUsable);
  // campo vazio não pode virar zero: zero derruba a credencial anterior na hora
  const invalid =
    validDays.trim() === "" ||
    overlapDays.trim() === "" ||
    daysOutOfRange(Number(validDays), 1) ||
    daysOutOfRange(Number(overlapDays), 0);

  return (
    <form
      aria-label={`Renovar ${integration.name}`}
      className="border-border flex w-full flex-col gap-3 rounded border p-3"
      onSubmit={(event) => {
        event.preventDefault();
        renew.mutate();
      }}
    >
      <p className="text-muted-foreground text-[12px]">
        A nova credencial mantém acesso, orçamento, memória e conversas da integração.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="flex flex-col gap-1">
          <label htmlFor={`${id}-valid`} className="text-foreground text-[13px] font-medium">
            Validade da nova (dias)
          </label>
          <input
            id={`${id}-valid`}
            type="number"
            min={1}
            max={MAX_DAYS}
            value={validDays}
            onChange={(e) => setValidDays(e.target.value)}
            className={inputCls}
          />
        </div>
        {hasPrevious && (
          <div className="flex flex-col gap-1">
            <label htmlFor={`${id}-overlap`} className="text-foreground text-[13px] font-medium">
              A anterior ainda vale por (dias)
            </label>
            <input
              id={`${id}-overlap`}
              type="number"
              min={0}
              max={MAX_DAYS}
              value={overlapDays}
              onChange={(e) => setOverlapDays(e.target.value)}
              aria-describedby={`${id}-overlap-hint`}
              className={inputCls}
            />
            <p id={`${id}-overlap-hint`} className="text-muted-foreground text-[11px]">
              Tempo para trocar o token no sistema. Zero revoga a anterior na hora.
            </p>
          </div>
        )}
      </div>
      {renew.isError && (
        <p className="text-destructive text-[13px]" role="alert">
          {renew.error.message}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="xs" variant="strong" disabled={invalid || renew.isPending}>
          {renew.isPending ? "Renovando…" : "Emitir nova credencial"}
        </Button>
        <Button size="xs" variant="muted" onClick={onCancel}>
          Cancelar
        </Button>
      </div>
    </form>
  );
}

function OptionGroup({
  legend,
  options,
  selected,
  onChange,
}: {
  legend: string;
  options: ConfigOption[];
  selected: string[];
  onChange: (next: string[]) => void;
}) {
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="text-foreground mb-1 text-[13px] font-medium">{legend}</legend>
      {options.length === 0 && <p className="text-muted-foreground text-[11px]">Nenhum.</p>}
      {options.map((option) => (
        <label key={option.id} className="flex items-center gap-2 text-[13px]">
          <input
            type="checkbox"
            checked={selected.includes(option.id)}
            onChange={(e) =>
              onChange(
                e.target.checked
                  ? [...selected, option.id]
                  : selected.filter((item) => item !== option.id),
              )
            }
          />
          <span className="text-foreground">{option.name}</span>
        </label>
      ))}
    </fieldset>
  );
}

/** Junta o que já está liberado e saiu da lista (removido), para poder ser desmarcado. */
function withReleased(options: ConfigOption[], released: string[]): ConfigOption[] {
  const known = new Set(options.map((option) => option.id));
  return [...options, ...released.filter((id) => !known.has(id)).map((id) => ({ id, name: id }))];
}

/** Muda nome e acesso da integração, sem emitir outra credencial. */
export function AccessForm({
  integration,
  agents,
  teams,
  workflows,
  testable,
  onClose,
}: {
  integration: Integration;
  agents: ConfigOption[];
  teams: ConfigOption[];
  workflows: ConfigOption[];
  testable: ConfigOption[];
  onClose: () => void;
}) {
  const id = useId();
  const queryClient = useQueryClient();
  const [name, setName] = useState(integration.name);
  const [agentIds, setAgentIds] = useState(integration.agent_ids);
  const [teamIds, setTeamIds] = useState(integration.team_ids);
  const [workflowIds, setWorkflowIds] = useState(integration.workflow_ids);
  const [evalIds, setEvalIds] = useState(integration.eval_ids);
  const [dataSubjects, setDataSubjects] = useState(integration.data_subjects);
  const [personLimit, setPersonLimit] = useState(usdText(integration.person_monthly_usd));
  const save = useMutation({
    mutationFn: async () => {
      const result = await client.PUT("/api/v1/integrations/{integration_id}", {
        params: { path: { integration_id: integration.id } },
        body: {
          name: name.trim(),
          agent_ids: agentIds,
          team_ids: teamIds,
          workflow_ids: workflowIds,
          eval_ids: evalIds,
          data_subjects: dataSubjects,
          person_monthly_usd: parseUsd(personLimit),
        },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao salvar o acesso"));
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["integrations"] });
      onClose();
    },
  });
  const nothingSelected =
    [agentIds, teamIds, workflowIds, evalIds].every((ids) => ids.length === 0) && !dataSubjects;

  return (
    <form
      aria-label={`Editar acesso de ${integration.name}`}
      className="border-border flex w-full flex-col gap-3 rounded border p-3"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      <p className="text-muted-foreground text-[12px]">
        Vale para as credenciais já emitidas, em até 30 segundos. O token não muda.
      </p>
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-name`} className="text-foreground text-[13px] font-medium">
          Nome da integração
        </label>
        <input
          id={`${id}-name`}
          value={name}
          maxLength={255}
          onChange={(e) => setName(e.target.value)}
          className={inputCls}
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <OptionGroup
          legend="Agentes liberados"
          options={withReleased(agents, integration.agent_ids)}
          selected={agentIds}
          onChange={setAgentIds}
        />
        <OptionGroup
          legend="Times liberados"
          options={withReleased(teams, integration.team_ids)}
          selected={teamIds}
          onChange={setTeamIds}
        />
        <OptionGroup
          legend="Workflows liberados"
          options={withReleased(workflows, integration.workflow_ids)}
          selected={workflowIds}
          onChange={setWorkflowIds}
        />
      </div>
      <OptionGroup
        legend="Suítes liberadas"
        options={withReleased(testable, integration.eval_ids)}
        selected={evalIds}
        onChange={setEvalIds}
      />
      <label className="flex items-center gap-2 text-[13px]">
        <input
          type="checkbox"
          checked={dataSubjects}
          onChange={(e) => setDataSubjects(e.target.checked)}
        />
        <span className="text-foreground">Pedidos de titular pela integração</span>
      </label>
      <PersonLimitField
        audience="integration"
        value={personLimit}
        onChange={setPersonLimit}
        className={inputCls}
      />
      {save.isError && (
        <p className="text-destructive text-[13px]" role="alert">
          {save.error.message}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          size="xs"
          variant="strong"
          disabled={save.isPending || !name.trim() || nothingSelected}
        >
          {save.isPending ? "Salvando…" : "Salvar acesso"}
        </Button>
        <Button size="xs" variant="muted" onClick={onClose}>
          Cancelar
        </Button>
      </div>
    </form>
  );
}
