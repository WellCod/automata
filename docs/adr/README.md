# Architecture Decision Records

Registro das decisões de arquitetura do Automata. Uma decisão por arquivo, numerada, imutável depois de aceita.

Se uma decisão mudar, **não edite o ADR** — crie um novo que a substitui e marque o antigo como `Substituído por ADR-XXXX`. O valor do registro está em mostrar como o raciocínio evoluiu, não em parecer que sempre esteve certo.

## Formato

Cada ADR tem cinco seções:

- **Contexto** — qual era o problema e o que estava em jogo
- **Decisão** — o que foi escolhido, em uma frase
- **Alternativas descartadas** — e o motivo específico, não "era pior"
- **Consequências** — o que isso me obriga a fazer, inclusive o que ficou pior
- **O que me faria reverter** — o gatilho concreto para reabrir a decisão

A última seção é a que importa mais. Decisão sem critério de reversão é opinião.

## Status

- `Aceito` — decidido e em vigor
- `Proposto` — escrito, ainda não confirmado
- `Substituído` — trocado por um ADR posterior

## Índice

| # | Decisão | Status |
|---|---|---|
| [0001](0001-monorepo.md) | Monorepo em vez de repositórios separados | Aceito |
| [0002](0002-config-em-banco-proprio.md) | Config de agente em banco próprio, não no Studio | Aceito |
| [0003](0003-single-tenant.md) | Deploy single-tenant, uma instância por cliente | Aceito |
| [0004](0004-painel-proprio.md) | Painel próprio; Control Plane só como ferramenta interna | Aceito |
| [0005](0005-auth-jwt-proprio.md) | JWT assimétrico emitido pelo backend, com BFF no Next | Aceito |
| [0006](0006-instructions-agnosticas-de-provider.md) | Instructions agnósticas de provider | Aceito |
| [0007](0007-licenciamento.md) | Código aberto sob AGPL-3.0 com licença comercial paralela | Proposto |
| [0008](0008-demo-com-respostas-gravadas.md) | Demo pública com respostas gravadas | Proposto |
| [0009](0009-superficie-de-integracao.md) | MCP server mode e REST como superfície de integração | Aceito |
| [0010](0010-servidores-mcp-externos.md) | Servidores MCP externos como cadastro operacional, segredo cifrado e só HTTP | Aceito |
| [0011](0011-times-versionados.md) | Times multi-agente na mesma tabela de configs, membros por referência | Aceito |
| [0012](0012-bases-de-conhecimento.md) | Bases de conhecimento como cadastro próprio, pgvector e embeddings da Voyage | Aceito |
| [0013](0013-guardrails-por-agente.md) | Guardrails por agente, versionados no payload, com regras brasileiras próprias | Aceito |
| [0014](0014-workflows-por-etapas.md) | Workflows por etapas sobre agentes e times publicados, com regras próprias no lugar de CEL | Aceito |
| [0015](0015-evals-por-agente.md) | Evals por agente no painel, com casos fora da versão e o runner de suíte do Agno | Aceito |
| [0016](0016-evals-continuos.md) | Evals contínuos: disparo por token de integração, agendamento próprio e casos a partir de conversas reais | Aceito |
| [0017](0017-estrategia-de-recuperacao.md) | Estratégia de recuperação por base com o reranker do Agno e HyDE medido | Aceito |
| [0018](0018-avisos-de-regressao.md) | Avisos de regressão da suíte agendada por webhook assinado, só nas mudanças de estado | Aceito |
| [0019](0019-compactacao-de-conversa.md) | Compactação de conversa por agente, versionada no payload, com limite baixo | Aceito |
| [0020](0020-fila-duravel.md) | Fila durável do Agno para runs em background, no Postgres, com Redis opcional | Aceito |
| [0021](0021-orcamento-e-alertas.md) | Custo pela tabela de preços, orçamento mensal por config e destinos de aviso | Aceito |
| [0022](0022-suite-de-workflow-e-bloqueio.md) | Suíte de testes para workflows e caso que espera bloqueio de guardrail | Aceito |
| [0023](0023-revisao-humana-no-workflow.md) | Revisão humana numa etapa do workflow, antes de rodar ou depois da saída | Aceito |
| [0024](0024-conectores-de-conhecimento.md) | Conectores de conhecimento (GitHub, S3, SharePoint) e reindexação agendada | Aceito |
| [0025](0025-memoria-do-usuario.md) | Memória do usuário entre sessões, por agente, com retenção, PII mascarado e exclusão | Aceito |
| [0026](0026-rotacao-de-chaves.md) | Rotação da chave JWT e da chave dos segredos com uma chave anterior aceita na leitura | Aceito |
| [0027](0027-controle-do-run.md) | Controle do run: limite de tools, retry do provedor com modelo reserva e saída estruturada | Aceito |
| [0028](0028-revisao-humana-completa.md) | Revisão humana completa: saída editada, revisão por volta de laço e registro das decisões | Aceito |
| [0029](0029-chunking-por-base-e-compressao.md) | Chunking por base com prévia e reprocessamento, e compressão do resultado de tool | Aceito |
| [0030](0030-guardrails-por-modelo.md) | Classificador por modelo na entrada e exame do resultado de tool e dos documentos | Aceito |
| [0031](0031-controle-de-custo-no-run.md) | Teto de custo por run e orçamento mensal por usuário e por token de integração | Aceito |
| [0032](0032-direitos-do-titular.md) | Direitos do titular: consulta, exportação e exclusão por usuário, e máscara com padrões próprios | Aceito |
| [0033](0033-reranker-e-filtros-na-recuperacao.md) | Reranker por cross-encoder e filtros escolhidos pelo modelo na recuperação | Aceito |
| [0034](0034-guardrails-da-instancia-e-classificador-na-saida.md) | Piso de guardrails da instância e classificador na saída | Aceito |
| [0035](0035-memoria-e-conversa-em-time.md) | Memória do usuário no time e modelo próprio para o resumo da compactação | Aceito |
| [0036](0036-pedido-do-titular-e-prazo.md) | Pedido do titular por integração e pelo próprio usuário, com prazo e aviso | Aceito |
| [0037](0037-operacao-fila-conciliacao-e-avisos.md) | Operação: painel da fila, retry por agente idempotente, conciliação de custo e aviso por e-mail | Aceito |
| [0038](0038-workflow-e-suite.md) | Roteador, entrada por etapa, histórico no workflow e casos de suíte a partir das conversas | Aceito |
| [0039](0039-conectores-e-worker-de-ingestao.md) | Google Drive e Cloud Storage, filtro por nome, webhook da origem e worker de ingestão | Aceito |
| [0040](0040-liberacao-gradual-de-versao.md) | Liberação gradual de versão | Aceito |
| [0041](0041-trilha-de-auditoria.md) | Trilha de auditoria | Aceito |
| [0042](0042-login-por-oidc.md) | Login por SSO via OIDC | Aceito |
| [0043](0043-traces-por-otlp-e-casos-por-csv.md) | Traces por OTLP e casos de teste por CSV | Aceito |
| [0044](0044-canais-de-conversa-e-atendente.md) | Canais de conversa e passagem para atendente | Aceito |
| [0045](0045-prontidao-para-o-primeiro-cliente.md) | Prontidão para o primeiro cliente: padrões seguros, retenção, senha, backup e aviso no canal | Aceito |
| [0046](0046-correcoes-do-levantamento-do-manual.md) | Correções do levantamento do manual: API num subdomínio, nome e descrição na versão, fila do OTLP e tipo do erro | Aceito |
| [0047](0047-alinhamento-ao-guia-de-seguranca-mcp.md) | Alinhamento ao guia de segurança MCP da NSA: schema dos argumentos, descrição examinada, hash do resultado e zonas de confiança | Proposto |
| [0048](0048-texto-incremental-sem-guardrail-de-saida.md) | Texto incremental no stream para agente sem guardrail de saída, com retenção no fim para a remoção de credencial | Proposto |
| [0049](0049-prazo-e-aviso-de-pendencia.md) | Prazo da aprovação de ferramenta e aviso de pendência | Proposto |
| [0050](0050-aprovador-designado.md) | Aprovador designado e quem pediu não aprova | Proposto |
| [0051](0051-fila-por-conversa-nos-canais.md) | Canais: mensagem gravada antes do 200, fila por conversa e teto de respostas simultâneas | Proposto |
| [0052](0052-integracao-com-credencial-renovavel.md) | Integração estável com credencial renovável | Proposto |
| [0053](0053-saude-e-teto-da-instancia.md) | Saúde, teto de custo e implantação da instância | Proposto |
| [0054](0054-avaliacao-e-resultados.md) | Avaliação das respostas e página de resultados | Proposto |
| [0055](0055-ciclo-de-vida-da-configuracao.md) | Duplicar, arquivar e levar configuração entre instâncias | Proposto |
| [0056](0056-trilha-do-proprio-titular.md) | Trilha de auditoria mantém o autor enquanto a conta existe | Proposto |
| [0057](0057-workflow-para-fora-e-webhook-de-saida.md) | Workflow em integração e canal, e webhook de saída | Proposto |
| [0058](0058-convite-e-sessoes.md) | Convite por e-mail e sessões do usuário | Proposto |
| [0059](0059-link-de-teste.md) | Link de teste compartilhável | Proposto |
| [0060](0060-widget-de-chat.md) | Widget de chat para o site do cliente | Proposto |
| [0061](0061-audio-e-modelos-no-whatsapp.md) | Áudio e modelos de mensagem no WhatsApp | Proposto |
| [0062](0062-envio-da-trilha.md) | Envio contínuo da trilha de auditoria | Proposto |
| [0063](0063-guardrails-em-observacao.md) | Simulador e modo observação dos guardrails | Proposto |
| [0064](0064-suite-sem-efeito-e-varios-modelos.md) | Suíte com ferramenta simulada, vários modelos e repetição do juiz | Proposto |
| [0065](0065-orcamento-por-usuario-final-e-alertas.md) | Orçamento por usuário final e por workflow, e alertas com limite próprio | Proposto |
| [0066](0066-troca-atomica-dos-trechos-e-moderacao-com-falha-visivel.md) | Troca atômica dos trechos e moderação com falha visível | Proposto |
| [0067](0067-pedido-com-varios-ids-e-comprovante.md) | Pedido do titular com vários ids, refeito a partir de outro e com comprovante de exclusão | Proposto |
| [0068](0068-modelos-atuais-e-desligamento.md) | Modelos atuais, preço por faixa e aviso de desligamento | Proposto |
| [0069](0069-conversas-em-qualquer-canal.md) | Conversas em qualquer canal: direção, limites e API oficial da Meta | Proposto |
| [0070](0070-identidade-e-mensagens-do-whatsapp.md) | WhatsApp: pessoa sem telefone visível, mensagens interativas, mídia e custo | Proposto |
| [0071](0071-filas-de-atendimento.md) | Filas de atendimento, papel de atendente e prazo de resposta | Proposto |
| [0072](0072-contatos-e-consentimento.md) | Contatos, consentimento por canal e finalidade, e lista de supressão | Proposto |
| [0073](0073-campanhas.md) | Campanhas com consentimento, ritmo, teto e resposta no agente | Proposto |
| [0074](0074-email-como-canal.md) | E-mail como canal de conversa e de campanha pelo Amazon SES | Proposto |
| [0075](0075-sms-e-rcs.md) | SMS e RCS por provedor, com simulador por padrão | Proposto |
| [0076](0076-voz-por-sip.md) | Agente de voz por SIP num serviço separado | Proposto |
| [0077](0077-jornadas.md) | Jornadas com espera e eventos, em motor próprio | Proposto |
