// Ação da trilha (ADR-0041) em português: a API grava método e rota modelo
const LABELS: [RegExp, string][] = [
  [/^POST \/api\/v1\/configs$/, "Criou config"],
  [/^POST \/api\/v1\/configs\/import$/, "Importou configuração"],
  [/^POST \/api\/v1\/configs\/\{config_id\}\/duplicate$/, "Duplicou config"],
  [/^POST \/api\/v1\/configs\/\{config_id\}\/archive$/, "Arquivou config"],
  [/^DELETE \/api\/v1\/configs\/\{config_id\}\/archive$/, "Desarquivou config"],
  [/^PUT \/api\/v1\/configs\/\{config_id\}\/draft$/, "Salvou rascunho"],
  [/^POST \/api\/v1\/configs\/\{config_id\}\/publish$/, "Publicou versão"],
  [/^POST \/api\/v1\/configs\/\{config_id\}\/rollback$/, "Reverteu versão"],
  [/^POST \/api\/v1\/configs\/\{config_id\}\/canary$/, "Ligou canário"],
  [/^PATCH \/api\/v1\/configs\/\{config_id\}\/canary$/, "Mudou o percentual do canário"],
  [/^POST \/api\/v1\/configs\/\{config_id\}\/canary\/promote$/, "Promoveu canário"],
  [/^DELETE \/api\/v1\/configs\/\{config_id\}\/canary$/, "Desligou canário"],
  [/^POST \/api\/v1\/configs\/\{config_id\}\/share-links$/, "Criou link de teste"],
  [/^DELETE .*\/share-links\/\{link_id\}$/, "Revogou link de teste"],
  [/^GET .*\/share-links\/\{link_id\}\/turns$/, "Viu as conversas de um link de teste"],
  [/^PUT \/api\/v1\/configs\/\{config_id\}\/budget$/, "Mudou orçamento"],
  [/^(POST|PUT|DELETE) \/api\/v1\/configs\/\{config_id\}\/eval-/, "Mexeu na suíte"],
  [/^PUT \/api\/v1\/instance-guardrails$/, "Mudou o piso de guardrails"],
  [/^POST \/api\/v1\/configs\/\{config_id\}\/guardrails\/simulate$/, "Simulou guardrails"],
  [/^PUT \/api\/v1\/configs\/\{config_id\}\/runs\/\{run_id\}\/block-review$/, "Revisou bloqueio"],
  [/^POST \/api\/v1\/runs\/\{run_id\}\/feedback$/, "Avaliou uma resposta"],
  [/^DELETE \/api\/v1\/runs\/\{run_id\}\/feedback$/, "Desfez uma avaliação"],
  [/^GET \/api\/v1\/sessions\/\{session_id\}$/, "Leu uma conversa inteira"],
  [/^GET \/api\/v1\/knowledge-bases\/\{base_id\}\/gaps$/, "Leu perguntas sem resposta"],
  [
    /^DELETE \/api\/v1\/knowledge-bases\/\{base_id\}\/gaps\/\{group_key\}$/,
    "Tirou pergunta sem resposta",
  ],
  [/^PUT \/api\/v1\/instance\/budget$/, "Mudou o teto de custo da instância"],
  [/^POST \/api\/v1\/users$/, "Criou usuário"],
  [/^POST \/api\/v1\/users\/invites$/, "Convidou usuário"],
  [/^POST \/api\/v1\/users\/invites\/\{invite_id\}\/resend$/, "Reenviou convite"],
  [/^DELETE \/api\/v1\/users\/invites\/\{invite_id\}$/, "Cancelou convite"],
  [/^POST \/api\/v1\/auth\/invite\/accept$/, "Aceitou convite"],
  [/^GET \/api\/v1\/users\/\{user_id\}\/sessions$/, "Viu as sessões de um usuário"],
  [/^DELETE \/api\/v1\/users\/\{user_id\}\/sessions/, "Encerrou sessão de usuário"],
  [/^DELETE \/api\/v1\/me\/sessions/, "Encerrou a própria sessão"],
  [/^POST \/api\/v1\/auth\/session\/renew$/, "Renovou a sessão"],
  [/^PATCH \/api\/v1\/users\/\{user_id\}$/, "Alterou usuário"],
  [/^POST \/api\/v1\/users\/\{user_id\}\/password$/, "Redefiniu senha"],
  [/^DELETE \/api\/v1\/users\/\{user_id\}$/, "Removeu usuário"],
  [/^POST \/api\/v1\/integrations$/, "Criou integração"],
  [/^PUT \/api\/v1\/integrations\/[^/]+\/webhook$/, "Mudou webhook de integração"],
  [/^POST \/api\/v1\/integrations\/[^/]+\/webhook\/test$/, "Testou webhook de integração"],
  [/^DELETE \/api\/v1\/integrations\/[^/]+\/webhook$/, "Removeu webhook de integração"],
  [/^POST \/api\/v1\/integrations\/[^/]+\/test$/, "Testou integração pelo painel"],
  [/^PUT \/api\/v1\/integrations\//, "Mudou acesso de integração"],
  [/^POST \/api\/v1\/integrations\/[^/]+\/credentials$/, "Renovou credencial de integração"],
  [/^DELETE \/api\/v1\/integrations\/[^/]+\/credentials\//, "Revogou credencial de integração"],
  [/^DELETE \/api\/v1\/integrations\//, "Revogou integração"],
  [/\/data-subjects\/\{user_id\}\/export$/, "Exportou dados de titular"],
  [/\/data-subjects\/\{user_id\}\/erase$/, "Apagou dados de titular"],
  [/\/data-subjects\/inventory$/, "Consultou dados de titular"],
  [/^POST \/api\/v1\/data-subject-requests$/, "Pediu exportação ou exclusão de titular"],
  [/\/requests\/\{request_id\}\/retry$/, "Refez o próprio pedido de titular"],
  [/\/data-subject-requests\/\{request_id\}\/retry$/, "Refez pedido de titular"],
  [/\/\{request_id\}\/receipt$/, "Baixou comprovante de exclusão"],
  [/\/\{request_id\}\/download$/, "Baixou exportação de titular"],
  [/^POST \/api\/v1\/me\/data\/erase$/, "Pediu a exclusão dos próprios dados"],
  [/^PUT \/api\/v1\/caller-budgets\//, "Mudou orçamento de quem chama"],
  [/^DELETE \/api\/v1\/caller-budgets\//, "Removeu orçamento de quem chama"],
  [
    /^POST \/api\/v1\/mcp-servers\/\{server_id\}\/approve-tool-change$/,
    "Aprovou contrato de ferramenta MCP",
  ],
  [/^(POST|PUT|DELETE) \/api\/v1\/mcp-servers/, "Mexeu em servidor MCP"],
  [/^(POST|PUT|DELETE) \/api\/v1\/knowledge-/, "Mexeu em base de conhecimento"],
  [/^(POST|PUT|DELETE) \/api\/v1\/alert-destinations/, "Mexeu em destino de aviso"],
  [/^PUT \/api\/v1\/alert-thresholds/, "Mudou limite de aviso"],
  [/^PUT \/api\/v1\/audit\/destination$/, "Mudou destino da trilha"],
  [/^PATCH \/api\/v1\/audit\/destination$/, "Pausou ou retomou o envio da trilha"],
  [/^POST \/api\/v1\/audit\/destination\/test$/, "Testou destino da trilha"],
  [/^DELETE \/api\/v1\/audit\/destination$/, "Removeu destino da trilha"],
  [/^DELETE \/api\/v1\/alert-thresholds/, "Tirou limite próprio de aviso"],
  [/\/runs\/\{[a-z_]+\}\/continue$/, "Decidiu aprovação"],
  [/^POST \/api\/v1\/auth\/login$/, "Entrou no painel"],
  [/^GET \/api\/v1\/approvals\/?$/, "Viu as aprovações pendentes"],
  [/^GET \/api\/v1\/me\/data\/requests$/, "Viu os próprios pedidos de dados"],
  [/^GET \/api\/v1\/data-subject/, "Viu dados ou pedidos de titular"],
  [/^GET \/api\/v1\/conversations\/?$/, "Viu a lista de conversas dos canais"],
  [/^GET \/api\/v1\/conversations\//, "Leu conversa de canal"],
  [/^GET \/sessions\//, "Leu uma conversa"],
  [/^GET (\/api\/v1)?\/memories/, "Viu memórias"],
  [/^GET (\/api\/v1)?\/traces/, "Viu traces"],
  [/^GET \/api\/v1\/runs\/\{run_id\}\/trace$/, "Viu a árvore de uma execução"],
  [/^GET \/api\/v1\/runs\/\{run_id\}\/reviews$/, "Viu as decisões de uma execução"],
  [/^GET \/api\/v1\/audit\/export$/, "Exportou a trilha"],
  [/^POST \/api\/v1\/channels$/, "Criou canal"],
  [/^DELETE \/api\/v1\/channels\/\{channel_id\}$/, "Apagou canal"],
  [/^(POST|PUT|PATCH|DELETE) \/api\/v1\/channels\//, "Mexeu em canal"],
  [/^POST \/api\/v1\/conversations\/\{[a-z_]+\}\/reply$/, "Respondeu como atendente"],
  [/^POST \/api\/v1\/conversations\//, "Mudou a situação de uma conversa"],
];

const VERBS: Record<string, string> = {
  POST: "Criou ou disparou",
  PUT: "Alterou",
  PATCH: "Alterou",
  DELETE: "Removeu",
};

/** Rótulo da ação; sem regra própria, o verbo do método seguido da rota sem o prefixo. */
export function auditLabel(action: string): string {
  for (const [pattern, label] of LABELS) if (pattern.test(action)) return label;
  const [method, path = ""] = action.split(" ");
  return `${VERBS[method] ?? method} ${path.replace(/^\/api\/v1\//, "")}`;
}

// filtro da tela: o trecho da rota que a API procura em `action`
export const ACTION_FILTERS: { value: string; label: string }[] = [
  { value: "/publish", label: "Publicação" },
  { value: "/rollback", label: "Rollback" },
  { value: "/canary", label: "Canário" },
  { value: "/share-links", label: "Links de teste" },
  { value: "/instance-guardrails", label: "Piso de guardrails" },
  { value: "/block-review", label: "Revisão de bloqueios" },
  { value: "/users", label: "Usuários" },
  { value: "/integrations", label: "Integrações" },
  { value: "/data-subject", label: "Titulares" },
  { value: "budget", label: "Orçamentos" },
  { value: "/continue", label: "Aprovações" },
  { value: "/alert-", label: "Alertas" },
  { value: "/audit/destination", label: "Envio da trilha" },
];

type Detail = Record<string, unknown>;

// valor do antes e depois em até 60 caracteres, legível para quem não lê JSON
function shortText(value: unknown): string {
  if (value === null || value === undefined) return "nada";
  if (typeof value === "boolean") return value ? "sim" : "não";
  if (typeof value === "number") return value.toLocaleString("pt-BR");
  const text = typeof value === "string" ? value : JSON.stringify(value);
  return text.length > 60 ? `${text.slice(0, 57)}…` : text;
}

/** Frases curtas do antes e depois, com a versão pelo número. */
export function describeDetail(
  detail: Detail | null | undefined,
  versions: Record<string, number>,
): string[] {
  if (!detail) return [];
  // id de versão fora do mapa recebido (de outro config ou apagada) vira "outra versão"
  const versionLabel = (id: unknown) =>
    typeof id === "string" && versions[id] ? `v${versions[id]}` : id ? "outra versão" : "nenhuma";
  const lines: string[] = [];
  if ("current_before" in detail || "current_after" in detail)
    lines.push(
      `vigente: ${versionLabel(detail.current_before)} → ${versionLabel(detail.current_after)}`,
    );
  if (typeof detail.label === "string") lines.push(`nota: ${shortText(detail.label)}`);
  if ("canary_version" in detail) {
    const percentText = typeof detail.percent === "number" ? ` em ${detail.percent}%` : "";
    lines.push(`canário: ${versionLabel(detail.canary_version)}${percentText}`);
  }
  if ("percent_before" in detail)
    lines.push(
      `percentual: ${shortText(detail.percent_before)}% → ${shortText(detail.percent_after)}%`,
    );
  if (typeof detail.overlap_days === "number")
    lines.push(
      `sobreposição: ${detail.overlap_days} ${detail.overlap_days === 1 ? "dia" : "dias"}`,
    );
  const before = detail.before as Detail | null | undefined;
  const after = detail.after as Detail | null | undefined;
  if ("before" in detail || "after" in detail) {
    if (!before && after) lines.push("criado");
    else if (before && !after) lines.push("removido");
    else if (before && after) {
      const keys = new Set([...Object.keys(before), ...Object.keys(after)]);
      for (const key of keys) {
        if (JSON.stringify(before[key]) !== JSON.stringify(after[key]))
          lines.push(`${key}: ${shortText(before[key])} → ${shortText(after[key])}`);
      }
      if (lines.length === 0) lines.push("sem mudança");
    }
  }
  return lines;
}
