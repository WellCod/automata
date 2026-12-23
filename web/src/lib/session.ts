"use client";

import { useSyncExternalStore } from "react";

// Sessão vencida no meio do uso. Quem recebe 401 espera aqui, o diálogo de login abre por cima
// da tela (components/session-dialog.tsx) e a chamada é refeita depois da entrada: a tela não vê
// erro nenhum e o texto em edição continua no lugar.

let expired = false;
// entre o "Sair" e a tela de login os 401 são esperados: não abrem o diálogo
let signingOut = false;
const dialogListeners = new Set<() => void>();
const waitingRequests = new Set<(restored: boolean) => void>();

function setExpired(next: boolean) {
  if (expired === next) return;
  expired = next;
  dialogListeners.forEach((notify) => notify());
}

function releaseWaitingRequests(restored: boolean) {
  waitingRequests.forEach((release) => release(restored));
  waitingRequests.clear();
}

function subscribe(listener: () => void) {
  signingOut = false;
  dialogListeners.add(listener);
  return () => {
    dialogListeners.delete(listener);
    if (dialogListeners.size > 0) return;
    // sem diálogo na tela ninguém renova a sessão: as chamadas seguem com o 401
    expired = false;
    releaseWaitingRequests(false);
  };
}

export function useSessionExpired(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => expired,
    () => false,
  );
}

/** Leitura avulsa, sem contar como diálogo na tela (é o que `useSessionExpired` faz). */
export function isSessionExpired(): boolean {
  return expired;
}

export function reportSessionExpired() {
  if (dialogListeners.size > 0 && !signingOut) setExpired(true);
}

/** A mesma pessoa entrou de novo: refaz as chamadas que esperavam e fecha o diálogo. */
export function reportSessionRestored() {
  releaseWaitingRequests(true);
  setExpired(false);
}

export function reportSigningOut() {
  signingOut = true;
}

/** Espera a sessão voltar. `false` quando não há diálogo na tela para renová-la. */
function waitForSession(signal: AbortSignal | null | undefined): Promise<boolean> {
  reportSessionExpired();
  if (!expired) return Promise.resolve(false);
  return new Promise((resolve, reject) => {
    const onAbort = () => {
      waitingRequests.delete(release);
      reject(signal?.reason);
    };
    const release = (restored: boolean) => {
      signal?.removeEventListener("abort", onAbort);
      resolve(restored);
    };
    if (signal?.aborted) return onAbort();
    signal?.addEventListener("abort", onAbort, { once: true });
    waitingRequests.add(release);
  });
}

/**
 * `fetch` do painel para o BFF. No 401 espera o login e refaz a chamada uma vez; repetir uma
 * escrita é seguro porque o 401 quer dizer que a API não a executou.
 */
export async function fetchWithSession(
  input: RequestInfo | URL,
  init?: RequestInit,
): Promise<Response> {
  // o corpo de um Request só pode ser lido uma vez: cada envio usa uma cópia
  const isRequest = input instanceof Request;
  const send = () => fetch(isRequest ? input.clone() : input, init);
  const signal = init?.signal ?? (isRequest ? input.signal : null);
  // com o login aberto o cookie já pode ser de outra conta: uma consulta periódica traria os
  // dados dela para a tela de quem estava aqui
  if (expired) await waitForSession(signal);
  const response = await send();
  if (response.status !== 401) return response;
  const restored = await waitForSession(signal);
  return restored ? send() : response;
}
