import type { components } from "@/lib/api/schema.d.ts";

export type AlertEvent = components["schemas"]["AlertDestinationResponse"]["events"][number];

// eventos que um destino de aviso da instância pode assinar (ADR-0021)
export const EVENT_LABELS: Record<AlertEvent, string> = {
  "budget.warning": "Orçamento perto do limite",
  "budget.exceeded": "Orçamento estourado",
  // orçamento de usuário ou token de integração (ADR-0031)
  "caller_budget.warning": "Orçamento de quem chama perto do limite",
  "caller_budget.exceeded": "Orçamento de quem chama estourado",
  "errors.spike": "Pico de erro",
  // limites escolhidos na página Alertas (ADR-0065)
  "latency.high": "Respostas lentas",
  // canal que parou de conseguir enviar (ADR-0051)
  "channel.failing": "Canal não consegue enviar",
  "suite.regressed": "Suíte regrediu",
  "suite.failing": "Suíte falhando",
  "suite.recovered": "Suíte voltou a passar",
  // pedidos do titular (ADR-0036)
  "data_subject.failed": "Pedido de titular falhou",
  "data_subject.due": "Pedido de titular perto do prazo",
  // operação (ADR-0037)
  "job.failed": "Run em background falhou",
  "cost.divergence": "Custo diferente do informado pelo provedor",
  "otlp.rejected": "Coletor OTLP recusou o envio",
  // alguém esperando uma pessoa (ADR-0049)
  "approval.waiting": "Aprovação esperando decisão",
  "conversation.waiting": "Conversa esperando atendente",
  // credencial sem substituta a 14, 7 e 1 dia do vencimento (ADR-0052)
  "integration.expiring": "Credencial de integração perto de vencer",
  // base e servidor MCP (ADR-0065)
  "knowledge.stale": "Base com conteúdo desatualizado",
  "knowledge.sync_failing": "Base sem conseguir sincronizar",
  "mcp.changed": "Servidor MCP mudou uma ferramenta",
  // destino externo da trilha (ADR-0062)
  "audit_export.failing": "Envio da trilha de auditoria parou",
  "audit_export.recovered": "Envio da trilha de auditoria voltou",
};

export const ALERT_EVENTS = Object.keys(EVENT_LABELS) as AlertEvent[];
