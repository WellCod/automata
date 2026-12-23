"use client";

import { Dialog } from "@base-ui/react/dialog";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import {
  Fragment,
  type RefObject,
  useEffect,
  useEffectEvent,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import { CompareRuns } from "@/components/compare-runs";
import { DependencyGroup } from "@/components/dependencies-panel";
import { RealToolsNotice } from "@/components/suite-tools";
import { ModelOption } from "@/components/model-option";
import { Button } from "@/components/ui/button";
import { Badge, type BadgeTone } from "@/components/ui/status-badge";
import client from "@/lib/api/client";
import { useEvalRun, useJudgeModels, useRetryEvalCase } from "@/lib/api/evals";
import type { components } from "@/lib/api/schema.d.ts";
import {
  CHECK_LABEL,
  checkExpectation,
  checkSummary,
  type EvalCase,
  type EvalResult,
  type EvalSettings,
  hasJudge,
  RESULT_LABEL,
  runActive,
} from "@/lib/eval-checks";
import { formatUsd, useInstance } from "@/lib/instance";
import type { ComparisonKind } from "@/lib/run-comparison";
import { readShortcutPlatform, type ShortcutPlatform } from "@/lib/shortcut-platform";
import { diffWithContext, diffWords, type DiffFragment } from "@/lib/text-diff";
import { cn } from "@/lib/utils";
import { versionChanges } from "@/lib/version-changes";

type Version = components["schemas"]["AgentConfigVersionDetail"];
type EvalRun = NonNullable<EvalSettings["draft_run"]>;
type SuiteAction = {
  cases?: EvalCase[];
  casesError: boolean;
  retryCases: () => void;
  starting: boolean;
  error?: string;
  start: (judgeModel: string | null) => void;
};

function displayValue(value: unknown) {
  if (value == null || value === "") return "Sem valor";
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

function Changes({ current, draft }: { current?: Version; draft: Version }) {
  if (!current) {
    return <p className="text-muted-foreground">Esta será a primeira versão em produção.</p>;
  }
  const changes = [
    ...(
      [
        ["Nome", current.name, draft.name],
        ["Descrição", current.description, draft.description],
      ] as const
    ).flatMap(([label, before, after]) => (before === after ? [] : [{ label, before, after }])),
    ...versionChanges(current.payload, draft.payload),
  ];
  if (changes.length === 0) {
    return (
      <p className="text-muted-foreground">A configuração versionada é igual à da versão ativa.</p>
    );
  }
  return (
    <ul className="border-border divide-border divide-y rounded-md border">
      {changes.map(({ label, before, after }) => (
        <li key={label}>
          <details>
            <summary className="hover:bg-muted focus-visible:ring-ring cursor-pointer px-3 py-2.5 font-medium focus-visible:ring-2 focus-visible:outline-none focus-visible:ring-inset">
              {label}
              {label === "Modelo" && (
                <span className="text-muted-foreground ml-2 font-normal wrap-anywhere">
                  {displayValue(before)} → {displayValue(after)}
                </span>
              )}
            </summary>
            <dl className="border-border grid gap-3 border-t p-3 sm:grid-cols-2">
              {[
                { title: "Versão ativa", value: before },
                { title: "Rascunho salvo", value: after },
              ].map(({ title, value }) => (
                <div key={title} className="min-w-0">
                  <dt className="text-label mb-1 text-xs font-semibold">{title}</dt>
                  <dd className="bg-background max-h-60 overflow-auto rounded-md p-2.5 text-xs leading-relaxed wrap-anywhere whitespace-pre-wrap">
                    {displayValue(value)}
                  </dd>
                </div>
              ))}
            </dl>
          </details>
        </li>
      ))}
    </ul>
  );
}

function TestSummary({
  suite,
  waiting,
  settings,
  run,
  noCases,
}: {
  suite: boolean;
  waiting: boolean;
  settings?: EvalSettings;
  run?: EvalRun | null;
  noCases: boolean;
}) {
  if (!suite) return <p className="text-muted-foreground">Suíte indisponível para este recurso.</p>;
  if (waiting) return <p className="text-muted-foreground">Carregando resultado dos testes…</p>;
  if (!settings)
    return <p className="text-muted-foreground">Não foi possível consultar a suíte.</p>;
  return (
    <div className="space-y-2">
      {run?.status === "completed" ? (
        <div className="flex flex-wrap gap-1.5">
          <Badge tone={run.passed > 0 ? "active" : "neutral"} className="text-xs">
            {run.passed} de {run.total} passaram
          </Badge>
          {run.failed > 0 && (
            <Badge tone="danger" className="text-xs">
              {run.failed} falharam
            </Badge>
          )}
          {run.not_evaluated > 0 && (
            <Badge tone="pending" className="text-xs">
              {run.not_evaluated} sem avaliação
            </Badge>
          )}
        </div>
      ) : (
        <p className="text-muted-foreground">
          {run?.status === "queued"
            ? "A suíte está na fila para este rascunho."
            : run && runActive(run)
              ? "A suíte está rodando no rascunho salvo…"
              : run?.status === "failed"
                ? "A última execução da suíte falhou."
                : noCases
                  ? "Nenhum caso de teste cadastrado."
                  : "A suíte ainda não rodou neste rascunho."}
        </p>
      )}
      {settings.require_passing_evals && !settings.can_publish && (
        <p className="text-destructive">
          Publicação bloqueada pela regra de testes{settings.reason ? " · " + settings.reason : "."}
        </p>
      )}
    </div>
  );
}

const RETEST_PREFERENCES_KEY = "automata-retest-view";
const CONTEXT_WORDS_KEY = "automata-retest-context-words";
const CONTEXT_WORD_OPTIONS = [3, 5, 10];

type RetestViewPreferences = {
  contextWords: number;
  showOnlyChanges: boolean;
  showContext: boolean;
};

type RetestPreferenceStep = {
  preferences: RetestViewPreferences;
  resultId: string;
  isReset: boolean;
};

type RetestPreferenceHistory = {
  current: RetestViewPreferences;
  past: RetestPreferenceStep[];
  future: RetestPreferenceStep[];
  notice?: { resultId: string; message: string };
};

type PreferenceAction = "undo" | "redo";

type ClearConfirmationControls = {
  trigger: HTMLButtonElement;
  cancel: HTMLButtonElement;
  confirm: HTMLButtonElement;
};

const DEFAULT_RETEST_PREFERENCES: RetestViewPreferences = {
  contextWords: 5,
  showOnlyChanges: false,
  showContext: false,
};

function readPreferenceSteps(value: unknown): RetestPreferenceStep[] {
  if (!Array.isArray(value)) return [];
  return value.filter(
    (step) =>
      typeof step?.resultId === "string" &&
      typeof step?.isReset === "boolean" &&
      CONTEXT_WORD_OPTIONS.includes(step?.preferences?.contextWords) &&
      typeof step.preferences.showOnlyChanges === "boolean" &&
      typeof step.preferences.showContext === "boolean",
  );
}

function readRetestHistory(): RetestPreferenceHistory {
  try {
    const { localStorage } = window;
    const saved: (Partial<RetestViewPreferences> & { past?: unknown; future?: unknown }) | null =
      JSON.parse(localStorage.getItem(RETEST_PREFERENCES_KEY) ?? "null");
    const contextWords = saved?.contextWords ?? Number(localStorage.getItem(CONTEXT_WORDS_KEY));
    return {
      current: {
        contextWords: CONTEXT_WORD_OPTIONS.includes(contextWords)
          ? contextWords
          : DEFAULT_RETEST_PREFERENCES.contextWords,
        showOnlyChanges: saved?.showOnlyChanges === true,
        showContext: saved?.showContext === true,
      },
      past: readPreferenceSteps(saved?.past),
      future: readPreferenceSteps(saved?.future),
    };
  } catch {
    return { current: DEFAULT_RETEST_PREFERENCES, past: [], future: [] };
  }
}

const POINTER_CLICK_MAX_MOVEMENT = 10;
const PREVIEW_SCROLL_KEYS = new Set(["PageUp", "PageDown", "Home", "End"]);

function isTouchOrPen(pointerType: unknown) {
  return pointerType === "touch" || pointerType === "pen";
}

function isPointerClick(event: MouseEvent) {
  return event.detail > 0 || ("pointerType" in event && isTouchOrPen(event.pointerType));
}

function DraftTestFailures({
  popupRef,
  scrollAreaRef,
  showKeyboardHint,
  showTouchHint,
  onClearConfirmationOpenChange,
  configId,
  runId,
  canRetry,
  retryDisabled,
}: {
  popupRef: RefObject<HTMLDivElement | null>;
  scrollAreaRef: RefObject<HTMLDivElement | null>;
  showKeyboardHint: boolean;
  showTouchHint: boolean;
  onClearConfirmationOpenChange: (open: boolean) => void;
  configId: string;
  runId: string;
  canRetry: boolean;
  retryDisabled: boolean;
}) {
  const detail = useEvalRun(configId, runId);
  const [history, setHistory] = useState(readRetestHistory);
  const [clearConfirmation, setClearConfirmation] = useState<
    ClearConfirmationControls & { resultId: string }
  >();
  const [shortcutPlatform] = useState(readShortcutPlatform);
  const canUndo = history.past.length > 0;
  const canRedo = history.future.length > 0;

  function saveHistory(next: RetestPreferenceHistory) {
    setHistory(next);
    try {
      window.localStorage.setItem(
        RETEST_PREFERENCES_KEY,
        JSON.stringify({ ...next.current, past: next.past, future: next.future }),
      );
    } catch {
      // A seleção continua valendo nesta prévia.
    }
  }

  function cancelClearConfirmation() {
    setClearConfirmation(undefined);
    clearConfirmation?.trigger.focus();
  }

  function clearPreferenceHistory(resultId: string) {
    setClearConfirmation(undefined);
    saveHistory({
      current: history.current,
      past: [],
      future: [],
      notice: { resultId, message: "Histórico limpo." },
    });
  }

  function changeViewPreferences(
    resultId: string,
    change: Partial<RetestViewPreferences>,
    isReset = false,
  ) {
    const current = { ...history.current, ...change };
    const notice = isReset ? { resultId, message: "Preferências padrão restauradas." } : undefined;
    if (
      current.showOnlyChanges === history.current.showOnlyChanges &&
      current.showContext === history.current.showContext &&
      current.contextWords === history.current.contextWords
    ) {
      if (notice) setHistory({ ...history, notice });
      return;
    }

    saveHistory({
      current,
      past: [...history.past, { preferences: history.current, resultId, isReset }],
      future: [],
      notice,
    });
  }

  function applyPreferenceHistory(
    action: PreferenceAction,
    target?: EventTarget | null,
    resultId?: string,
  ): boolean {
    const undo = action === "undo";
    const step = (undo ? history.past : history.future).at(-1);
    if (!step) return false;
    const previous = { ...step, preferences: history.current };
    const next = step.preferences;

    if (
      target instanceof HTMLElement &&
      ((target.matches("select") && (!next.showOnlyChanges || !next.showContext)) ||
        (target.matches('input[type="checkbox"]') && !next.showOnlyChanges) ||
        target.matches("button[data-preference-history-action]"))
    ) {
      popupRef.current?.focus({ preventScroll: true });
    }

    saveHistory({
      current: next,
      past: undo ? history.past.slice(0, -1) : [...history.past, previous],
      future: undo ? [...history.future, previous] : history.future.slice(0, -1),
      notice: {
        resultId:
          resultId ??
          (target instanceof HTMLElement
            ? target.closest<HTMLElement>("[data-retest-result]")?.dataset.retestResult
            : undefined) ??
          step.resultId,
        message: undo
          ? "Preferências anteriores recuperadas."
          : step.isReset
            ? "Preferências padrão restauradas."
            : "Alteração de visualização refeita.",
      },
    });
    return true;
  }

  const onPreviewShortcut = useEffectEvent((event: KeyboardEvent) => {
    if (
      event.key === "Escape" &&
      clearConfirmation &&
      !event.defaultPrevented &&
      !event.isComposing
    ) {
      event.preventDefault();
      event.stopPropagation();
      cancelClearConfirmation();
      return;
    }
    if (
      event.key === "Tab" &&
      clearConfirmation &&
      !event.defaultPrevented &&
      !event.isComposing &&
      !event.ctrlKey &&
      !event.altKey &&
      !event.metaKey
    ) {
      const { cancel, confirm } = clearConfirmation;
      if (cancel.isConnected && !cancel.closest("[hidden], details:not([open])")) {
        event.preventDefault();
        event.stopPropagation();
        if (event.target === cancel) confirm.focus();
        else if (event.target === confirm || !event.shiftKey) cancel.focus();
        else confirm.focus();
        return;
      }
    }
    if (
      clearConfirmation &&
      PREVIEW_SCROLL_KEYS.has(event.key) &&
      !event.defaultPrevented &&
      !event.isComposing &&
      !event.ctrlKey &&
      !event.altKey &&
      !event.metaKey &&
      !event.shiftKey
    ) {
      const scrollArea = scrollAreaRef.current;
      if (scrollArea) {
        event.preventDefault();
        if (event.key === "Home") {
          scrollArea.scrollTop = 0;
        } else if (event.key === "End") {
          scrollArea.scrollTop = Math.max(0, scrollArea.scrollHeight - scrollArea.clientHeight);
        } else {
          const direction = event.key === "PageDown" ? 1 : -1;
          scrollArea.scrollTop += direction * scrollArea.clientHeight;
        }
      }
      return;
    }
    const hasModifier =
      shortcutPlatform === "mac"
        ? event.metaKey && !event.ctrlKey
        : event.ctrlKey && !event.metaKey;
    if (event.defaultPrevented || event.isComposing || event.repeat || !hasModifier || event.altKey)
      return;

    const target = event.target;
    if (
      target instanceof HTMLElement &&
      (target.isContentEditable ||
        target.closest(
          'input:not([type="checkbox"]):not([type="radio"]), textarea, [role="textbox"], [contenteditable]:not([contenteditable="false"])',
        ))
    )
      return;

    const key = event.key.toLowerCase();
    const isWindowsRedo = shortcutPlatform === "windows" && key === "y" && !event.shiftKey;
    if (key !== "z" && !isWindowsRedo) return;
    const action = event.shiftKey || isWindowsRedo ? "redo" : "undo";
    if (applyPreferenceHistory(action, event.target)) event.preventDefault();
  });

  const onOutsideConfirmationClick = useEffectEvent(
    (event: MouseEvent, pointerStart?: EventTarget | null) => {
      const panel = clearConfirmation?.cancel.closest('[role="group"]');
      if (
        !panel?.isConnected ||
        panel.closest("[hidden], details:not([open])") ||
        !(event.target instanceof Node) ||
        panel.contains(event.target) ||
        (pointerStart instanceof Node && panel.contains(pointerStart)) ||
        event.button !== 0
      )
        return;
      event.preventDefault();
      event.stopPropagation();
      cancelClearConfirmation();
    },
  );

  const confirmationOpen = !!clearConfirmation;
  useEffect(() => {
    if (!confirmationOpen) return;
    onClearConfirmationOpenChange(true);
    let pointerGesture:
      | { id: number; x: number; y: number; target: EventTarget | null; dragged: boolean }
      | undefined;
    const onPointerDown = (event: PointerEvent) => {
      pointerGesture = undefined;
      if (event.button === 0) {
        pointerGesture = {
          id: event.pointerId,
          x: event.clientX,
          y: event.clientY,
          target: event.target,
          dragged: false,
        };
      }
    };
    const onPointerMoveOrUp = (event: PointerEvent) => {
      if (
        pointerGesture?.id === event.pointerId &&
        Math.hypot(event.clientX - pointerGesture.x, event.clientY - pointerGesture.y) >
          POINTER_CLICK_MAX_MOVEMENT
      ) {
        pointerGesture.dragged = true;
      }
    };
    const onPointerCancel = (event: PointerEvent) => {
      if (pointerGesture?.id === event.pointerId) pointerGesture.dragged = true;
    };
    const onClick = (event: MouseEvent) => {
      if (!isPointerClick(event)) return;
      const gesture = pointerGesture;
      pointerGesture = undefined;
      if (gesture?.dragged) {
        // Releasing a drag can still generate a click.
        event.preventDefault();
        event.stopPropagation();
        return;
      }
      onOutsideConfirmationClick(event, gesture?.target);
    };
    window.addEventListener("pointerdown", onPointerDown, true);
    window.addEventListener("pointermove", onPointerMoveOrUp, true);
    window.addEventListener("pointerup", onPointerMoveOrUp, true);
    window.addEventListener("pointercancel", onPointerCancel, true);
    window.addEventListener("click", onClick, true);
    return () => {
      window.removeEventListener("pointerdown", onPointerDown, true);
      window.removeEventListener("pointermove", onPointerMoveOrUp, true);
      window.removeEventListener("pointerup", onPointerMoveOrUp, true);
      window.removeEventListener("pointercancel", onPointerCancel, true);
      window.removeEventListener("click", onClick, true);
      onClearConfirmationOpenChange(false);
    };
  }, [confirmationOpen, onClearConfirmationOpenChange]);

  const hasPreviewShortcuts = canUndo || canRedo || confirmationOpen;
  useEffect(() => {
    const popup = popupRef.current;
    if (!popup || !hasPreviewShortcuts) return;
    const onKeyDown = (event: KeyboardEvent) => onPreviewShortcut(event);
    popup.addEventListener("keydown", onKeyDown);
    return () => popup.removeEventListener("keydown", onKeyDown);
  }, [hasPreviewShortcuts, popupRef]);

  if (detail.isError) {
    return (
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-destructive" role="alert">
          Não foi possível carregar os detalhes das falhas.
        </p>
        <Button variant="muted" size="xs" onClick={() => void detail.refetch()}>
          Tentar novamente
        </Button>
      </div>
    );
  }

  if (!detail.data || runActive(detail.data)) {
    return (
      <p className="text-muted-foreground" role="status">
        Carregando detalhes das falhas…
      </p>
    );
  }

  const failures = detail.data.results.filter(
    (result) => result.status === "failed" || result.status === "error",
  );
  if (failures.length === 0) {
    return <p className="text-muted-foreground">Nenhum detalhe de falha foi registrado.</p>;
  }

  return (
    <ul
      aria-label="Testes com falha"
      className="border-border divide-border divide-y rounded-md border"
    >
      {failures.map((result) => (
        <DraftTestFailure
          key={result.id}
          showKeyboardHint={showKeyboardHint}
          showTouchHint={showTouchHint}
          configId={configId}
          runId={runId}
          source={result}
          canRetry={canRetry}
          retryDisabled={retryDisabled}
          viewPreferences={history.current}
          onViewPreferencesChange={(change) => changeViewPreferences(result.id, change)}
          preferenceNotice={
            history.notice?.resultId === result.id ? history.notice.message : undefined
          }
          onRestoreDefaults={() =>
            changeViewPreferences(result.id, DEFAULT_RETEST_PREFERENCES, true)
          }
          canUndo={canUndo}
          canRedo={canRedo}
          confirmingClearHistory={clearConfirmation?.resultId === result.id}
          onOpenClearConfirmation={(controls) =>
            setClearConfirmation({ resultId: result.id, ...controls })
          }
          onCancelClearConfirmation={cancelClearConfirmation}
          onClearPreferenceHistory={() => clearPreferenceHistory(result.id)}
          onPreferenceHistoryAction={(action) =>
            applyPreferenceHistory(action, undefined, result.id)
          }
          shortcutPlatform={shortcutPlatform}
        />
      ))}
    </ul>
  );
}

const RESULT_TONE: Record<EvalResult["status"], BadgeTone> = {
  failed: "danger",
  error: "danger",
  passed: "active",
  not_evaluated: "neutral",
};

function DraftTestResponse({
  side,
  result,
  error,
  fragments,
  differencesOnly,
  contextWords,
}: {
  side: "original" | "retry";
  result?: EvalResult;
  error?: string | null;
  fragments?: DiffFragment[];
  differencesOnly: boolean;
  contextWords?: number;
}) {
  const isRetry = side === "retry";
  const Change = isRetry ? "ins" : "del";
  const output = result?.output;
  const paragraphs = differencesOnly
    ? contextWords
      ? diffWithContext(fragments ?? [], contextWords)
      : (fragments ?? []).filter(({ changed }) => changed).map((fragment) => [fragment])
    : output?.trim()
      ? [fragments ?? [{ text: output, changed: false }]]
      : [];
  const emptyMessage = differencesOnly
    ? isRetry
      ? "Nenhum trecho adicionado."
      : "Nenhum trecho removido."
    : output == null
      ? "Nenhuma resposta registrada."
      : "Resposta vazia.";
  const status = result?.status ?? "error";
  const observations = result?.checks.filter(
    (check) =>
      (check.passed === false && check.type !== "text") ||
      (isRetry && check.type === "tools" && check.passed === true),
  );
  return (
    <div className="min-w-0 space-y-1.5">
      <dt className="text-label flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold">
        {isRetry ? "Resposta do reteste" : "Resposta original"}
        <Badge tone={RESULT_TONE[status]}>{RESULT_LABEL[status]}</Badge>
      </dt>
      <dd className="bg-background space-y-2 rounded-md p-2.5 wrap-anywhere">
        {paragraphs.length > 0 ? (
          paragraphs.map((paragraph, paragraphIndex) => (
            <p key={paragraphIndex} className="whitespace-pre-wrap">
              {paragraph.map(({ text, changed }, index) =>
                changed ? (
                  <Change
                    key={index}
                    className={
                      isRetry
                        ? "rounded-sm bg-emerald-100 text-emerald-900 dark:bg-emerald-400/20 dark:text-emerald-200"
                        : "dark:bg-destructive/15 dark:text-destructive rounded-sm bg-red-100 text-red-800"
                    }
                  >
                    {differencesOnly && !text.trim() ? "Mudança de espaçamento" : text}
                  </Change>
                ) : differencesOnly ? (
                  <span key={index} className="text-muted-foreground">
                    {text}
                  </span>
                ) : (
                  <Fragment key={index}>{text}</Fragment>
                ),
              )}
            </p>
          ))
        ) : (
          <p className="text-muted-foreground">{emptyMessage}</p>
        )}
        {(error || result?.error) && (
          <p className="text-destructive whitespace-pre-wrap">{error || result?.error}</p>
        )}
        {observations?.map((check, index) => (
          <p key={index} className="text-muted-foreground whitespace-pre-wrap">
            {check.type === "tools"
              ? "Ferramentas chamadas: " + (result?.tools_called.join(", ") || "nenhuma")
              : checkSummary(check) || "Motivo não informado."}
          </p>
        ))}
      </dd>
    </div>
  );
}

function PreviewScrollKey({ label, fnEquivalent }: { label: string; fnEquivalent?: string }) {
  return (
    <span className="whitespace-nowrap">
      <kbd className="font-sans">{label}</kbd>
      {fnEquivalent && (
        <>
          {" "}
          (<kbd className="font-sans">{fnEquivalent}</kbd>)
        </>
      )}
    </span>
  );
}

function DraftTestFailure({
  configId,
  showKeyboardHint,
  showTouchHint,
  runId,
  source,
  canRetry,
  retryDisabled,
  viewPreferences,
  onViewPreferencesChange,
  preferenceNotice,
  onRestoreDefaults,
  canUndo,
  canRedo,
  confirmingClearHistory,
  onOpenClearConfirmation,
  onCancelClearConfirmation,
  onClearPreferenceHistory,
  onPreferenceHistoryAction,
  shortcutPlatform,
}: {
  configId: string;
  showKeyboardHint: boolean;
  showTouchHint: boolean;
  runId: string;
  source: EvalResult;
  canRetry: boolean;
  retryDisabled: boolean;
  viewPreferences: RetestViewPreferences;
  onViewPreferencesChange: (change: Partial<RetestViewPreferences>) => void;
  preferenceNotice?: string;
  onRestoreDefaults: () => void;
  canUndo: boolean;
  canRedo: boolean;
  confirmingClearHistory: boolean;
  onOpenClearConfirmation: (controls: ClearConfirmationControls) => void;
  onCancelClearConfirmation: () => void;
  onClearPreferenceHistory: () => void;
  onPreferenceHistoryAction: (action: PreferenceAction) => void;
  shortcutPlatform: ShortcutPlatform;
}) {
  const responseId = useId();
  const isMac = shortcutPlatform === "mac";
  const shortcutModifier = isMac ? "Meta" : "Control";
  const shortcutLabel = isMac ? "Cmd" : "Ctrl";
  const { contextWords, showOnlyChanges, showContext } = viewPreferences;
  const restoreButton = useRef<HTMLButtonElement>(null);
  const cancelClearButton = useRef<HTMLButtonElement>(null);
  const confirmClearButton = useRef<HTMLButtonElement>(null);
  const clearActions = useRef<HTMLDivElement>(null);
  const clearConfirmationId = useId();
  const [clearButtonsStacked, setClearButtonsStacked] = useState(false);
  const retry = useRetryEvalCase(configId, runId);
  const attempt = useEvalRun(configId, retry.data?.id ?? null);
  const completed = attempt.data?.status === "completed" ? attempt.data.results[0] : undefined;
  const [lastResult, setLastResult] = useState<EvalResult>();
  if (completed && completed !== lastResult) setLastResult(completed);
  const latest = completed ?? lastResult;
  const pending = retry.isPending || (!!retry.data && (!attempt.data || runActive(attempt.data)));
  const retryFailure =
    attempt.data?.status === "failed" ? attempt.data.error || "O reteste falhou." : null;
  const retryOutput = retryFailure ? null : latest?.output;
  const comparison = useMemo(() => {
    if (source.output == null || retryOutput == null || source.output === retryOutput)
      return undefined;
    return diffWords(source.output, retryOutput);
  }, [source.output, retryOutput]);
  const showClearConfirmation = confirmingClearHistory && !!comparison && (canUndo || canRedo);

  useEffect(() => {
    const cancel = cancelClearButton.current;
    const confirm = confirmClearButton.current;
    const actions = clearActions.current;
    if (!showClearConfirmation || !cancel || !confirm || !actions) return;

    cancel.focus();
    const measure = () => setClearButtonsStacked(cancel.offsetTop !== confirm.offsetTop);
    measure();

    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(actions);
    return () => observer.disconnect();
  }, [showClearConfirmation]);

  const differencesOnly = Boolean(comparison) && showOnlyChanges;
  const showRetry = Boolean(latest || retryFailure);
  const status = retryFailure ? "error" : (latest ?? source).status;
  const expected = latest && latest.status !== "passed" ? latest : source;
  const checks = expected.checks.filter((check) => check.passed !== true);

  return (
    <li data-retest-result={source.id}>
      <details className="group">
        <summary className="hover:bg-muted focus-visible:ring-ring cursor-pointer list-none px-3 py-2.5 focus-visible:ring-2 focus-visible:outline-none focus-visible:ring-inset [&::-webkit-details-marker]:hidden">
          <span className="flex items-start gap-2">
            <ChevronRight
              aria-hidden
              className="text-muted-foreground mt-0.5 size-4 shrink-0 group-open:rotate-90"
            />
            <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
              <span className="min-w-0 font-medium wrap-anywhere">{source.case_name}</span>
              <Badge tone={RESULT_TONE[status]}>
                {RESULT_LABEL[status]}
                {showRetry ? " no reteste" : ""}
              </Badge>
            </span>
          </span>
        </summary>
        <div className="border-border space-y-3 border-t p-3">
          <dl>
            <div className="min-w-0 space-y-1.5">
              <dt className="text-label font-semibold">Resultado esperado</dt>
              <dd className="bg-background rounded-md p-2.5">
                {checks.length > 0 ? (
                  <ul className="space-y-2">
                    {checks.map((check, index) => (
                      <li key={index} className="wrap-anywhere">
                        <span className="font-medium">
                          {CHECK_LABEL[check.type as keyof typeof CHECK_LABEL] ?? "Verificação"}
                        </span>
                        <p className="text-muted-foreground whitespace-pre-wrap">
                          {checkExpectation(check) || "Critério esperado não registrado."}
                        </p>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-muted-foreground">Critério esperado não registrado.</p>
                )}
              </dd>
            </div>
          </dl>
          {comparison && (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
              <Button
                variant="muted"
                type="button"
                aria-controls={responseId}
                onClick={() => onViewPreferencesChange({ showOnlyChanges: !showOnlyChanges })}
              >
                {differencesOnly ? "Mostrar texto completo" : "Mostrar só diferenças"}
              </Button>
              {differencesOnly && (
                <label className="text-foreground flex cursor-pointer items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    className="accent-accent-solid focus-visible:ring-ring size-4 rounded focus-visible:ring-2"
                    checked={showContext}
                    aria-controls={responseId}
                    onChange={(event) =>
                      onViewPreferencesChange({ showContext: event.target.checked })
                    }
                  />
                  Mostrar contexto
                </label>
              )}
              {differencesOnly && showContext && (
                <select
                  aria-label="Palavras de contexto antes e depois"
                  aria-controls={responseId}
                  className="border-border bg-input text-foreground focus-visible:ring-ring h-8 rounded-md border px-2 text-sm outline-none focus-visible:ring-2"
                  value={contextWords}
                  onChange={(event) =>
                    onViewPreferencesChange({ contextWords: Number(event.target.value) })
                  }
                >
                  {CONTEXT_WORD_OPTIONS.map((count) => (
                    <option key={count} value={count}>
                      {count} palavras
                    </option>
                  ))}
                </select>
              )}
              <Button
                variant="ghost"
                type="button"
                aria-controls={responseId}
                ref={restoreButton}
                onClick={onRestoreDefaults}
              >
                Restaurar preferências padrão
              </Button>
              <span
                role="status"
                className={cn("text-muted-foreground text-xs", !preferenceNotice && "sr-only")}
              >
                {preferenceNotice}
              </span>
              {(canUndo || canRedo) &&
                (["undo", "redo"] as const).map((action) => {
                  const redo = action === "redo";
                  const keys = redo ? "Shift+Z" : "Z";
                  const alternative = redo && shortcutPlatform === "windows";
                  return (
                    <Button
                      key={action}
                      data-preference-history-action={action}
                      variant="muted"
                      size="sm"
                      type="button"
                      aria-controls={responseId}
                      aria-keyshortcuts={
                        shortcutModifier + "+" + keys + (alternative ? " Control+Y" : "")
                      }
                      disabled={redo ? !canRedo : !canUndo}
                      onClick={() => {
                        onPreferenceHistoryAction(action);
                        restoreButton.current?.focus();
                      }}
                    >
                      {redo ? "Refazer" : "Desfazer"}
                      <kbd
                        aria-hidden="true"
                        className="text-muted-foreground font-sans text-xs"
                        hidden={!showKeyboardHint}
                      >
                        {shortcutLabel}+{keys}
                        {alternative && " / Ctrl+Y"}
                      </kbd>
                    </Button>
                  );
                })}
              {(canUndo || canRedo) && (
                <Button
                  variant="ghost"
                  size="sm"
                  type="button"
                  aria-expanded={confirmingClearHistory}
                  aria-controls={clearConfirmationId}
                  onClick={(event) => {
                    const cancel = cancelClearButton.current;
                    const confirm = confirmClearButton.current;
                    if (cancel && confirm)
                      onOpenClearConfirmation({ trigger: event.currentTarget, cancel, confirm });
                  }}
                >
                  Limpar histórico
                </Button>
              )}
            </div>
          )}
          {comparison && (canUndo || canRedo) && (
            <div
              id={clearConfirmationId}
              role="group"
              aria-labelledby={clearConfirmationId + "-message"}
              aria-describedby={
                (showKeyboardHint ? clearConfirmationId + "-keyboard-hint " : "") +
                clearConfirmationId +
                "-pointer-hint"
              }
              className="border-border bg-background space-y-2 rounded-md border p-3"
              hidden={!confirmingClearHistory}
              onKeyDown={(event) => {
                if (
                  event.defaultPrevented ||
                  event.altKey ||
                  event.ctrlKey ||
                  event.metaKey ||
                  event.shiftKey ||
                  (event.key !== "ArrowLeft" &&
                    event.key !== "ArrowRight" &&
                    !(
                      clearButtonsStacked &&
                      (event.key === "ArrowUp" || event.key === "ArrowDown")
                    ))
                )
                  return;
                event.preventDefault();
                const next =
                  event.target === cancelClearButton.current
                    ? confirmClearButton
                    : cancelClearButton;
                next.current?.focus();
              }}
            >
              <p id={clearConfirmationId + "-message"} className="text-foreground font-medium">
                Limpar o histórico de desfazer e refazer?
              </p>
              <p className="text-muted-foreground text-xs">
                As preferências atuais serão mantidas.
              </p>
              <div ref={clearActions} className="flex flex-wrap gap-2">
                <Button
                  ref={cancelClearButton}
                  variant="muted"
                  size="sm"
                  type="button"
                  aria-keyshortcuts="Escape"
                  onClick={onCancelClearConfirmation}
                >
                  Cancelar limpeza
                  <kbd
                    aria-hidden="true"
                    className="text-muted-foreground font-sans text-xs"
                    hidden={!showKeyboardHint}
                  >
                    Esc
                  </kbd>
                </Button>
                <Button
                  ref={confirmClearButton}
                  variant="subtleDestructive"
                  size="sm"
                  type="button"
                  aria-keyshortcuts="Enter"
                  onClick={() => {
                    onClearPreferenceHistory();
                    restoreButton.current?.focus();
                  }}
                >
                  Confirmar limpeza
                  <kbd
                    aria-hidden="true"
                    className="text-muted-foreground font-sans text-xs"
                    hidden={!showKeyboardHint}
                  >
                    Enter
                  </kbd>
                </Button>
              </div>
              <div
                id={clearConfirmationId + "-keyboard-hint"}
                className="text-muted-foreground space-y-1 text-xs"
                hidden={!showKeyboardHint}
              >
                <p>
                  Alterne o foco com <kbd className="font-sans">Tab</kbd>,{" "}
                  <kbd className="font-sans">Shift+Tab</kbd> ou as setas{" "}
                  <kbd className="font-sans">←</kbd> <kbd className="font-sans">→</kbd>
                  {clearButtonsStacked && (
                    <>
                      {" "}
                      <kbd className="font-sans">↑</kbd> <kbd className="font-sans">↓</kbd>
                    </>
                  )}
                  .
                </p>
                <p>
                  <span className="sm:hidden">Rolar · </span>
                  <span className="hidden sm:inline">Role a prévia com </span>
                  <PreviewScrollKey
                    label="Page Up"
                    fnEquivalent={isMac ? "Fn+↑" : undefined}
                  />{" "}
                  <span className={isMac ? "whitespace-nowrap sm:whitespace-normal" : undefined}>
                    ou{" "}
                    <PreviewScrollKey label="Page Down" fnEquivalent={isMac ? "Fn+↓" : undefined} />
                  </span>
                  .
                </p>
                <p>
                  <span className="sm:hidden">Início e fim · </span>
                  <span className="hidden sm:inline">Vá ao início com </span>
                  <PreviewScrollKey label="Home" fnEquivalent={isMac ? "Fn+←" : undefined} />
                  <span className="sm:hidden"> e </span>
                  <span className="hidden sm:inline"> e ao fim com </span>
                  <PreviewScrollKey label="End" fnEquivalent={isMac ? "Fn+→" : undefined} />.
                </p>
              </div>
              <p
                id={clearConfirmationId + "-pointer-hint"}
                className="text-muted-foreground text-xs"
              >
                {showTouchHint ? "Toque fora" : "Clique fora"} desta confirmação para cancelar a
                limpeza e manter a prévia aberta.
              </p>
            </div>
          )}
          <dl id={responseId} className={cn("grid gap-3", showRetry && "sm:grid-cols-2")}>
            <DraftTestResponse
              side="original"
              result={source}
              fragments={comparison?.before}
              differencesOnly={differencesOnly}
              contextWords={showContext ? contextWords : undefined}
            />
            {showRetry && (
              <DraftTestResponse
                side="retry"
                result={retryFailure ? undefined : latest}
                error={retryFailure}
                fragments={comparison?.after}
                differencesOnly={differencesOnly}
                contextWords={showContext ? contextWords : undefined}
              />
            )}
          </dl>
          {comparison === null && (
            <p className="text-muted-foreground text-xs">
              As respostas são longas demais para destacar as diferenças.
            </p>
          )}
        </div>
        {canRetry && source.case_id && (
          <div className="flex flex-wrap items-center gap-2 px-3 pb-3">
            <Button
              variant="accent"
              disabled={retryDisabled || pending}
              onClick={() => {
                if (source.case_id) retry.mutate(source.case_id);
              }}
            >
              Rodar só este teste
            </Button>
            {attempt.isError && pending && (
              <Button variant="muted" onClick={() => void attempt.refetch()}>
                Recarregar resultado
              </Button>
            )}
            <div role="status" className="text-muted-foreground">
              {retry.isPending
                ? "Iniciando teste…"
                : pending
                  ? attempt.isError
                    ? "Não foi possível consultar o reteste."
                    : attempt.data?.status === "running"
                      ? "Rodando teste…"
                      : "Teste na fila…"
                  : showRetry
                    ? "Reteste concluído · " + RESULT_LABEL[status]
                    : null}
            </div>
            {retry.error && (
              <p role="alert" className="text-destructive wrap-anywhere">
                {retry.error.message}
              </p>
            )}
          </div>
        )}
      </details>
    </li>
  );
}

function DraftSuiteControls({
  action,
  disabled,
  running,
}: {
  action: SuiteAction;
  disabled: boolean;
  running: boolean;
}) {
  const [judge, setJudge] = useState("");
  const needsJudge = action.cases ? hasJudge(action.cases) : false;
  const judgeModels = useJudgeModels(needsJudge);
  const locked = disabled || running || action.starting;

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-end gap-2">
        {needsJudge && (
          <label className="text-label flex min-w-0 flex-col gap-1 text-xs">
            Modelo do juiz
            <select
              value={judge}
              onChange={(event) => setJudge(event.target.value)}
              disabled={locked || judgeModels.isPending || judgeModels.isError}
              className="border-border bg-input text-foreground focus-visible:ring-ring h-8 max-w-full rounded-md border px-2 text-sm outline-none focus-visible:ring-2"
            >
              <option value="">
                {judgeModels.isPending ? "Carregando modelos…" : "Escolher modelo"}
              </option>
              {judgeModels.data?.map((id) => (
                <ModelOption key={id} id={id} current={judge} />
              ))}
            </select>
          </label>
        )}
        <Button
          variant="accent"
          disabled={
            locked || !action.cases?.length || (needsJudge && !judgeModels.data?.includes(judge))
          }
          onClick={() => action.start(needsJudge ? judge : null)}
        >
          {action.starting ? "Iniciando…" : running ? "Suíte em andamento" : "Rodar suíte"}
        </Button>
      </div>
      {action.casesError && (
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-destructive" role="alert">
            Não foi possível carregar os casos da suíte.
          </p>
          <Button variant="muted" size="xs" onClick={action.retryCases}>
            Tentar novamente
          </Button>
        </div>
      )}
      {needsJudge && (judgeModels.isError || judgeModels.data?.length === 0) && (
        <p className="text-destructive" role="alert">
          {judgeModels.isError
            ? "Não foi possível carregar os modelos do juiz."
            : "Nenhum modelo de juiz disponível."}
        </p>
      )}
      {action.error && (
        <p className="text-destructive" role="alert">
          {action.error}
        </p>
      )}
    </div>
  );
}

function CostEstimate({ draft, run }: { draft: Version; run?: EvalRun | null }) {
  const model = draft.payload.model_id;
  const { brl_per_usd } = useInstance();
  const prices = useQuery({
    queryKey: ["models:prices"],
    enabled: !!model,
    staleTime: 300_000,
    queryFn: async () => {
      const result = await client.GET("/api/v1/models/prices");
      if (!result.data) throw new Error("Falha ao consultar os preços");
      return result.data;
    },
  });
  if (!model) {
    return run?.status === "completed" && run.cost != null ? (
      <div className="space-y-1">
        <p className="font-medium">{formatUsd(run.cost, brl_per_usd)} na última suíte</p>
        {run.total > 0 && (
          <p className="text-muted-foreground">
            {formatUsd(run.cost / run.total, brl_per_usd, 6)} em média por caso de teste.
          </p>
        )}
        <p className="text-muted-foreground">
          A referência inclui os custos da suíte. Em produção, o custo depende das etapas
          executadas.
        </p>
      </div>
    ) : (
      <p className="text-muted-foreground">
        O custo depende das etapas executadas. Rode a suíte no rascunho para ver o custo registrado
        como referência.
      </p>
    );
  }
  if (prices.isPending)
    return <p className="text-muted-foreground">Consultando os preços do modelo…</p>;
  if (prices.isError)
    return <p className="text-muted-foreground">Não foi possível consultar os preços do modelo.</p>;

  const price = prices.data[model];
  if (!price || !Number.isFinite(price.input) || !Number.isFinite(price.output)) {
    return <p className="text-muted-foreground">Sem preço cadastrado para {model}.</p>;
  }
  const inputTokens = 1_000;
  const outputTokens = 300;
  const perCall = (inputTokens * price.input + outputTokens * price.output) / 1_000_000;
  return (
    <div className="space-y-2">
      <dl className="flex flex-wrap gap-x-8 gap-y-2">
        <div>
          <dt className="text-muted-foreground text-xs">Por chamada</dt>
          <dd className="mt-1 font-semibold tabular-nums">{formatUsd(perCall, brl_per_usd, 6)}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground text-xs">A cada 1.000 chamadas</dt>
          <dd className="mt-1 font-semibold tabular-nums">
            {formatUsd(perCall * 1_000, brl_per_usd, 2)}
          </dd>
        </div>
      </dl>
      <p className="text-muted-foreground text-xs leading-relaxed">
        Cenário de referência: 1.000 tokens de entrada e 300 de saída por chamada a {model}.
        {draft.payload.team
          ? " Inclui a chamada ao líder. Delegações e outras chamadas são cobradas à parte."
          : " Chamadas adicionais e buscas em bases podem aumentar o custo."}
      </p>
    </div>
  );
}

export function PublishPreview({
  configId,
  draft,
  current,
  impactConfigId,
  comparison,
  comparisonRunning,
  onComparisonRunningChange,
  onClearConfirmationOpenChange,
  suite,
  waiting,
  settings,
  caseCount,
  suiteAction,
  canaryOn,
  hasUnsavedChanges,
  stale,
  busy,
  error,
  onConfirm,
}: {
  configId: string;
  draft: Version;
  current?: Version;
  impactConfigId?: string;
  comparison?: { configId: string; kind: ComparisonKind };
  comparisonRunning: boolean;
  onComparisonRunningChange: (running: boolean) => void;
  onClearConfirmationOpenChange: (open: boolean) => void;
  suite: boolean;
  waiting: boolean;
  settings?: EvalSettings;
  caseCount?: number;
  suiteAction?: SuiteAction;
  canaryOn: boolean;
  hasUnsavedChanges: boolean;
  stale: boolean;
  busy: boolean;
  error?: string;
  onConfirm: (label: string) => void;
}) {
  const [label, setLabel] = useState("");
  const title = useRef<HTMLHeadingElement>(null);
  const popupRef = useRef<HTMLDivElement>(null);
  const scrollAreaRef = useRef<HTMLDivElement>(null);
  const [pointerMode, setPointerMode] = useState<"touch" | "mouse" | null>(null);
  const [keyboardInUse, setKeyboardInUse] = useState(false);
  const [touchPointer, setTouchPointer] = useState(false);
  const clickPointerMode = useRef<"touch" | "mouse" | null>(null);
  const [comparisonOpen, setComparisonOpen] = useState(false);
  const comparisonSectionId = useId();
  const run = settings?.draft_run;
  const blocked = Boolean(settings?.require_passing_evals && !settings.can_publish);
  const showTouchHint = pointerMode === "touch" || (pointerMode === null && touchPointer);

  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const pointer = window.matchMedia("(pointer: coarse)");
    const update = () => setTouchPointer(pointer.matches);
    update();
    pointer.addEventListener("change", update);
    return () => pointer.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    let clickTimer: number | undefined;
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        !event.isComposing &&
        (event.key === "Tab" ||
          event.key === "Escape" ||
          PREVIEW_SCROLL_KEYS.has(event.key) ||
          event.key.startsWith("Arrow") ||
          event.ctrlKey ||
          event.metaKey)
      ) {
        setKeyboardInUse(true);
      }
    };
    const onClick = (event: MouseEvent) => {
      const mode = clickPointerMode.current;
      clickPointerMode.current = null;
      if (mode && isPointerClick(event)) {
        // Let the click update controls before changing the shortcut labels.
        window.clearTimeout(clickTimer);
        clickTimer = window.setTimeout(() => {
          setPointerMode(mode);
          if (mode === "touch") setKeyboardInUse(false);
        });
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    // Record the completed click before the confirmation can intercept an outside click.
    window.addEventListener("click", onClick, true);
    return () => {
      window.clearTimeout(clickTimer);
      window.removeEventListener("keydown", onKeyDown, true);
      window.removeEventListener("click", onClick, true);
    };
  }, []);

  return (
    <Dialog.Portal>
      <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/55" />
      <Dialog.Viewport
        className="fixed inset-0 z-50 grid place-items-center overflow-y-auto p-3 sm:p-6"
        onPointerDownCapture={(event) => {
          const { pointerType } = event;
          if (isTouchOrPen(pointerType)) {
            clickPointerMode.current = "touch";
          } else {
            clickPointerMode.current = pointerType === "mouse" ? "mouse" : null;
          }
        }}
        onPointerCancelCapture={(event) => {
          clickPointerMode.current = null;
          if (isTouchOrPen(event.pointerType)) {
            setPointerMode("touch");
            setKeyboardInUse(false);
          }
        }}
      >
        <Dialog.Popup
          ref={popupRef}
          tabIndex={-1}
          initialFocus={title}
          onPointerMoveCapture={(event) => {
            if (showTouchHint && event.pointerType === "mouse" && !event.buttons) {
              setPointerMode("mouse");
            }
          }}
          className={cn(
            "border-border bg-card text-foreground flex max-h-[calc(100dvh-1.5rem)] w-full min-w-0 flex-col overflow-hidden rounded-lg border text-sm outline-none sm:max-h-[calc(100dvh-3rem)]",
            comparisonOpen ? "max-w-5xl" : "max-w-2xl",
          )}
        >
          <header className="border-border border-b px-4 py-4 sm:px-6">
            <Dialog.Title ref={title} tabIndex={-1} className="text-lg font-semibold outline-none">
              Prévia de publicação
            </Dialog.Title>
            <Dialog.Description className="text-muted-foreground mt-1">
              Rascunho v{draft.version_number}
              {current ? " · Versão ativa v" + current.version_number : ""}
            </Dialog.Description>
          </header>
          <div
            ref={scrollAreaRef}
            className="min-h-0 space-y-5 overflow-y-auto overscroll-contain px-4 py-5 sm:px-6"
          >
            <section className="space-y-3">
              <h3 className="font-semibold">Mudanças do rascunho</h3>
              <Changes current={current} draft={draft} />
            </section>
            {impactConfigId && <PublicationImpact configId={impactConfigId} />}
            <section className="border-border space-y-2 border-t pt-4">
              <h3 className="font-semibold">Testes do rascunho</h3>
              <div role="status">
                <TestSummary
                  suite={suite}
                  waiting={waiting}
                  settings={settings}
                  run={run}
                  noCases={caseCount === 0}
                />
              </div>
              {suiteAction && (
                <DraftSuiteControls
                  action={suiteAction}
                  disabled={busy || stale || waiting}
                  running={runActive(run ?? undefined)}
                />
              )}
              {suiteAction && !runActive(run ?? undefined) && (
                <RealToolsNotice configId={configId} target="draft" />
              )}
              {run?.content_expired_at && (
                <p className="text-muted-foreground text-xs">
                  Os detalhes expiraram. Rode a suíte novamente para ver as respostas.
                </p>
              )}
              {run?.status === "completed" && run.failed > 0 && !run.content_expired_at && (
                <DraftTestFailures
                  popupRef={popupRef}
                  scrollAreaRef={scrollAreaRef}
                  showKeyboardHint={!showTouchHint || keyboardInUse}
                  showTouchHint={showTouchHint}
                  onClearConfirmationOpenChange={onClearConfirmationOpenChange}
                  configId={configId}
                  runId={run.id}
                  canRetry={!!suiteAction}
                  retryDisabled={busy || stale || !!suiteAction?.starting}
                />
              )}
              {run?.status === "failed" && run.error && (
                <p className="text-muted-foreground wrap-anywhere whitespace-pre-wrap">
                  {run.error}
                </p>
              )}
            </section>
            {comparison && current && (
              <section className="border-border space-y-3 border-t pt-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-semibold">Comparação de versões</h3>
                  <Button
                    variant="muted"
                    aria-expanded={comparisonOpen}
                    aria-controls={comparisonSectionId}
                    disabled={comparisonRunning || busy}
                    onClick={() => setComparisonOpen(!comparisonOpen)}
                  >
                    {comparisonOpen ? "Recolher comparação" : "Comparar versões"}
                  </Button>
                </div>
                <div id={comparisonSectionId} hidden={!comparisonOpen}>
                  <CompareRuns
                    inline
                    configId={comparison.configId}
                    kind={comparison.kind}
                    versions={{ current, draft }}
                    disabled={busy || stale}
                    onRunningChange={onComparisonRunningChange}
                  />
                </div>
              </section>
            )}
            <section className="border-border space-y-2 border-t pt-4">
              <h3 className="font-semibold">
                {draft.payload.model_id ? "Estimativa de custo" : "Referência de custo"}
              </h3>
              <CostEstimate draft={draft} run={run} />
            </section>
            {(canaryOn || hasUnsavedChanges) && (
              <div className="space-y-1 text-amber-700 dark:text-amber-300">
                {canaryOn && <p>A publicação encerra o canário em andamento.</p>}
                {hasUnsavedChanges && (
                  <p>Há alterações não salvas. A publicação usa o rascunho salvo.</p>
                )}
              </div>
            )}
          </div>
          <footer className="border-border space-y-2 border-t px-4 py-3 sm:px-6">
            <label className="flex flex-col gap-1 text-xs">
              Nota da versão (opcional)
              <input
                value={label}
                maxLength={255}
                disabled={busy}
                onChange={(event) => setLabel(event.target.value)}
                placeholder="O que mudou e por quê"
                className="border-border bg-input text-foreground placeholder:text-muted-foreground focus-visible:ring-ring h-9 w-full rounded-md border px-3 text-sm outline-none focus-visible:ring-2"
              />
            </label>
            {(stale || error) && (
              <p role="alert" className="text-destructive">
                {error ?? "O rascunho ou a versão ativa mudou. Abra a prévia novamente."}
              </p>
            )}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-muted-foreground text-xs">
                A publicação ativa uma nova versão em produção.
              </p>
              <div className="ml-auto flex flex-wrap gap-2">
                <Dialog.Close
                  render={
                    <Button
                      variant="muted"
                      disabled={busy || comparisonRunning || suiteAction?.starting}
                    />
                  }
                >
                  Cancelar
                </Dialog.Close>
                <Button
                  variant="strong"
                  disabled={
                    busy ||
                    waiting ||
                    blocked ||
                    stale ||
                    comparisonRunning ||
                    suiteAction?.starting
                  }
                  onClick={() => onConfirm(label.trim())}
                >
                  {busy ? "Publicando…" : "Confirmar publicação"}
                </Button>
              </div>
            </div>
          </footer>
        </Dialog.Popup>
      </Dialog.Viewport>
    </Dialog.Portal>
  );
}

function PublicationImpact({ configId }: { configId: string }) {
  const query = useQuery({
    queryKey: ["publication-impact", configId],
    staleTime: 0,
    queryFn: async ({ signal }) => {
      const { data } = await client.GET("/api/v1/configs/{config_id}/publication-impact", {
        params: { path: { config_id: configId } },
        signal,
      });
      if (!data) throw new Error("Falha ao consultar o impacto.");
      return data;
    },
  });
  const impact = query.data;
  const hasImpact = impact && (impact.teams.length > 0 || impact.workflows.length > 0);

  return (
    <section aria-label="Impacto da publicação" className="border-border space-y-2 border-t pt-4">
      <h3 className="font-semibold">Impacto da publicação</h3>
      {query.isPending && (
        <p role="status" className="text-muted-foreground">
          Consultando dependências em produção…
        </p>
      )}
      {query.isError ? (
        <div className="flex flex-wrap items-center gap-2">
          <p role="alert" className="text-destructive">
            Não foi possível consultar o impacto.
          </p>
          <Button
            size="xs"
            variant="muted"
            onClick={() => void query.refetch()}
            disabled={query.isFetching}
          >
            Tentar novamente
          </Button>
        </div>
      ) : hasImpact ? (
        <>
          <p className="text-muted-foreground">Os vínculos abaixo passam a usar a nova versão.</p>
          {impact.teams.length > 0 && (
            <DependencyGroup title="Times afetados" path="/times" items={impact.teams} newTab />
          )}
          {impact.workflows.length > 0 && (
            <DependencyGroup
              title="Workflows afetados"
              path="/workflows"
              items={impact.workflows}
              newTab
            />
          )}
        </>
      ) : impact ? (
        <p className="text-muted-foreground">
          Nenhum time ou workflow em produção passa a usar a nova versão.
        </p>
      ) : null}
    </section>
  );
}
