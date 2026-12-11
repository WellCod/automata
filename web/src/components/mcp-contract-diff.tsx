import type { components } from "@/lib/api/schema.d.ts";

type Contract = components["schemas"]["McpToolInfo"];
type FieldChange = {
  path: string[];
  before: unknown;
  after: unknown;
};

function isObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function canonical(value: unknown) {
  return JSON.stringify(value, (_key, item: unknown) =>
    isObject(item)
      ? Object.fromEntries(
          Object.keys(item)
            .sort()
            .map((name) => [name, item[name]]),
        )
      : item,
  );
}

function collectChanges(before: unknown, after: unknown, path: string[], fields: FieldChange[]) {
  if (isObject(before) && isObject(after)) {
    for (const key of [...new Set([...Object.keys(before), ...Object.keys(after)])].sort()) {
      collectChanges(
        Object.hasOwn(before, key) ? before[key] : undefined,
        Object.hasOwn(after, key) ? after[key] : undefined,
        [...path, key],
        fields,
      );
    }
  } else if (canonical(before) !== canonical(after)) {
    fields.push({ path, before, after });
  }
}

const labels = {
  added: {
    text: "Adicionado",
    className: "bg-emerald-100 text-emerald-900 dark:bg-emerald-400/15 dark:text-emerald-200",
  },
  removed: {
    text: "Removido",
    className: "bg-rose-100 text-rose-900 dark:bg-rose-400/15 dark:text-rose-200",
  },
  changed: {
    text: "Alterado",
    className: "bg-amber-100 text-amber-900 dark:bg-amber-400/15 dark:text-amber-200",
  },
} as const;

export function McpContractDiff({
  approved,
  observed,
}: {
  approved: Contract | null;
  observed: Contract;
}) {
  const fields: FieldChange[] = [];
  collectChanges(
    approved?.description || undefined,
    observed.description || undefined,
    ["Descrição"],
    fields,
  );
  collectChanges(
    approved?.input_schema ?? {},
    observed.input_schema,
    ["Esquema de entrada"],
    fields,
  );

  return (
    <section aria-label="Mudanças no contrato" className="space-y-2">
      <h3 className="text-foreground text-xs font-medium">Mudanças no contrato</h3>
      {fields.length ? (
        <ul className="space-y-2">
          {fields.map(({ path, before, after }) => {
            const label =
              labels[before === undefined ? "added" : after === undefined ? "removed" : "changed"];
            const isDescription = path[0] === "Descrição";
            const values = [
              { name: "Antes", value: before },
              { name: "Depois", value: after },
            ];
            return (
              <li key={JSON.stringify(path)} className="border-border bg-card rounded border p-2">
                <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                  <span className={"rounded px-1.5 py-0.5 text-xs font-medium " + label.className}>
                    {label.text}
                  </span>
                  <code className="text-foreground text-xs break-all">{path.join(" › ")}</code>
                </div>
                <dl className="mt-2 grid gap-2 sm:grid-cols-2">
                  {values.map(
                    ({ name, value }) =>
                      value !== undefined && (
                        <div key={name} className="min-w-0 space-y-1">
                          <dt className="text-muted-foreground text-xs">{name}</dt>
                          <dd>
                            <pre className="text-foreground bg-background max-h-32 overflow-auto rounded p-2 text-xs wrap-anywhere whitespace-pre-wrap">
                              {isDescription ? String(value) : JSON.stringify(value, null, 2)}
                            </pre>
                          </dd>
                        </div>
                      ),
                  )}
                </dl>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="text-muted-foreground text-xs">
          A revisão mudou. Os campos exibidos são iguais após o mascaramento.
        </p>
      )}
    </section>
  );
}
