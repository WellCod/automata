"use client";

import { useIsMutating, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "@/lib/api/client";
import { apiErrorMessage } from "@/lib/api/errors";
import type { components } from "@/lib/api/schema.d.ts";

export type Channel = components["schemas"]["ChannelResponse"];
export type ChannelInput = components["schemas"]["ChannelInput"];
export type WebSettings = components["schemas"]["WebSettings"];
export type ChannelUpdate = components["schemas"]["ChannelUpdate"];
export type ConversationSummary = components["schemas"]["ConversationSummary"];
export type ConversationDetail = components["schemas"]["ConversationDetail"];
export type MessageTemplate = components["schemas"]["MessageTemplate"];
export type TemplateInput = components["schemas"]["TemplateInput"];
export type ConversationStatus = "bot" | "human" | "closed";

// campos da credencial de cada provedor, na ordem do formulário (ADR-0044)
export const CREDENTIAL_FIELDS: Record<string, { key: string; label: string }[]> = {
  whatsapp: [
    { key: "access_token", label: "Token de acesso" },
    { key: "phone_number_id", label: "ID do número" },
    { key: "app_secret", label: "Chave secreta do app" },
    { key: "verify_token", label: "Token de verificação do webhook" },
  ],
  slack: [
    { key: "bot_token", label: "Bot token (xoxb-…)" },
    { key: "signing_secret", label: "Signing secret" },
  ],
  // o chat do site não tem provedor (ADR-0060)
  web: [],
};

export const KIND_LABEL: Record<string, string> = {
  whatsapp: "WhatsApp",
  slack: "Slack",
  web: "Site",
};

export function useChannels() {
  return useQuery({
    queryKey: ["channels"],
    queryFn: async () => {
      const result = await client.GET("/api/v1/channels");
      if (result.error) throw new Error("Falha ao carregar os canais. Apenas owners têm acesso.");
      return result.data!;
    },
  });
}

/** Modelos de transcrição com chave configurada na API; lista vazia quando não há nenhum. */
export function useTranscriptionModels() {
  return useQuery({
    queryKey: ["transcription-models"],
    queryFn: async () => {
      const result = await client.GET("/api/v1/channels/transcription-models");
      if (result.error) throw new Error("Falha ao carregar os modelos de transcrição");
      return result.data!;
    },
  });
}

export function useSaveChannel() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (
      args: { id: null; body: ChannelInput } | { id: string; body: ChannelUpdate },
    ) => {
      const result =
        args.id === null
          ? await client.POST("/api/v1/channels", { body: args.body })
          : await client.PUT("/api/v1/channels/{channel_id}", {
              params: { path: { channel_id: args.id } },
              body: args.body,
            });
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha ao salvar o canal"));
      return result.data!;
    },
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["channels"] }),
  });
}

// tetos da API: a fila devolve as mais recentes e a conversa, as últimas mensagens
export const MAX_CONVERSATIONS = 200;
export const MAX_MESSAGES = 200;

export function useConversations(status: ConversationStatus) {
  return useQuery({
    queryKey: ["conversations", status],
    queryFn: async () => {
      const result = await client.GET("/api/v1/conversations", {
        params: { query: { status, limit: MAX_CONVERSATIONS } },
      });
      if (result.error) throw new Error("Falha ao carregar as conversas");
      return result.data!;
    },
    refetchInterval: 5000,
  });
}

export function useConversation(id: string | null) {
  return useQuery({
    queryKey: ["conversation", id],
    enabled: id !== null,
    queryFn: async () => {
      const result = await client.GET("/api/v1/conversations/{conversation_id}", {
        params: { path: { conversation_id: id! } },
      });
      if (result.error) throw new Error("Falha ao carregar a conversa");
      return result.data!;
    },
    refetchInterval: 5000,
  });
}

type Action = "take" | "release" | "close";

/** Se há ação desta conversa em andamento, mesmo iniciada antes de trocar de conversa. */
export function useConversationActionPending(id: string): boolean {
  return useIsMutating({ mutationKey: ["conversation-action", id] }) > 0;
}

/** Modelos de mensagem aprovados na Meta, lidos quando a janela de 24 h está fechada. */
export function useMessageTemplates(conversationId: string) {
  return useQuery({
    queryKey: ["message-templates", conversationId],
    queryFn: async () => {
      const result = await client.GET("/api/v1/conversations/{conversation_id}/templates", {
        params: { path: { conversation_id: conversationId } },
      });
      if (result.error) {
        throw new Error(apiErrorMessage(result.error, "Falha ao ler os modelos de mensagem"));
      }
      return result.data!;
    },
    // cada leitura vai à Meta: não repete a cada foco da aba
    staleTime: 5 * 60_000,
    retry: false,
  });
}

export function useSendTemplate(conversationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: ["conversation-action", conversationId],
    mutationFn: async (body: TemplateInput) => {
      const result = await client.POST("/api/v1/conversations/{conversation_id}/template", {
        params: { path: { conversation_id: conversationId } },
        body,
      });
      if (result.error) {
        throw new Error(apiErrorMessage(result.error, "Falha ao enviar o modelo"));
      }
      return result.data!;
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["conversation", conversationId] });
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
  });
}

export function useConversationAction(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: ["conversation-action", id],
    mutationFn: async (args: { action: Action } | { action: "reply"; text: string }) => {
      const params = { params: { path: { conversation_id: id } } };
      const result =
        args.action === "reply"
          ? await client.POST("/api/v1/conversations/{conversation_id}/reply", {
              ...params,
              body: { text: args.text },
            })
          : args.action === "take"
            ? await client.POST("/api/v1/conversations/{conversation_id}/take", params)
            : args.action === "release"
              ? await client.POST("/api/v1/conversations/{conversation_id}/release", params)
              : await client.POST("/api/v1/conversations/{conversation_id}/close", params);
      if (result.error) throw new Error(apiErrorMessage(result.error, "Falha na conversa"));
      return result.data!;
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["conversation", id] });
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
  });
}

/**
 * Nome curto de quem fala. No chat do site o id leva o canal e um código sorteado
 * (`web:<canal>:v:<visitante>`) ou o id que o site informou (`web:<canal>:u:<id>`).
 */
export function personLabel(userId: string): string {
  const parts = /^web:[^:]+:([vu]):(.+)$/.exec(userId);
  if (!parts) return userId;
  return parts[1] === "u" ? parts[2] : `Visitante ${parts[2].slice(0, 8)}`;
}
