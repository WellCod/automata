"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";

// instância vazia: três passos e agentes de exemplo para não começar do zero (UX-02)
export function FirstAgent() {
  const router = useRouter();
  const { data: templates } = useQuery({
    queryKey: ["templates"],
    queryFn: async () => {
      const result = await client.GET("/api/v1/templates");
      if (result.error) return [];
      return result.data!;
    },
  });
  const create = useMutation({
    mutationFn: async (key: string) => {
      const result = await client.POST("/api/v1/templates/{key}", { params: { path: { key } } });
      if (result.error)
        throw new Error(apiErrorMessage(result.error, "Falha ao criar a partir do exemplo"));
      return result.data!;
    },
    onSuccess: (data) => router.push(`/agents/${data.id}`),
    onError: (e) => toast.error(e.message),
  });

  return (
    <section
      aria-labelledby="first-agent-title"
      className="border-border bg-card flex flex-col gap-6 rounded-lg border p-5 sm:p-7"
    >
      <div>
        <h2 id="first-agent-title" className="text-foreground text-lg font-semibold">
          Seu primeiro agente
        </h2>
        <p className="text-muted-foreground mt-2 max-w-xl text-sm leading-relaxed">
          Crie um agente ou escolha um exemplo abaixo. Depois, selecione um modelo, salve as
          instruções como rascunho e teste uma resposta antes de publicar.
        </p>
      </div>
      {templates && templates.length > 0 && (
        <div className="border-border flex flex-col gap-3 border-t pt-5">
          <h3 className="text-foreground text-sm font-medium">Exemplos de agentes</h3>
          <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {templates.map((template) => (
              <li
                key={template.key}
                className="border-border flex flex-col gap-2.5 rounded-lg border p-4"
              >
                <span className="text-foreground text-sm font-semibold">{template.name}</span>
                <span className="text-muted-foreground text-sm">{template.description}</span>
                <Button
                  size="sm"
                  variant="muted"
                  className="mt-auto h-9 self-start"
                  disabled={create.isPending}
                  onClick={() => create.mutate(template.key)}
                  aria-label={`Criar a partir de ${template.name}`}
                >
                  {create.isPending && create.variables === template.key
                    ? "Criando…"
                    : "Usar exemplo"}
                </Button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
