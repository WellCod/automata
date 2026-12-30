# ADR-0059 — Link de teste compartilhável

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Na homologação, o cliente precisa experimentar o agente antes de existir uma conta para cada pessoa.

## Decisão

**Link com validade.** O owner ou editor cria um link para uma versão específica (publicada ou rascunho), com validade de até 30 dias, limite de mensagens e de custo, e senha opcional. Só o hash do segredo fica guardado. A página pública mostra o chat, avisa que é um teste e que a conversa será lida, e deixa comentar cada resposta.

**Identidade própria.** Cada visitante roda como `share:<link>:<visitante>`, sem memória do usuário, sem ferramenta sob confirmação e com os guardrails da versão. As execuções ficam marcadas como teste, fora dos números das conversas.

**Comentário vira trabalho.** Os comentários aparecem no agente e viram caso de teste pelo caminho que já existe.

## Alternativas descartadas

- **Conta provisória para cada pessoa:** gasta assento e mostra o painel.
- **Link que segue a vigente:** o cliente aprovaria uma versão e testaria outra.

## Consequências

- Rota pública nova, com limite por IP e por link e a página fora de buscadores.
- Ferramenta que escreve em sistema real roda de verdade: a tela de criação lista quais são e pede confirmação.

## Detalhes da implementação

**Versão**

- **Editar o rascunho não muda o link.** Cada salvamento do rascunho é uma linha nova em `agent_config_version`, e o link guarda o id da linha. Quem quer mostrar o rascunho novo cria outro link: trocar a versão por baixo faria o cliente comentar uma coisa e a equipe ler outra.
- **Membro de time e etapa de workflow que seguem a vigente** são fixados na criação (`share_link.pinned_versions`). Sem isso o link seguiria a vigente deles.
- **O que continua atual:** piso de guardrails, conteúdo das bases, aprovação dos contratos MCP e orçamentos. São controles da operação, e um link antigo não pode escapar de um piso novo. Arquivar o recurso tira os links do ar; desarquivar devolve os que ainda valem.
- **Agente, time e workflow.** Workflow com revisão humana é recusado, porque o visitante não tem quem aprove. Modelo sem preço também, porque o teto de custo não teria como valer. O comentário de um workflow aparece na tela, mas não vira caso de teste: a sugestão ainda não lê conversa de workflow.

**Segredo e senha**

- **Segredo no fragmento:** o endereço é `/teste/<id>#<segredo>`. O navegador não manda o fragmento a servidor nenhum, então ele não chega ao log do proxy, ao do painel nem ao `Referer`. O id do link vai para o log e sozinho não abre nada.
- **Só o hash fica guardado.** Sha256 para o segredo (256 bits aleatórios) e argon2 para a senha, que é escolhida por gente. A comparação é em tempo constante. O segredo aparece uma vez, na resposta da criação.
- **O segredo e a senha vão no corpo** da abertura. Erro de validação não repete o que foi enviado. A trilha registra a criação e a revogação com os limites, sem segredo, e não registra a conversa do visitante.
- **Credencial do visitante:** a abertura gera um id e um token no servidor. O painel guarda os dois num cookie `httpOnly`, `SameSite=Strict`, com `Path` só daquele link. O JavaScript da página nunca lê a credencial.
- **Recusa igual** para link que não existe, vencido, revogado, arquivado ou com segredo errado. A página só diz que há senha para quem já tem o segredo.
- **Quem cria** (revisão de 2026-12-30): vale a regra da publicação para versão que dispensa confirmação de ferramenta, e o link cai quando a conta de quem o criou é desativada ou perde a edição.

**Limites**

- **Mensagens:** o desconto sai no banco, com a linha do link travada, antes do run. A mensagem que falha não volta.
- **Custo:** soma do consumo gravado do link. É conferido ao receber a mensagem, antes de cada agente, time e etapa, e entre as chamadas de ferramenta, com o saldo como teto da resposta. Líder e membros de um time dividem esse teto (revisão de 2026-12-30).
- **O que ainda passa:** o custo só é conhecido depois da resposta do provedor. Uma chamada ao modelo já começada termina, e até 3 respostas do mesmo link rodam juntas sem ver o gasto uma da outra. O excesso é o dessas chamadas em andamento.
- **Os orçamentos** do agente, da instância e do link valem juntos: o gasto do link é real e conta nos dois primeiros.
- **Por minuto:** por IP, 20 aberturas, 5 senhas e 20 mensagens; por link, 30 aberturas, 15 senhas e 30 mensagens. O limite do link só conta depois de o segredo conferir, para quem só conhece o id não derrubar o teste dos outros. O IP é o confiável de sempre (`TRUSTED_PROXIES` e `CLIENT_IP_HEADER`); sem ele, sobra o limite por link.
- **Por link:** 200 visitantes, uma mensagem por vez para cada um. **Por recurso:** 20 links ativos.

**Execução**

- **O run acontece dentro da API**, como nos canais, com prazo de 180 segundos. O visitante não tem JWT e não alcança as rotas do AgentOS nem as `/api/v1`.
- **Ferramenta sob aprovação sai da versão** antes de o agente ser montado: o modelo nem sabe que ela existe. As que alteram dados são conferidas de novo na API, pelo nome, no momento da criação.
- **Revogar corta a resposta em andamento.** Enquanto o agente responde, a API relê o link a cada meio segundo; revogado ou vencido, cancela o run e não entrega o texto. O efeito de uma ferramenta que já rodou fica.
- **Marca de teste:** `agent_run.share_link_id` e `usage_event.share_link_id`. As consultas de conversas, satisfação, alertas, resultados, lacunas e canário usam `is_conversation`, uma regra só para suíte e link. No detalhamento de custos o gasto aparece junto do das suítes.
- **Resposta inteira, sem stream.** O texto só sai depois do guardrail de saída, e o corte da revogação vale para a resposta toda.

**Dados de quem conversa**

- **Sem conta não há como provar quem é.** A página mostra o código `share:<link>:<visitante>`, que é o id do titular na consulta, na exportação e na exclusão.
- **A exclusão fecha a visita,** cancela a resposta em andamento e espera ela terminar antes de apagar. As mensagens e o custo gastos não voltam ao link.
- **A retenção** apaga a visita parada, o texto e o comentário. O link fica, sem dado de quem conversou.
- **A equipe lê mascarado:** a lista de mensagens troca dado pessoal por rótulo, como a conversa inteira. A leitura entra na trilha.
