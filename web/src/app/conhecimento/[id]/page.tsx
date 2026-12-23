"use client";

import { useWorkspaceTab } from "@/lib/workspace-url";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CircleHelp,
  FileText,
  FolderSync,
  Network,
  Search,
  Settings2,
  Upload,
} from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { toast } from "sonner";
import {
  type ChunkingSettings,
  ChunkingFields,
  ChunkPreviewPanel,
  DEFAULT_CHUNKING,
  overlapProblem,
  ReprocessBase,
} from "@/components/chunking-settings";
import { KnowledgeConnectors } from "@/components/knowledge-connectors";
import { KnowledgeGaps } from "@/components/knowledge-gaps";
import { DependenciesPanel } from "@/components/dependencies-panel";
import { DEFAULT_RETRIEVAL, RetrievalFields } from "@/components/retrieval-settings";
import { DocumentFieldsEditor, FieldChips, parseFields } from "@/components/document-fields";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import {
  type KnowledgeBase,
  type KnowledgeContent,
  type RetrievalSettings,
  type SearchComparison,
  type SearchHit,
  type SearchResult,
  uploadFile,
  useKnowledgeBase,
  useKnowledgeContents,
} from "@/lib/api/knowledge";
import { useCan } from "@/lib/api/users";
import { cn } from "@/lib/utils";

const inputCls =
  "w-full rounded border border-border bg-[var(--input)] px-3 py-1.5 text-[13px] text-foreground placeholder:text-muted-foreground transition-colors focus:border-accent focus:outline-none";

const ACCEPT = ".pdf,.docx,.md,.txt,.csv,.json";

function formatSize(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${bytes} B`;
}

function StatusBadge({ content }: { content: KnowledgeContent }) {
  if (content.status === "processing" && content.queued) {
    // esperando o worker de ingestão separado (ADR-0039)
    return <span className="text-muted-foreground text-[11px]">na fila…</span>;
  }
  if (content.status === "processing") {
    return <span className="text-[11px] text-amber-600 dark:text-amber-400">processando…</span>;
  }
  if (content.status === "failed") {
    return <span className="text-destructive text-[11px]">falhou</span>;
  }
  const suspects = content.suspect_chunks ?? 0;
  return (
    <span className="flex items-center gap-1.5 text-[11px]">
      <span className="text-accent">
        {content.chunk_count} trecho{content.chunk_count === 1 ? "" : "s"}
      </span>
      {suspects > 0 && (
        <span
          className="text-amber-600 dark:text-amber-400"
          title="Trechos com instrução dirigida ao assistente. Seguem indexados; o exame do resultado de tool decide no run."
        >
          {suspects} com instrução embutida
        </span>
      )}
    </span>
  );
}

function ContentRow({ baseId, content }: { baseId: string; content: KnowledgeContent }) {
  const queryClient = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const [editingFields, setEditingFields] = useState(false);
  const remove = useMutation({
    mutationFn: async () => {
      const result = await client.DELETE(
        "/api/v1/knowledge-bases/{base_id}/contents/{content_id}",
        {
          params: { path: { base_id: baseId, content_id: content.id } },
        },
      );
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao remover"));
    },
    onSuccess: () => {
      toast.success(`${content.name} removido`);
      void queryClient.invalidateQueries({ queryKey: ["knowledge-bases", baseId, "contents"] });
    },
    onError: (e) => toast.error(e.message),
  });
  const refetch = useMutation({
    mutationFn: async () => {
      const result = await client.POST(
        "/api/v1/knowledge-bases/{base_id}/contents/{content_id}/refresh",
        { params: { path: { base_id: baseId, content_id: content.id } } },
      );
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao baixar de novo"));
    },
    onSuccess: () => {
      // só reindexa se mudou; a lista mostra o estado
      toast.success(`${content.name}: baixando de novo`);
      void queryClient.invalidateQueries({ queryKey: ["knowledge-bases", baseId, "contents"] });
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <li className="border-border bg-card flex flex-col gap-1 rounded border px-3 py-2">
      <div className="flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <FileText className="text-muted-foreground h-3.5 w-3.5 flex-none" aria-hidden />
          <span className="text-foreground truncate text-[13px] font-medium">{content.name}</span>
          <StatusBadge content={content} />
        </div>
        <div className="flex flex-none items-center gap-2">
          <span className="text-muted-foreground text-[11px]">
            {content.source_type === "url"
              ? "URL"
              : content.source_type === "connector"
                ? `Conector · ${content.extension.toUpperCase()}`
                : content.extension.toUpperCase()}{" "}
            · {formatSize(content.size_bytes)}
          </span>
          {content.source_type === "url" && content.status !== "processing" && (
            <Button
              size="xs"
              variant="muted"
              disabled={refetch.isPending}
              onClick={() => refetch.mutate()}
            >
              Baixar de novo
            </Button>
          )}
          {content.status !== "processing" && !editingFields && (
            <Button size="xs" variant="muted" onClick={() => setEditingFields(true)}>
              Campos
            </Button>
          )}
          {confirm ? (
            <>
              <Button size="xs" variant="destructive" onClick={() => remove.mutate()}>
                Confirmar
              </Button>
              <Button size="xs" variant="muted" onClick={() => setConfirm(false)}>
                Manter
              </Button>
            </>
          ) : (
            <Button size="xs" variant="subtleDestructive" onClick={() => setConfirm(true)}>
              Remover
            </Button>
          )}
        </div>
      </div>
      {content.source_type === "url" && content.source !== content.name && (
        <span className="text-muted-foreground truncate text-[11px]">{content.source}</span>
      )}
      {content.source_type === "url" && content.refresh_every_hours && (
        <span className="text-muted-foreground text-[11px]">
          Reindexa a cada {content.refresh_every_hours} h, se a página mudar
        </span>
      )}
      {content.source_type === "connector" && content.external_path && (
        <span className="text-muted-foreground truncate text-[11px]">{content.external_path}</span>
      )}
      {!editingFields && <FieldChips fields={content.fields} />}
      {editingFields && (
        <DocumentFieldsEditor
          baseId={baseId}
          contentId={content.id}
          name={content.name}
          fields={content.fields}
          onClose={() => setEditingFields(false)}
        />
      )}
      {/* em "completed" a mensagem diz que a atualização falhou e a versão antiga segue valendo */}
      {["failed", "completed"].includes(content.status) && content.status_message && (
        <p
          className={cn(
            "text-[11px]",
            content.status === "failed" ? "text-destructive" : "text-warning",
          )}
          role="alert"
        >
          {content.status_message}
        </p>
      )}
    </li>
  );
}

function AddContent({ baseId }: { baseId: string }) {
  const queryClient = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [mode, setMode] = useState<"url" | "text" | null>(null);
  const [url, setUrl] = useState("");
  const [refreshHours, setRefreshHours] = useState("");
  const [textName, setTextName] = useState("");
  const [text, setText] = useState("");
  const refresh = () =>
    void queryClient.invalidateQueries({ queryKey: ["knowledge-bases", baseId, "contents"] });

  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      // um por vez: a API processa cada arquivo numa thread, sem fila
      for (const file of files) await uploadFile(baseId, file);
      return files.length;
    },
    onSuccess: (sentCount) => {
      toast.success(sentCount === 1 ? "Arquivo enviado" : `${sentCount} arquivos enviados`);
      refresh();
    },
    onError: (error) => {
      toast.error(error.message);
      refresh();
    },
  });

  const addUrl = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/knowledge-bases/{base_id}/contents/url", {
        params: { path: { base_id: baseId } },
        body: { url, refresh_every_hours: refreshHours ? Number(refreshHours) : null },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao adicionar URL"));
    },
    onSuccess: () => {
      setUrl("");
      setRefreshHours("");
      setMode(null);
      refresh();
    },
  });

  const addText = useMutation({
    mutationFn: async () => {
      const result = await client.POST("/api/v1/knowledge-bases/{base_id}/contents/text", {
        params: { path: { base_id: baseId } },
        body: { name: textName, text },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao adicionar texto"));
    },
    onSuccess: () => {
      setTextName("");
      setText("");
      setMode(null);
      refresh();
    },
  });

  return (
    <div className="flex flex-col gap-3">
      <div
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          const files = Array.from(event.dataTransfer.files);
          if (files.length) upload.mutate(files);
        }}
        className={cn(
          "border-border flex flex-col items-center gap-2 rounded border border-dashed px-6 py-6 text-center transition-colors",
          dragging && "border-accent",
        )}
      >
        <Upload className="text-muted-foreground h-4 w-4" aria-hidden />
        <p className="text-muted-foreground text-[13px]">
          Arraste arquivos aqui (PDF, DOCX, Markdown, texto, CSV, JSON)
        </p>
        <div className="flex gap-2">
          <Button size="sm" onClick={() => fileRef.current?.click()} disabled={upload.isPending}>
            {upload.isPending ? "Enviando…" : "Escolher arquivos"}
          </Button>
          <Button size="sm" variant="muted" onClick={() => setMode(mode === "url" ? null : "url")}>
            Adicionar URL
          </Button>
          <Button
            size="sm"
            variant="muted"
            onClick={() => setMode(mode === "text" ? null : "text")}
          >
            Colar texto
          </Button>
        </div>
        <input
          ref={fileRef}
          type="file"
          multiple
          accept={ACCEPT}
          className="sr-only"
          aria-label="Arquivos para a base"
          onChange={(event) => {
            const files = Array.from(event.target.files ?? []);
            if (files.length) upload.mutate(files);
            event.target.value = "";
          }}
        />
      </div>

      {mode === "url" && (
        <form
          className="flex gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            addUrl.mutate();
          }}
        >
          <input
            type="url"
            required
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://empresa.com/politicas"
            aria-label="URL"
            className={inputCls}
          />
          <select
            aria-label="Reindexar a URL"
            value={refreshHours}
            onChange={(e) => setRefreshHours(e.target.value)}
            className={`${inputCls} w-auto`}
          >
            <option value="">Baixar uma vez</option>
            <option value="24">Reindexar todo dia</option>
            <option value="168">Reindexar toda semana</option>
          </select>
          <Button type="submit" variant="strong" disabled={addUrl.isPending}>
            Adicionar
          </Button>
        </form>
      )}
      {addUrl.isError && (
        <p className="text-destructive text-[13px]" role="alert">
          {addUrl.error.message}
        </p>
      )}

      {mode === "text" && (
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            addText.mutate();
          }}
        >
          <input
            required
            value={textName}
            onChange={(e) => setTextName(e.target.value)}
            placeholder="Nome do documento"
            aria-label="Nome do documento"
            className={inputCls}
          />
          <textarea
            required
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={6}
            aria-label="Texto"
            className={`${inputCls} resize-y`}
          />
          <div className="flex justify-end">
            <Button type="submit" variant="strong" disabled={addText.isPending}>
              Adicionar texto
            </Button>
          </div>
        </form>
      )}
      {addText.isError && (
        <p className="text-destructive text-[13px]" role="alert">
          {addText.error.message}
        </p>
      )}
    </div>
  );
}

function Documents({ baseId }: { baseId: string }) {
  const { data, isPending, isError } = useKnowledgeContents(baseId);
  return (
    <div className="flex flex-col gap-4">
      <AddContent baseId={baseId} />
      {isPending && <p className="text-muted-foreground text-[13px]">Carregando…</p>}
      {isError && (
        <p className="text-destructive text-[13px]" role="alert">
          Não foi possível carregar os documentos.
        </p>
      )}
      {data && data.length === 0 && (
        <p className="text-muted-foreground text-[13px]">Nenhum documento ainda.</p>
      )}
      {data && data.length > 0 && (
        <ul className="flex flex-col gap-1">
          {data.map((content) => (
            <ContentRow key={content.id} baseId={baseId} content={content} />
          ))}
        </ul>
      )}
    </div>
  );
}

function HitList({ hits }: { hits: SearchHit[] }) {
  if (hits.length === 0)
    return <p className="text-muted-foreground text-[13px]">Nada encontrado.</p>;
  return (
    <ol className="flex flex-col gap-2">
      {hits.map((hit, i) => (
        <li key={i} className="border-border bg-card flex flex-col gap-1 rounded border px-3 py-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-foreground text-[13px] font-medium">
              {hit.content_name ?? hit.source ?? "documento"}
            </span>
            {hit.score !== null && (
              <span className="text-muted-foreground text-[11px]">
                relevância {Math.round(hit.score * 100)}%
              </span>
            )}
          </div>
          <p className="text-muted-foreground text-[13px] whitespace-pre-line">{hit.text}</p>
        </li>
      ))}
    </ol>
  );
}

function ResultColumn({ title, result }: { title: string; result: SearchResult }) {
  return (
    <section aria-label={title} className="flex min-w-0 flex-col gap-2">
      <h3 className="text-foreground text-[13px] font-medium">{title}</h3>
      {result.hyde_tokens > 0 && (
        <p className="text-muted-foreground text-[11px]">
          HyDE: {result.hyde_tokens.toLocaleString("pt-BR")} tokens · buscou com &ldquo;
          {result.searched.length > 160 ? `${result.searched.slice(0, 160)}…` : result.searched}
          &rdquo;
        </p>
      )}
      {result.rerank_cost != null && (
        <p className="text-muted-foreground text-[11px]">
          Cross-encoder:{" "}
          {result.rerank_cost.toLocaleString("pt-BR", {
            style: "currency",
            currency: "USD",
            maximumFractionDigits: 4,
          })}{" "}
          nesta busca
        </p>
      )}
      {result.filters_dropped && (
        <p className="text-[11px] text-amber-600 dark:text-amber-400">
          Nenhum trecho com esse filtro: a busca saiu sem ele, como faria o agente.
        </p>
      )}
      <HitList hits={result.hits} />
    </section>
  );
}

// só faz sentido comparar com a busca simples quando a base tem algo além dela
function hasStrategy(base: KnowledgeBase): boolean {
  return (
    base.retrieval.reranker !== "none" ||
    base.retrieval.hyde ||
    base.retrieval.cross_encoder != null
  );
}

function TestSearch({ base }: { base: KnowledgeBase }) {
  const [query, setQuery] = useState("");
  const [compare, setCompare] = useState(hasStrategy(base));
  const [filterText, setFilterText] = useState("");
  const { fields: filters, problems: filterProblems } = parseFields(filterText);
  const filtersBody = Object.keys(filters).length ? filters : null;
  const search = useMutation({
    mutationFn: async (): Promise<SearchHit[]> => {
      const result = await client.POST("/api/v1/knowledge-bases/{base_id}/search", {
        params: { path: { base_id: base.id } },
        body: { query, max_results: 5, filters: filtersBody },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha na busca"));
      return result.data!;
    },
  });
  const comparison = useMutation({
    mutationFn: async (): Promise<SearchComparison> => {
      const result = await client.POST("/api/v1/knowledge-bases/{base_id}/search/compare", {
        params: { path: { base_id: base.id } },
        body: { query, max_results: 5, filters: filtersBody },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha na busca"));
      return result.data!;
    },
  });
  // com filtro, a comparação devolve se o filtro caiu; a busca simples só traz os trechos
  const viaCompare = compare || filtersBody !== null;
  const active = viaCompare ? comparison : search;

  return (
    <div className="flex flex-col gap-4">
      <p className="text-muted-foreground text-[13px]">
        Os trechos que o agente receberia para esta pergunta, sem rodar o agente.
      </p>
      <form
        className="flex gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (query.trim() && filterProblems.length === 0) active.mutate();
        }}
      >
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Quantos dias de férias tenho por ano?"
          aria-label="Pergunta"
          className={inputCls}
        />
        <Button type="submit" variant="strong" disabled={active.isPending || !query.trim()}>
          {active.isPending ? "Buscando…" : "Buscar"}
        </Button>
      </form>
      <label className="text-muted-foreground flex flex-col gap-1 text-[12px]">
        Filtros dos campos, como o agente passaria (opcional)
        <input
          value={filterText}
          onChange={(e) => setFilterText(e.target.value)}
          placeholder="produto=plano a, ano=2026"
          className={inputCls}
        />
      </label>
      {filterProblems.map((problem) => (
        <p key={problem} className="text-destructive text-[11px]">
          {problem}
        </p>
      ))}
      <label className="text-muted-foreground flex items-center gap-2 text-[12px]">
        <input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} />
        Comparar a estratégia da base com a busca simples
      </label>
      {active.isError && (
        <p className="text-destructive text-[13px]" role="alert">
          {active.error.message}
        </p>
      )}
      {!viaCompare && search.data && <HitList hits={search.data} />}
      {viaCompare && !compare && comparison.data && (
        <ResultColumn title="Resultado" result={comparison.data.with_strategy} />
      )}
      {compare && comparison.data && (
        <div className="grid gap-4 md:grid-cols-2">
          <ResultColumn title="Com a estratégia da base" result={comparison.data.with_strategy} />
          <ResultColumn title="Busca simples" result={comparison.data.without_strategy} />
        </div>
      )}
    </div>
  );
}

function Settings({ base }: { base: KnowledgeBase }) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const [name, setName] = useState(base.name);
  const [description, setDescription] = useState(base.description);
  const [chunkSize, setChunkSize] = useState(base.chunk_size);
  const [retrieval, setRetrieval] = useState<RetrievalSettings>({
    ...DEFAULT_RETRIEVAL,
    ...base.retrieval,
  });
  const savedChunking: ChunkingSettings = { ...DEFAULT_CHUNKING, ...base.chunking };
  const [chunking, setChunking] = useState<ChunkingSettings>(savedChunking);
  // vazio não avisa de conteúdo parado (ADR-0065)
  const [staleAfterDays, setStaleAfterDays] = useState(base.stale_after_days?.toString() ?? "");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const chunkingDirty =
    chunkSize !== base.chunk_size || JSON.stringify(chunking) !== JSON.stringify(savedChunking);
  const chunkingProblem = overlapProblem(chunkSize, chunking);

  const save = useMutation({
    mutationFn: async () => {
      const result = await client.PUT("/api/v1/knowledge-bases/{base_id}", {
        params: { path: { base_id: base.id } },
        body: {
          name,
          description,
          chunk_size: chunkSize,
          retrieval,
          chunking,
          stale_after_days: staleAfterDays ? Number(staleAfterDays) : null,
        },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao salvar"));
    },
    onSuccess: () => {
      toast.success("Base salva");
      void queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] });
    },
    onError: (e) => toast.error(e.message),
  });

  const remove = useMutation({
    mutationFn: async () => {
      const result = await client.DELETE("/api/v1/knowledge-bases/{base_id}", {
        params: { path: { base_id: base.id } },
      });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao remover a base"));
    },
    onSuccess: () => {
      toast.success(`${base.name} removida`);
      void queryClient.invalidateQueries({ queryKey: ["knowledge-bases"] });
      router.push("/conhecimento");
    },
  });

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      <FieldGroup>
        <Field>
          <FieldLabel htmlFor="kb-edit-name">Nome</FieldLabel>
          <input
            id="kb-edit-name"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            className={inputCls}
          />
        </Field>
        <Field>
          <FieldLabel htmlFor="kb-edit-description">Descrição</FieldLabel>
          <textarea
            id="kb-edit-description"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            rows={3}
            className={`${inputCls} resize-y`}
          />
          <FieldDescription>
            O agente lê a descrição para decidir quando buscar aqui.
          </FieldDescription>
        </Field>
        <fieldset className="border-border flex min-w-0 flex-col gap-3 rounded border px-4 pt-3 pb-4">
          <legend className="px-1 text-[13px] font-medium">Corte em trechos</legend>
          <Field>
            <FieldLabel htmlFor="kb-edit-chunk">Tamanho do trecho (caracteres)</FieldLabel>
            <input
              id="kb-edit-chunk"
              type="number"
              min={200}
              max={8000}
              step={100}
              value={chunkSize}
              onChange={(e) => setChunkSize(Number(e.target.value))}
              className={inputCls}
            />
          </Field>
          <ChunkingFields value={chunking} onChange={setChunking} chunkSize={chunkSize} />
          <FieldDescription>
            Vale para o que for enviado depois de salvar. Para aplicar ao que já está na base, salve
            e reprocesse.
          </FieldDescription>
          <ChunkPreviewPanel baseId={base.id} chunkSize={chunkSize} chunking={chunking} />
          <ReprocessBase baseId={base.id} dirty={chunkingDirty} />
        </fieldset>
        <Field>
          <RetrievalFields value={retrieval} onChange={setRetrieval} />
          <FieldDescription>
            Vale para todos os agentes que usam esta base, já na próxima busca. Compare na aba Busca
            de teste antes de salvar.
          </FieldDescription>
        </Field>
        <Field>
          <FieldLabel htmlFor="kb-edit-stale">
            Avisar de conteúdo parado há mais de (dias)
          </FieldLabel>
          <input
            id="kb-edit-stale"
            type="number"
            min={1}
            max={3650}
            value={staleAfterDays}
            onChange={(e) => setStaleAfterDays(e.target.value)}
            placeholder="não avisa"
            className={inputCls}
          />
          <FieldDescription>
            Conta desde a última vez que o documento entrou na base ou foi conferido na origem. O
            aviso sai nos destinos da página Alertas.
          </FieldDescription>
        </Field>
      </FieldGroup>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-[13px]">
        <div>
          <dt className="text-[var(--text-label)]">Busca do agente</dt>
          <dd className="text-foreground">
            <code>buscar_{base.slug}</code>
          </dd>
        </div>
        <div>
          <dt className="text-[var(--text-label)]">Embedder</dt>
          <dd className="text-foreground">
            {base.embedder_model} · {base.dimensions} dimensões
          </dd>
        </div>
        <div>
          <dt className="text-[var(--text-label)]">Consumo de embeddings</dt>
          <dd className="text-foreground">
            {base.embedding_tokens.toLocaleString("pt-BR")} tokens ·{" "}
            {base.embedding_cost === null || base.embedding_cost === undefined
              ? "—"
              : base.embedding_cost.toLocaleString("pt-BR", {
                  style: "currency",
                  currency: "USD",
                  maximumFractionDigits: 4,
                })}
          </dd>
        </div>
      </dl>
      <div className="border-border flex items-center justify-between gap-2 border-t pt-4">
        {confirmDelete ? (
          <div className="flex items-center gap-2">
            <span className="text-[13px] text-amber-600 dark:text-amber-400">
              Remove todos os documentos.
            </span>
            <Button
              variant="destructive"
              onClick={() => remove.mutate()}
              disabled={remove.isPending}
            >
              Confirmar remoção
            </Button>
            <Button variant="muted" onClick={() => setConfirmDelete(false)}>
              Manter
            </Button>
          </div>
        ) : (
          <Button variant="subtleDestructive" onClick={() => setConfirmDelete(true)}>
            Remover base
          </Button>
        )}
        <Button
          type="submit"
          variant="strong"
          disabled={save.isPending || chunkingProblem !== null}
        >
          {save.isPending ? "Salvando…" : "Salvar"}
        </Button>
      </div>
      {remove.isError && (
        <p className="text-destructive text-[13px]" role="alert">
          {remove.error.message}
        </p>
      )}
    </form>
  );
}

const BASE_TABS = ["documentos", "dependencias", "conectores", "busca", "lacunas", "config"].map(
  (id) => ({
    id,
  }),
);

export default function KnowledgeBasePage() {
  const [tab, setTab] = useWorkspaceTab(BASE_TABS, "documentos");
  const { id } = useParams<{ id: string }>();
  const { data: base, isPending, isError } = useKnowledgeBase(id);
  // a pergunta vem de conversa: só para quem cura a base
  const canCurate = useCan("knowledge_bases:write");

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-border bg-background sticky top-0 z-10 flex h-11 flex-none items-center gap-3 border-b px-6">
        <Link
          href="/conhecimento"
          aria-label="Voltar"
          className="text-muted-foreground hover:border-border hover:text-foreground rounded border border-transparent p-1 transition-colors"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
        </Link>
        <h1 className="text-foreground text-[13px] font-medium">{base?.name ?? "Base"}</h1>
        {base && <span className="text-muted-foreground text-[11px]">{base.embedder_model}</span>}
      </header>

      <main className="mx-auto w-full max-w-4xl px-6 pt-2 pb-6">
        {isPending && <p className="text-muted-foreground py-4 text-[13px]">Carregando…</p>}
        {isError && (
          <p className="text-destructive py-4 text-[13px]" role="alert">
            Não foi possível carregar a base.
          </p>
        )}
        {base && (
          <Tabs value={tab} onValueChange={setTab}>
            <TabsList className="overflow-x-auto">
              <TabsTrigger value="documentos">
                <FileText />
                Documentos
              </TabsTrigger>
              <TabsTrigger value="dependencias">
                <Network />
                Dependências
              </TabsTrigger>
              <TabsTrigger value="conectores">
                <FolderSync />
                Conectores
              </TabsTrigger>
              <TabsTrigger value="busca">
                <Search />
                Busca de teste
              </TabsTrigger>
              {canCurate && (
                <TabsTrigger value="lacunas">
                  <CircleHelp />
                  Sem resposta
                </TabsTrigger>
              )}
              <TabsTrigger value="config">
                <Settings2 />
                Configuração
              </TabsTrigger>
            </TabsList>
            <TabsContent value="documentos" className="pt-5">
              <Documents baseId={base.id} />
            </TabsContent>
            <TabsContent value="conectores" className="pt-5">
              <KnowledgeConnectors baseId={base.id} />
            </TabsContent>
            <TabsContent value="busca" className="pt-5">
              <TestSearch key={JSON.stringify(base.retrieval)} base={base} />
            </TabsContent>
            {canCurate && (
              <TabsContent value="lacunas" className="pt-5">
                <KnowledgeGaps baseId={base.id} />
              </TabsContent>
            )}
            <TabsContent value="config" className="pt-5">
              <Settings base={base} />
            </TabsContent>
            <TabsContent value="dependencias" className="pt-5">
              <DependenciesPanel id={base.id} resource="base" />
            </TabsContent>
          </Tabs>
        )}
      </main>
    </div>
  );
}
