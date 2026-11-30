"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BookOpen, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { CatalogHeader } from "@/components/layout/catalog-header";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import { type EmbedderInfo, useEmbedders, useKnowledgeBases } from "@/lib/api/knowledge";
import { useCan } from "@/lib/api/users";

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground transition-colors focus:border-accent focus:outline-none";

// sugere o slug a partir do nome: sem acento, minúsculo e com _ no lugar do resto
function slugify(name: string): string {
  const slug = name
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 31);
  if (!slug) return "";
  // mesmo padrão do slug na API: começa por letra e tem até 31 caracteres
  return /^[a-z]/.test(slug) ? slug : `kb_${slug}`.slice(0, 31);
}

function NewBaseForm({ embedders, onDone }: { embedders: EmbedderInfo[]; onDone: () => void }) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const fallback =
    embedders.find((e) => e.default && e.configured) ?? embedders.find((e) => e.configured);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [description, setDescription] = useState("");
  const [embedder, setEmbedder] = useState(fallback?.name ?? "voyage");

  const create = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/knowledge-bases", {
        body: {
          name,
          slug: slugTouched ? slug : slugify(name),
          description,
          chunk_size: 2000,
          embedder: embedder as EmbedderInfo["name"],
        },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao criar a base"));
      return result.data!;
    },
    onSuccess: (base) => {
      void queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] });
      onDone();
      router.push(`/conhecimento/${base.id}`);
    },
  });

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        create.mutate();
      }}
      className="border-border bg-card flex flex-col gap-4 rounded border p-4"
      aria-label="Nova base"
    >
      <FieldGroup>
        <Field>
          <FieldLabel htmlFor="kb-name">Nome</FieldLabel>
          <input
            id="kb-name"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            className={inputCls}
          />
        </Field>
        <Field>
          <FieldLabel htmlFor="kb-slug">Identificador</FieldLabel>
          <input
            id="kb-slug"
            value={slugTouched ? slug : slugify(name)}
            onChange={(event) => {
              setSlugTouched(true);
              setSlug(event.target.value);
            }}
            className={inputCls}
          />
          <FieldDescription>
            Vira o nome da busca do agente (<code>buscar_{slugTouched ? slug : slugify(name)}</code>
            ) e não muda depois.
          </FieldDescription>
        </Field>
        <Field>
          <FieldLabel htmlFor="kb-description">Descrição</FieldLabel>
          <textarea
            id="kb-description"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            rows={2}
            className={`${inputCls} resize-y`}
            placeholder="Ex.: políticas de RH — férias, benefícios e reembolso"
          />
          <FieldDescription>
            O agente lê a descrição para decidir quando buscar aqui.
          </FieldDescription>
        </Field>
        <Field>
          <FieldLabel htmlFor="kb-embedder">Modelo de indexação (embedder)</FieldLabel>
          <select
            id="kb-embedder"
            value={embedder}
            onChange={(e) => setEmbedder(e.target.value as EmbedderInfo["name"])}
            className={inputCls}
          >
            {embedders.map((embedder) => (
              <option key={embedder.name} value={embedder.name} disabled={!embedder.configured}>
                {embedder.name} · {embedder.model}
                {embedder.configured ? "" : " (sem chave na API)"}
              </option>
            ))}
          </select>
          <FieldDescription>Fixo depois de criada: trocar exige recriar a base.</FieldDescription>
        </Field>
      </FieldGroup>
      {create.isError && (
        <p className="text-destructive text-[13px]" role="alert">
          {create.error.message}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button variant="muted" onClick={onDone}>
          Cancelar
        </Button>
        <Button type="submit" variant="strong" disabled={create.isPending || !name || !fallback}>
          {create.isPending ? "Criando…" : "Criar base"}
        </Button>
      </div>
    </form>
  );
}

export default function KnowledgeBasesPage() {
  const { data: bases, isPending, isError } = useKnowledgeBases();
  const { data: embedders } = useEmbedders();
  const [creating, setCreating] = useState(false);
  const canWrite = useCan("knowledge_bases:write");
  const noKey = embedders && !embedders.some((e) => e.configured);

  return (
    <main className="mx-auto w-full max-w-[88rem] px-4 py-6 sm:px-7 lg:px-10 lg:py-9">
      <CatalogHeader
        title="Conhecimento"
        description="Organize os documentos que seus agentes consultam ao responder."
        action={
          canWrite && (
            <Button
              variant={creating ? "muted" : "strong"}
              className="h-10"
              onClick={() => setCreating(true)}
              disabled={creating}
              aria-expanded={creating}
            >
              <Plus aria-hidden />
              Nova base
            </Button>
          )
        }
      />

      <div className="flex flex-col gap-4">
        {noKey && (
          <p
            className="rounded border border-amber-400/40 px-3 py-2 text-[13px] text-amber-600 dark:text-amber-400"
            role="alert"
          >
            Nenhum embedder com chave na API. Defina <code>VOYAGE_API_KEY</code> ou{" "}
            <code>OPENAI_API_KEY</code> para criar bases.
          </p>
        )}

        {canWrite && creating && embedders && (
          <NewBaseForm embedders={embedders} onDone={() => setCreating(false)} />
        )}

        {isPending && <p className="text-muted-foreground text-[13px]">Carregando…</p>}
        {isError && (
          <p className="text-destructive text-[13px]" role="alert">
            Não foi possível carregar as bases.
          </p>
        )}
        {bases && bases.length === 0 && !creating && (
          <div className="border-border bg-card flex flex-col items-center gap-3 rounded-lg border border-dashed px-6 py-10 text-center">
            <BookOpen className="text-accent h-5 w-5" aria-hidden />
            <p className="text-foreground text-sm">Nenhuma base de conhecimento</p>
            <p className="text-muted-foreground max-w-md text-[13px]">
              Crie uma base, envie PDFs, documentos ou páginas, e ligue a base aos agentes que devem
              consultá-la.
            </p>
          </div>
        )}
        {bases && bases.length > 0 && (
          <ul className="flex flex-col gap-2">
            {bases.map((base) => (
              <li key={base.id}>
                <Link
                  href={`/conhecimento/${base.id}`}
                  className="border-border bg-card hover:border-accent/50 focus-visible:ring-ring flex flex-col gap-1 rounded-lg border px-4 py-3 transition-colors focus-visible:ring-2 focus-visible:outline-none"
                >
                  <span className="text-foreground text-base font-semibold wrap-break-word">
                    {base.name}
                  </span>
                  {base.description && (
                    <span className="text-muted-foreground text-[13px]">{base.description}</span>
                  )}
                  <span className="text-muted-foreground text-[11px]">
                    <code>buscar_{base.slug}</code> · {base.embedder_model}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </main>
  );
}
