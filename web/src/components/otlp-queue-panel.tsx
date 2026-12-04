"use client";

import { type FormEvent, type KeyboardEvent, useId, useState, useSyncExternalStore } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import client from "@/lib/api/client";
import { numberLabel } from "@/lib/analytics-format";
import { readShortcutPlatform } from "@/lib/shortcut-platform";

const time = new Intl.DateTimeFormat("pt-BR", {
  dateStyle: "short",
  timeStyle: "short",
  timeZone: "UTC",
});

const relativeTime = new Intl.RelativeTimeFormat("pt-BR");
const hourMs = 60 * 60 * 1000;
const defaultWarningHours = 24;
const warningHoursKey = "automata-otlp-isolated-warning-hours";
const warningHoursEvent = "automata-otlp-warning-hours-change";

function isWarningHours(value: number) {
  return Number.isSafeInteger(value) && value > 0;
}

function readWarningHours() {
  try {
    const hours = Number(localStorage.getItem(warningHoursKey));
    if (isWarningHours(hours)) return hours;
  } catch {
    // A preferência pode estar indisponível neste navegador.
  }
  return defaultWarningHours;
}

function subscribeWarningHours(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(warningHoursEvent, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(warningHoursEvent, onChange);
  };
}

const labels = {
  disabled: "Exportação desligada",
  misconfigured: "Configuração incompleta",
  idle: "Fila ativa sem pendências",
  pending: "Envios pendentes",
} as const;

function dateTime(value?: string | null) {
  return value ? time.format(new Date(value)) + " UTC" : "—";
}

function waitingTime(iso: string, now: number): string {
  const minutes = Math.floor((now - Date.parse(iso)) / 60_000);
  if (minutes < 1) return "há menos de 1 minuto";
  if (minutes < 60) return relativeTime.format(-minutes, "minute");
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return relativeTime.format(-hours, "hour");
  return relativeTime.format(-Math.floor(hours / 24), "day");
}

export function OtlpQueuePanel() {
  const queue = useQuery({
    queryKey: ["operations", "otlp-queue"],
    refetchInterval: 30_000,
    queryFn: async ({ signal }) => {
      const result = await client.GET("/api/v1/operations/otlp-queue", { signal });
      if (!result.data) throw new Error("Não foi possível consultar a fila OTLP.");
      return result.data;
    },
  });
  const warningHours = useSyncExternalStore(
    subscribeWarningHours,
    readWarningHours,
    () => defaultWarningHours,
  );
  const hoursId = useId();
  const [platform] = useState(readShortcutPlatform);
  const isMac = platform === "mac";
  const shortcutKey = isMac ? "Meta" : "Control";
  const shortcutLabel = isMac ? "Cmd" : "Ctrl";
  const [preferenceError, setPreferenceError] = useState("");
  const [restoreAction, setRestoreAction] = useState<{
    previousHours: number;
    undone: boolean;
  } | null>(null);
  const showRestoreConfirmation =
    restoreAction !== null && !restoreAction.undone && warningHours === defaultWarningHours;
  const showUndo = showRestoreConfirmation && restoreAction.previousHours !== defaultWarningHours;
  const showRedo = restoreAction?.undone && warningHours === restoreAction.previousHours;
  const limitLabel = warningHours === 1 ? "1 hora" : numberLabel(warningHours) + " horas";

  function persistWarningHours(hours: number) {
    try {
      if (hours === defaultWarningHours) {
        localStorage.removeItem(warningHoursKey);
      } else {
        localStorage.setItem(warningHoursKey, String(hours));
      }
      setPreferenceError("");
      window.dispatchEvent(new Event(warningHoursEvent));
      return true;
    } catch {
      setPreferenceError("Não foi possível salvar o limite neste navegador.");
      return false;
    }
  }

  function saveWarningHours(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setRestoreAction(null);
    const hours = Number(new FormData(event.currentTarget).get("hours"));
    if (!isWarningHours(hours)) {
      setPreferenceError("Informe um número inteiro de horas, a partir de 1.");
      return;
    }
    persistWarningHours(hours);
  }

  function toggleWarningRestore() {
    if (!restoreAction) return;

    const hours = restoreAction.undone ? defaultWarningHours : restoreAction.previousHours;
    if (persistWarningHours(hours)) {
      setRestoreAction({ ...restoreAction, undone: !restoreAction.undone });
    }
  }

  function handleRestoreShortcut(event: KeyboardEvent<HTMLDetailsElement>) {
    const hasModifier = isMac ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
    if (
      event.defaultPrevented ||
      !event.currentTarget.open ||
      event.repeat ||
      event.nativeEvent.isComposing ||
      !hasModifier ||
      event.altKey ||
      event.key.toLowerCase() !== "z"
    )
      return;

    const target = event.target;
    if (
      target instanceof HTMLElement &&
      (target.isContentEditable || target.closest("input, textarea, select"))
    ) {
      return;
    }

    if (!(event.shiftKey ? showRedo : showUndo)) return;
    event.preventDefault();
    toggleWarningRestore();
  }

  const data = queue.data;
  const isolated = data?.isolated_batches ?? 0;
  const oldestIsolated = data?.oldest_isolated_at;
  const showIsolatedWarning =
    isolated > 0 &&
    oldestIsolated &&
    queue.dataUpdatedAt - Date.parse(oldestIsolated) > warningHours * hourMs;
  const items = data && [
    ["Lotes pendentes", numberLabel(data.pending_batches ?? 0)],
    ["Lotes isolados", numberLabel(isolated)],
    ["Pendente mais antigo", dateTime(data.oldest_pending_at)],
    ["Último aceite", dateTime(data.last_delivery_at)],
    ["Spans aceitos", numberLabel(data.accepted_spans ?? 0)],
    ["Spans rejeitados", numberLabel(data.rejected_spans ?? 0)],
    ["Lotes parciais", numberLabel(data.partial_batches ?? 0)],
    ["Lotes descartados", numberLabel(data.discarded_batches ?? 0)],
  ];

  return (
    <section
      aria-labelledby="otlp-queue"
      className="border-border bg-card text-foreground space-y-3 rounded-md border p-3 sm:p-4"
    >
      <h2 id="otlp-queue" className="text-base font-semibold">
        Saúde da fila OTLP
      </h2>
      {queue.isPending ? (
        <p role="status" className="text-muted-foreground text-sm">
          Consultando a fila…
        </p>
      ) : queue.isError ? (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <p role="alert" className="text-muted-foreground">
            {queue.error.message}
          </p>
          <Button size="xs" onClick={() => void queue.refetch()}>
            Tentar novamente
          </Button>
        </div>
      ) : data ? (
        <>
          <p className="text-muted-foreground text-sm">{labels[data.status]}</p>
          {(data.status === "pending" || data.status === "idle") && items && (
            <>
              {isolated > 0 && (
                <p className="text-muted-foreground text-sm">
                  Os lotes isolados pertencem a outras configurações OTLP.
                  {oldestIsolated && (
                    <>
                      {" "}
                      O mais antigo espera{" "}
                      <time
                        className="text-foreground font-medium tabular-nums"
                        dateTime={oldestIsolated}
                        title={dateTime(oldestIsolated)}
                      >
                        {waitingTime(oldestIsolated, queue.dataUpdatedAt)}
                      </time>
                      .
                    </>
                  )}
                </p>
              )}
              {showIsolatedWarning && (
                <p
                  role="status"
                  className="bg-warning-surface text-warning w-fit rounded px-2 py-1 text-xs"
                >
                  O lote isolado mais antigo espera há mais de {limitLabel}.
                </p>
              )}
              <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3 lg:grid-cols-4">
                {items.map(([label, value]) => (
                  <div className="min-w-0" key={label}>
                    <dt className="text-muted-foreground text-xs">{label}</dt>
                    <dd className="mt-0.5 text-sm font-medium tabular-nums">{value}</dd>
                  </div>
                ))}
              </dl>
              <details
                className="border-border border-t pt-2 text-sm"
                onKeyDown={handleRestoreShortcut}
              >
                <summary className="text-muted-foreground hover:text-foreground focus-visible:ring-ring w-fit cursor-pointer rounded-sm py-1 focus-visible:ring-2 focus-visible:outline-none">
                  Limite do aviso · {limitLabel}
                </summary>
                <form onSubmit={saveWarningHours} className="mt-2 space-y-2">
                  <label htmlFor={hoursId} className="block text-xs font-medium">
                    Limite em horas
                  </label>
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      id={hoursId}
                      key={warningHours}
                      name="hours"
                      type="number"
                      min={1}
                      step={1}
                      required
                      defaultValue={warningHours}
                      onChange={() => {
                        setPreferenceError("");
                        setRestoreAction(null);
                      }}
                      className="border-border bg-input text-foreground focus-visible:ring-ring h-8 w-28 rounded-md border px-2 text-sm tabular-nums focus-visible:ring-2 focus-visible:outline-none"
                    />
                    <Button size="sm" type="submit">
                      Salvar limite
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      type="button"
                      onClick={(event) => {
                        if (persistWarningHours(defaultWarningHours)) {
                          setRestoreAction((previous) => ({
                            previousHours:
                              warningHours === defaultWarningHours && previous && !previous.undone
                                ? previous.previousHours
                                : warningHours,
                            undone: false,
                          }));
                          event.currentTarget.form?.reset();
                        }
                      }}
                    >
                      Restaurar {defaultWarningHours} horas
                    </Button>
                  </div>
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <p role="status" className="text-muted-foreground text-xs">
                      {showRestoreConfirmation
                        ? "Limite restaurado para " + limitLabel + "."
                        : showRedo
                          ? "Limite voltou para " + limitLabel + "."
                          : "Salvo neste navegador."}
                    </p>
                    {(showUndo || showRedo) && (
                      <Button
                        size="xs"
                        variant="default"
                        type="button"
                        aria-keyshortcuts={shortcutKey + (showRedo ? "+Shift+Z" : "+Z")}
                        onClick={toggleWarningRestore}
                      >
                        {showRedo ? "Refazer" : "Desfazer"}
                        <kbd
                          aria-hidden="true"
                          className="text-muted-foreground font-sans text-[10px]"
                        >
                          {shortcutLabel + (showRedo ? "+Shift+Z" : "+Z")}
                        </kbd>
                      </Button>
                    )}
                  </div>
                  {preferenceError && (
                    <p role="alert" className="text-destructive text-xs">
                      {preferenceError}
                    </p>
                  )}
                </form>
              </details>
            </>
          )}
        </>
      ) : null}
    </section>
  );
}
