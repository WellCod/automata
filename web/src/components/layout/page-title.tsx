"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";
import { useInstance } from "@/lib/instance";

// nome de cada página na aba do navegador; o mesmo texto do menu
const PAGE_TITLES: Record<string, string> = {
  "/": "Agentes",
  "/times": "Times",
  "/workflows": "Workflows",
  "/conhecimento": "Conhecimento",
  "/operacao": "Caixa de entrada",
  "/aprovacoes": "Aprovações",
  "/conversas": "Conversas",
  "/analytics": "Analytics",
  "/resultados": "Resultados",
  "/alertas": "Alertas",
  "/fila": "Fila",
  "/instancia": "Saúde da instância",
  "/integracoes": "Integrações",
  "/mcp": "Servidores MCP",
  "/canais": "Canais",
  "/usuarios": "Usuários",
  "/guardrails": "Guardrails",
  "/chaves": "Chaves",
  "/titulares": "Titulares",
  "/auditoria": "Auditoria",
  "/meus-dados": "Meus dados",
  "/minhas-memorias": "Minhas memórias",
  "/minhas-sessoes": "Minhas sessões",
  "/trocar-senha": "Trocar senha",
  "/login": "Entrar",
  "/esqueci-senha": "Esqueci minha senha",
  "/redefinir-senha": "Escolher nova senha",
  "/convite": "Aceitar convite",
};

// páginas de um item só: o nome dele sai da consulta que a própria página faz
const DETAIL_PAGES: Record<string, { fallback: string; queryKey: string }> = {
  agents: { fallback: "Agente", queryKey: "config" },
  times: { fallback: "Time", queryKey: "config" },
  workflows: { fallback: "Workflow", queryKey: "config" },
  conhecimento: { fallback: "Base de conhecimento", queryKey: "knowledge-bases" },
  // a conversa não tem nome
  sessoes: { fallback: "Conversa", queryKey: "session" },
  // link de teste: quem abre é de fora, e o título não diz o que está atrás dele
  teste: { fallback: "Conversa de teste", queryKey: "share" },
};

/** Título da aba: a página (ou o item aberto) e o nome da instância. */
export function PageTitle({ pathname }: { pathname: string }) {
  const queryClient = useQueryClient();
  const { app_name: appName } = useInstance();
  const [, section, itemId, ...deeper] = pathname.split("/");
  const detail = itemId && deeper.length === 0 ? DETAIL_PAGES[section] : undefined;

  // só observa o cache: uma consulta aqui repetiria a da página
  const itemName = useSyncExternalStore(
    (onChange) => queryClient.getQueryCache().subscribe(onChange),
    () => detail && queryClient.getQueryData<{ name?: string }>([detail.queryKey, itemId])?.name,
    () => undefined,
  );

  const page = detail
    ? itemName || detail.fallback
    : (PAGE_TITLES[pathname] ?? "Página não encontrada");
  // o React leva o <title> ao <head>; o layout não declara outro, que ganharia deste
  return <title>{`${page} · ${appName}`}</title>;
}
