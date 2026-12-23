"use client";

import { useEffect } from "react";
import { isSessionExpired, reportSessionExpired } from "@/lib/session";

const INTERVAL_MS = 5 * 60_000;
// Resposta perdida pode ter levado o token novo: a API ainda o devolve a quem repete com o
// anterior, mas só durante a folga de 60 segundos
const RETRY_MS = 15_000;
const MAX_RETRIES = 3;
// só gesto da pessoa conta como uso: a consulta periódica das telas não passa por aqui, então
// um painel esquecido aberto vence sozinho
const ACTIVITY_EVENTS = ["pointerdown", "keydown", "wheel"] as const;

/** Avisa a API de que a sessão está em uso; ela decide quando trocar o token (ADR-0058). */
export function useSessionRenewal() {
  useEffect(() => {
    let nextCallAt = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let failures = 0;
    let stopped = false;

    function schedule(wait: number) {
      timer = setTimeout(() => void renew(), wait);
    }

    function onFailure() {
      failures += 1;
      if (stopped || failures > MAX_RETRIES) return;
      // a repetição vem antes do aviso de uso que possa estar marcado
      clearTimeout(timer);
      schedule(RETRY_MS);
    }

    async function renew() {
      timer = undefined;
      if (isSessionExpired()) return;
      nextCallAt = Date.now() + INTERVAL_MS;
      try {
        // keepalive: a troca do cookie não se perde quando a pessoa sai da página
        const response = await fetch("/api/auth/renew", { method: "POST", keepalive: true });
        if (response.status === 401) reportSessionExpired();
        else if (response.ok) failures = 0;
        else onFailure();
      } catch {
        onFailure();
      }
    }

    function onActivity() {
      // digitar a senha no diálogo de login não é uso da sessão que acabou
      if (timer !== undefined || isSessionExpired()) return;
      const wait = nextCallAt - Date.now();
      if (wait <= 0) void renew();
      // o uso no meio do intervalo é avisado no fim dele, para o último não se perder
      else schedule(wait);
    }

    ACTIVITY_EVENTS.forEach((name) =>
      window.addEventListener(name, onActivity, { passive: true, capture: true }),
    );
    return () => {
      stopped = true;
      clearTimeout(timer);
      ACTIVITY_EVENTS.forEach((name) =>
        window.removeEventListener(name, onActivity, { capture: true }),
      );
    };
  }, []);
}
