"use client";

import { useSyncExternalStore } from "react";

const CHANGE = "automata-workspace-url";

function subscribe(onChange: () => void) {
  window.addEventListener("popstate", onChange);
  window.addEventListener(CHANGE, onChange);
  return () => {
    window.removeEventListener("popstate", onChange);
    window.removeEventListener(CHANGE, onChange);
  };
}

export function useWorkspaceParam(name: string) {
  return useSyncExternalStore(
    subscribe,
    () => new URLSearchParams(window.location.search).get(name),
    () => null,
  );
}

export function setWorkspaceParam(name: string, value: string | null) {
  const url = new URL(window.location.href);
  if (url.searchParams.get(name) === value) return;
  if (value === null) url.searchParams.delete(name);
  else url.searchParams.set(name, value);
  window.history.pushState(null, "", url);
  window.dispatchEvent(new Event(CHANGE));
}

export function useWorkspaceTab<T extends string>(
  tabs: readonly { id: T }[],
  fallback: T,
): [T, (tab: string) => void] {
  const value = useWorkspaceParam("aba");
  return [
    tabs.find((tab) => tab.id === value)?.id ?? fallback,
    (next) => {
      if (tabs.some((tab) => tab.id === next)) {
        setWorkspaceParam("aba", next === fallback ? null : next);
      }
    },
  ];
}

export function resourceLink(kind: string, id: string) {
  const route = kind === "workflow" ? "/workflows" : kind === "team" ? "/times" : "/agents";
  return route + "/" + encodeURIComponent(id);
}
