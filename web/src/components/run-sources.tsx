import type { components } from "@/lib/api/schema.d.ts";

type RunSourceEntry = components["schemas"]["RunSourceEntry"];

const STATE_LABEL: Record<RunSourceEntry["state"], string | null> = {
  current: null,
  changed: "mudou depois",
  removed: "saiu da base",
};

/** Documentos que embasaram a resposta e a versão deles naquele momento (ADR-0054). */
export function RunSources({ sources }: { sources: RunSourceEntry[] }) {
  if (sources.length === 0) return null;
  return (
    <div className="text-muted-foreground text-xs">
      <p className="font-medium">Documentos usados</p>
      <ul className="mt-0.5 flex flex-col gap-0.5">
        {sources.map((source) => (
          <li key={source.content_name + source.content_hash}>
            <span className="text-foreground">{source.content_name}</span> · {source.base_name} ·
            versão <code title={source.content_hash}>{source.content_hash.slice(0, 8)}</code>
            {STATE_LABEL[source.state] && <> · {STATE_LABEL[source.state]}</>}
          </li>
        ))}
      </ul>
    </div>
  );
}
