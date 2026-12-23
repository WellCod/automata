"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";
import {
  EXAMPLE_LABELS,
  type ExampleLanguage,
  integrationExample,
  type ResourceKind,
} from "@/lib/integration-examples";
import { Button } from "@/components/ui/button";

type Integration = components["schemas"]["IntegrationResponse"];
type TestCallResult = components["schemas"]["TestCallResult"];

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground focus:border-accent focus:outline-none";

const LANGUAGES = Object.keys(EXAMPLE_LABELS) as ExampleLanguage[];

const RESULT_LABELS: Record<TestCallResult["status"], string> = {
  success: "Respondeu",
  paused: "Pausou para aprovação",
  cancelled: "Foi cancelado",
  error: "Terminou com erro",
  refused: "A API recusou",
};

interface Resource {
  id: string;
  kind: ResourceKind;
}

function released(integration: Integration): Resource[] {
  return [
    ...integration.agent_ids.map((id) => ({ id, kind: "agent" as const })),
    ...integration.team_ids.map((id) => ({ id, kind: "team" as const })),
    ...integration.workflow_ids.map((id) => ({ id, kind: "workflow" as const })),
  ];
}

/** Endereço da API com o que falta para ele funcionar de fora. */
function AddressNotice() {
  const { data: address, isError } = useApiAddress();
  if (isError)
    return (
      <p className="text-destructive text-[12px]" role="alert">
        Não foi possível conferir o endereço da API.
      </p>
    );
  if (!address) return null;
  if (address.status === "not_configured")
    return (
      <p className="text-[12px] text-amber-600 dark:text-amber-400" role="status">
        A API não tem endereço público: defina <code>API_DOMAIN</code> no servidor. Até lá, nenhum
        sistema de fora consegue chamar, e o exemplo usa um endereço fictício.
      </p>
    );
  if (address.status === "unreachable")
    return (
      <p className="text-[12px] text-amber-600 dark:text-amber-400" role="status">
        A API não respondeu em <code>{address.base_url}</code>. Confira o DNS e o proxy. A
        conferência parte do próprio servidor: algumas redes o impedem de chamar o endereço público
        mesmo quando ele funciona de fora.
      </p>
    );
  return (
    <p className="text-muted-foreground text-[12px]" role="status">
      API no ar em <code className="text-foreground">{address.base_url}</code>
    </p>
  );
}

function useApiAddress() {
  return useQuery({
    queryKey: ["integrations", "kit", "address"],
    queryFn: async () => {
      const result = await client.GET("/api/v1/integrations/kit/address");
      if (result.error) throw new Error("Falha ao conferir o endereço da API");
      return result.data!;
    },
  });
}

/** Exemplos de chamada e teste com credencial de 5 minutos, que nunca chega ao navegador. */
export function IntegrationKit({
  integration,
  names,
  onClose,
}: {
  integration: Integration;
  names: Record<string, string>;
  onClose: () => void;
}) {
  const id = useId();
  const resources = released(integration);
  const [configId, setConfigId] = useState(resources[0]?.id ?? "");
  const [language, setLanguage] = useState<ExampleLanguage>("curl");
  const [message, setMessage] = useState("Olá");
  const [copied, setCopied] = useState(false);
  const { data: address } = useApiAddress();
  const resource = resources.find((item) => item.id === configId) ?? resources[0];

  const test = useMutation({
    mutationFn: async (chosenId: string) => {
      const result = await client.POST("/api/v1/integrations/{integration_id}/test", {
        params: { path: { integration_id: integration.id } },
        body: { config_id: chosenId, message: message.trim() },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha no teste"));
      return result.data!;
    },
  });
  if (!resource) return null;
  const example = integrationExample(
    language,
    address?.base_url ?? null,
    resource.kind,
    resource.id,
  );

  return (
    <section
      aria-label={`Como chamar ${integration.name}`}
      className="border-border flex w-full flex-col gap-3 rounded border p-3"
    >
      <AddressNotice />
      <div className="flex flex-col gap-1">
        <label htmlFor={`${id}-resource`} className="text-foreground text-[13px] font-medium">
          Recurso
        </label>
        <select
          id={`${id}-resource`}
          value={resource.id}
          onChange={(e) => {
            setConfigId(e.target.value);
            setCopied(false);
            test.reset();
          }}
          className={inputCls}
        >
          {resources.map((item) => (
            <option key={item.id} value={item.id}>
              {names[item.id] ?? item.id}
            </option>
          ))}
        </select>
      </div>
      <div role="group" aria-label="Linguagem do exemplo" className="flex flex-wrap gap-2">
        {LANGUAGES.map((option) => (
          <Button
            key={option}
            size="xs"
            variant={option === language ? "strong" : "muted"}
            aria-pressed={option === language}
            onClick={() => {
              setLanguage(option);
              setCopied(false);
            }}
          >
            {EXAMPLE_LABELS[option]}
          </Button>
        ))}
      </div>
      <pre
        aria-label="Exemplo de chamada"
        tabIndex={0}
        className="border-border bg-muted text-foreground overflow-x-auto rounded border p-2 text-[12px]"
      >
        {example}
      </pre>
      <div className="flex items-center gap-2">
        <Button
          size="xs"
          onClick={() => void navigator.clipboard.writeText(example).then(() => setCopied(true))}
        >
          Copiar exemplo
        </Button>
        <span aria-live="polite" className="text-accent text-[11px]">
          {copied && "Exemplo copiado"}
        </span>
      </div>
      <form
        className="border-border flex flex-col gap-2 border-t pt-3"
        onSubmit={(event) => {
          event.preventDefault();
          test.mutate(resource.id);
        }}
      >
        <label htmlFor={`${id}-message`} className="text-foreground text-[13px] font-medium">
          Testar agora com a mensagem
        </label>
        <div className="flex flex-wrap gap-2">
          <input
            id={`${id}-message`}
            value={message}
            maxLength={4000}
            aria-describedby={`${id}-hint`}
            onChange={(e) => setMessage(e.target.value)}
            className={`${inputCls} min-w-48 flex-1`}
          />
          <Button type="submit" variant="strong" disabled={test.isPending || !message.trim()}>
            {test.isPending ? "Chamando…" : "Testar agora"}
          </Button>
        </div>
        <p id={`${id}-hint`} className="text-muted-foreground text-[11px]">
          O servidor cria uma credencial de 5 minutos só para este recurso, chama a API e a revoga
          no fim. O run é de verdade: gasta tokens e conta no orçamento da integração. O endereço
          público não entra neste teste.
        </p>
      </form>
      {test.data && (
        <div role="status" className="flex flex-col gap-1 text-[13px]">
          <p
            className={
              test.data.status === "success"
                ? "text-accent font-medium"
                : "font-medium text-amber-600 dark:text-amber-400"
            }
          >
            {RESULT_LABELS[test.data.status]} (HTTP {test.data.http_status})
          </p>
          {test.data.content && (
            <p className="border-border bg-muted text-foreground max-h-60 overflow-y-auto rounded border p-2 whitespace-pre-wrap">
              {test.data.content}
            </p>
          )}
        </div>
      )}
      {test.isError && (
        <p className="text-destructive text-[13px]" role="alert">
          {test.error.message}
        </p>
      )}
      <div>
        <Button size="xs" variant="muted" onClick={onClose}>
          Fechar
        </Button>
      </div>
    </section>
  );
}
