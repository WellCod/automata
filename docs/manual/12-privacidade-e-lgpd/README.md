---
tags: [módulo, privacidade, lgpd]
adrs: [0032, 0036, 0041, 0043, 0044, 0045, 0054, 0058, 0059, 0067]
---

# 12 · Privacidade e LGPD

[← Mapa](../00-mapa.md) · ligado a [05 · Guardrails](../05-guardrails/README.md), [08 · Conversas](../08-conversas/README.md) e [11 · Acesso e segurança](../11-acesso-e-seguranca/README.md)

## 1. O que é

Toda conversa com um agente guarda dados de uma pessoa: o que ela escreveu, a memória, o consumo e os rastros. A LGPD dá a essa pessoa, o **titular**, três direitos que o Automata atende: **saber** o que existe, **receber uma cópia** e **pedir a exclusão**.

| Quem pede | Onde |
|---|---|
| O owner, em nome de alguém | Página **Titulares** |
| Um sistema integrado, pelos próprios dados | API, com token de integração |
| O próprio usuário do painel | **Meus dados** |
| O cliente no WhatsApp, no Slack ou no chat do site | Escrevendo "sair" |

A cópia fica 7 dias para baixar. A exclusão apaga a conversa e troca o id por um **pseudônimo** onde o número ainda conta (consumo, custo, métricas). Todo pedido tem prazo legal, 15 dias por padrão, e a plataforma avisa quando ele falha ou está para vencer. A exclusão concluída tem um **comprovante** para baixar, imprimir e guardar.

Por fora dos pedidos, a instância pode apagar sozinha as conversas antigas (**retenção**), tira credenciais e dados pessoais de logs, traces e respostas de erro, e o papel leitor não vê o conteúdo das conversas.

## 2. Que problema resolve

- **Pedido de um cliente final.** "Quero saber o que vocês guardam sobre mim" ou "apaguem meus dados" precisa de resposta dentro do prazo legal, sem alguém rodar SQL à mão.
- **Apagar sem estragar os números.** Excluir as linhas de consumo mudaria o custo e as métricas do passado. O pseudônimo mantém os números e corta a ligação com a pessoa.
- **Guardar menos.** Conversa velha que ninguém consulta é risco sem benefício; a retenção apaga.
- **Dado pessoal onde não devia.** Log, trace e mensagem de erro não são lugar de CPF nem de token.

## 3. Como usar

### Owner, pela página Titulares

1. Digite o id do titular. Para quem usa o painel é o id do usuário (UUID); no WhatsApp, `whatsapp:<número>` ou o id que a página Conversas mostra; no Slack, `slack:<usuário>`; num link de teste, o código `share:…` que a página mostra; no chat do site, o código `web:…` que a janela mostra em **Seus dados**; para uma integração, `integration:<id>`, que não muda quando a credencial é renovada. Se a pessoa tem mais de um id, **Adicionar outro id** junta até 10 no mesmo pedido.
2. **Consultar** mostra quantos registros existem, por tabela e por id. Id sem nada guardado aparece como tal: confira se foi digitado certo. Id com formato errado é apontado.
3. **Exportar** gera o arquivo em segundo plano; baixe na lista de pedidos em até 7 dias.
4. **Apagar** exige digitar os ids de novo, um por linha. A página espera o pedido terminar e reconta.
5. **Refazer** aparece no pedido que falhou e na exportação com o arquivo vencido. O id não precisa ser digitado, a não ser que a instância não tenha mais nada com ele. O pedido novo diz qual ele refaz e mantém o prazo do original.
6. **Baixar comprovante** aparece na exclusão concluída. Em **Conferir arquivo**, escolha um comprovante recebido para saber se é igual ao emitido.

### Token de integração

Emita o token com a opção **pedidos do titular**. Ele só pode pedir os dados do próprio `integration:<id>` e só vê os pedidos que fez. A referência das rotas está em [`docs/api-integracao.md`](../../api-integracao.md).

### Meus dados

Qualquer pessoa do painel consulta, exporta e apaga os próprios dados de conversa. A exclusão pede o e-mail da conta como confirmação. A conta continua existindo. Refazer e baixar o comprovante funcionam ali também, só para os próprios pedidos.

### Canal

O cliente escreve só a palavra de saída ("sair" ou "apagar meus dados", configuráveis no canal). A conversa fecha e os dados dele são apagados. A palavra no meio de uma frase ("quero sair do plano") não conta.

Com a transcrição ligada no canal do WhatsApp, a voz do cliente vai para a OpenAI. A pessoa é avisada antes, a gravação não é guardada, e o texto entra na consulta, na exportação e na exclusão como qualquer mensagem ([módulo 08](../08-conversas/README.md#áudio-vira-texto)).

### Retenção

`CONVERSATION_RETENTION_DAYS` (0 = desligada). Prazo legal: `DATA_SUBJECT_DEADLINE_DAYS` (15).

## 4. Como funciona por dentro

```mermaid
flowchart TB
    P["POST /data-subjects/{id}/export ou /erase"] --> R[("data_subject_request<br/>hash do id, prazo")]
    R -->|202| U[Painel ou integrador]
    R --> BG[Background]
    BG --> EX["Exportação<br/>tabelas do Agno, runs, consumo, canais<br/>→ sanitiza → gzip"]
    BG --> ER["Exclusão<br/>apaga por SQL no schema ai<br/>pseudônimo em runs, consumo, trilha e orçamento"]
    PL["Poller"] --> AV["Prazo: aviso de falha e de vencimento"]
    PL --> RT["Retenção diária"]
```

### O titular

É o `user_id` gravado no run. O formato depende da origem: UUID do usuário do painel, `whatsapp:<número ou id da Meta>`, `slack:<usuário>`, `web:<canal>:v:<visitante>` ou `web:<canal>:u:<id no site>` no chat do site, ou `integration:<id>` (o Agno força o `sub` do token como usuário). A memória e o histórico vinculado de um usuário final de integração usam o titular `integration:<id>:<end_user>` ([módulo 08](../08-conversas/README.md#memória-do-usuário)).

### Pedido com vários ids

`data_subject_request` guarda o pedido (tipo, dono, prazo) e `data_subject_request_item`, um id por linha: hash, situação, contagens e fim. O pedido só fica `done` quando todos os itens terminaram. Um token só junta ids do próprio namespace, e com `X-Automata-End-User` só vê pedido em que todos os ids são daquela pessoa.

### Consulta

Conta, por SQL, as tabelas do Agno que têm `user_id` (sessões, runs, memórias, aprovações, traces, metas, métricas por usuário e outras), as transcrições e compactações pelas sessões do titular, e ainda `agent_run`, `usage_event`, as mensagens de canal, as avaliações (`run_feedback`) que a pessoa fez ou que foram feitas nas conversas dela e as perguntas sem resposta (`knowledge_gap`). Os nomes das tabelas do Agno vêm do próprio `PostgresDb`. Para um usuário final de integração, a consulta usa o vínculo da sessão para encontrar o histórico daquele titular.

### Exportação

1. O pedido é gravado com os ids em claro e o prazo, e a rota responde 202.
2. Em segundo plano, a exportação reúne as linhas, os spans, as transcrições, os runs, as avaliações, as perguntas sem resposta, o consumo por mês e as conversas de canal. A avaliação feita por outra pessoa vai sem dizer quem avaliou.
3. O arquivo é **sanitizado**: credenciais removidas, diagnósticos de erro omitidos ou mascarados, `screened_tools` reduzido a ferramenta, regra e hora, e as decisões de aprovação sem o id de quem decidiu (`mine` diz se foi a própria pessoa).
4. Grava em gzip **só se a exclusão não tiver chegado antes**. Se chegou, o pedido vira `expired`.
5. Com vários ids, o arquivo tem um bloco por id em `subjects`. Se um id falha, não há arquivo: cópia incompleta não passa por completa.
6. O download sanitiza de novo (cobre arquivos antigos). Vencidos os 7 dias, o arquivo e o id em claro somem.

### Limites dos pedidos

Consulta, exportação, exclusão e refazer aceitam 30 chamadas por minuto de quem pede (token, owner ou a própria pessoa em **Meus dados**). Cada um pode ter até 10 exportações em andamento; acima disso, 429. Pedir de novo a mesma exportação antes de ela terminar devolve o pedido que já existe.

### Exclusão

O pedido é gravado **sem** o id em claro; ele só existe no argumento da tarefa em segundo plano. Com vários ids, cada um é uma transação: a falha de um não desfaz os outros, e o pedido termina `failed` com a situação de cada um. A exclusão invalida as exportações pendentes, em andamento e concluídas do titular. Para um usuário final de integração, o pedido também invalida as exportações da integração inteira e preserva os arquivos individuais dos outros titulares.

Enquanto uma exclusão está pendente ou em execução, novos pedidos de exportação do mesmo titular retornam HTTP 409, e os da integração inteira também. As exportações individuais dos outros titulares continuam disponíveis. Se uma exclusão já estava pendente ou em execução na migração 0076, a exportação agregada fica suspensa em todas as integrações até esse pedido sair do estado ativo, porque a versão anterior não guardava o vínculo.

1. Espera o que está rodando. Todo run da API e do painel segura uma trava do titular até gravar a conversa, o registro e o consumo (`run_guard.py`). A exclusão pede o cancelamento dos runs deste processo e aguarda até 2 minutos pela trava; se passar disso, o pedido falha e pode ser refeito. Um run novo da mesma pessoa é recusado com 409 (evento de erro, em stream) até a exclusão terminar.
2. Numa transação, por SQL no schema `ai`: transcrições, compactações e runs pelas sessões, na ordem do `delete_session` do Agno; traces marcados para a fila OTLP não reenviar; spans e todas as tabelas com `user_id`.
3. Na mesma transação, em `agent_run`, o id vira pseudônimo e o conteúdo (erro, pendências, revisões, bloqueio) é limpo; em `usage_event`, o id vira pseudônimo; casos de teste perdem o vínculo com a conversa; a trilha troca o id pelo pseudônimo, menos para quem ainda tem conta no painel ([ADR-0056](../../adr/0056-trilha-do-proprio-titular.md)); as conversas de canal são apagadas; as avaliações perdem o comentário e o autor, e a nota segue contando; as perguntas sem resposta são apagadas; o orçamento de quem chama passa para o pseudônimo.

Ao pedir os dados de um usuário final de integração, a exportação e a exclusão usam apenas as sessões vinculadas a ele. O vínculo só guarda o hash da sessão; o id em claro vem do Agno e também dos runs e das perguntas sem resposta, que ficam quando a conversa foi apagada pela rota de sessões do AgentOS. A exclusão remove o vínculo junto com o histórico, e os traces dessas sessões saem também da fila OTLP. O consumo faturado no token continua associado ao orçamento da integração.

Sessões antigas sem vínculo continuam atribuídas ao token. Para separar o histórico por titular, a integração deve começar uma sessão nova com `factory_input.end_user`.

Numa **thread do Slack com várias pessoas**, saem só as mensagens do titular e as respostas dadas a ele. Se foi ele quem abriu a thread, o pseudônimo entra no lugar dele e as mensagens dos outros ficam. Se só participou, saem também os turnos dele na sessão do agente e o resumo de compactação dela, que mistura as falas de todos. Quando a última pessoa sai, a conversa é apagada.

O pseudônimo é `apagado:<16 primeiros caracteres do sha256 do id>`.

Quem tem conta no painel tem também as **sessões** ([módulo 11](../11-acesso-e-seguranca/README.md#sessão-e-renovação)): entram na consulta e na exportação, sem o identificador do token. A exclusão apaga as acabadas e limpa navegador e rede das abertas, sem derrubar quem está usando. Remover a conta apaga todas.

Quem conversou por um **link de teste** ([módulo 07](../07-testes-e-evals/README.md#link-de-teste)) entra também com a visita (`share_visitor`), sem o hash da credencial. A exclusão fecha a visita, cancela a resposta em andamento e espera ela terminar antes de apagar. As mensagens e o custo gastos não voltam ao link.

Quem conversou no **chat do site** ([módulo 08](../08-conversas/README.md#chat-do-site)) entra com as sessões (`widget_visitor`), sem o hash da credencial. A exclusão encerra as sessões antes de apagar, e o identificado só volta a entrar quando ela termina.

### Refazer

`POST /data-subject-requests/{id}/retry` precisa do id em claro, que o pedido não guarda. Ele vem de quem está pedindo ou do dado que ainda existe: a exclusão que falhou deixou linhas com o id, e o sha256 inteiro igual garante que é a mesma pessoa (`find_subject_ids`). Sem nada achado, a rota responde 422 e aceita o id digitado, conferido com o hash.

O pedido novo mantém dono, origem e prazo do original e aponta para ele em `retry_of_id`, que é único: dois cliques devolvem o mesmo pedido. O id que já tinha saído entra pronto, com a data de quando saiu, e não é apagado de novo.

### Comprovante de exclusão

Emitido quando o último id termina, em HTML sem script (`erasure_receipt.py`): número do pedido e do original, datas, quem executou, contagens do que foi apagado e anonimizado, o que ficou e por quê, e a versão da instância. O titular aparece pelo pseudônimo, e quem executou, por um código da conta: o documento pode ir para o titular. O nome está na lista de pedidos e na trilha.

O documento é guardado como foi emitido, então baixar de novo dá os mesmos bytes. O SHA-256 fica no pedido e mostra que um arquivo é igual ao emitido. Não é assinatura digital e não protege contra quem administra o banco. Exclusão concluída antes desta versão tem o comprovante emitido no primeiro download, com a versão daquele momento.

### Prazo e avisos

O poller marca como `failed` o pedido parado há mais de 1 hora (a exclusão não guarda o id, então não dá para repetir sozinha) e manda `data_subject.failed` e `data_subject.due` (2 dias antes do prazo) uma vez por pedido. O aviso de prazo vale também para o pedido que falhou e ninguém refez, inclusive quando só um dos ids ficou sem resposta. O poller expira ainda os arquivos com mais de 7 dias. O texto do aviso leva só o começo do hash.

### Retenção

Uma vez por dia, com prazo maior que zero:

- apaga as sessões paradas além do prazo, com transcrições, compactações, runs, aprovações e resultados de ferramenta;
- apaga os traces velhos e marca-os na fila OTLP;
- em `agent_run` e `usage_event`, troca o id por `retencao-expirada` e limpa o conteúdo;
- apaga mensagens de canal e conversas vazias;
- apaga as perguntas sem resposta que não se repetiram no prazo;
- apaga as visitas paradas de links de teste;
- apaga as sessões vencidas do chat do site;
- nas avaliações, limpa a pessoa e o comentário e mantém a nota.

### Redação

- `redact_text` e `redact_data` (`api/app/privacy.py`) tiram segredos do ambiente, chaves, tokens conhecidos, senha em URL e campos com nome de segredo. Com `personal=True`, também mascaram dado pessoal.
- Usados no log JSON, no OTLP, na gravação dos traces, nas rotas de runs e traces, nos contratos MCP, nas respostas de canal e no exame de ferramenta.
- `protect_run_output`, post hook de todo agente, tira credenciais da resposta antes de ela ir para a sessão.
- `RuntimePrivacyMiddleware` filtra as rotas do AgentOS: 5xx vira mensagem genérica, o raciocínio do modelo é removido e, em traces e spans, o corpo inteiro é mascarado. A parte do stream está no [módulo 05](../05-guardrails/README.md#saída).
- O leitor não tem `sessions:read` nem `traces:read`, e vê o telefone do canal como `whatsapp:•••0000` ([módulo 11](../11-acesso-e-seguranca/README.md)).

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Rotas do titular e `/me/data` | `api/app/routers/data_subjects.py` |
| Consulta, exportação, exclusão, refazer, prazo | `api/app/data_subjects.py` |
| Trava entre a exclusão e os runs em andamento | `api/app/run_guard.py`, `api/app/channels/locks.py` |
| Formato dos ids e busca do id pelo hash | `api/app/data_subject_ids.py` |
| Comprovante de exclusão | `api/app/erasure_receipt.py` |
| Canais no titular e "sair" | `api/app/channels/subject.py`, `channels/service.py` (`wants_out`) |
| Visitante de link de teste no titular | `api/app/share/subject.py` |
| Visitante do chat do site no titular | `api/app/widget/subject.py` |
| Modelo | `api/app/models/data_subject.py` |
| Retenção | `api/app/retention.py` |
| Redação | `api/app/privacy.py`, `runtime_privacy.py`, `logging_config.py`, `trace_storage.py`, `telemetry.py` |
| Migrations | `0042` (pedidos), `0045` (origem), `0046` (prazo), `0060` (palavra de saída), `0063`/`0064` (OTLP), `0089` (um item por id, refazer e comprovante) |
| Painel | `web/src/app/titulares/`, `data-subjects-panel.tsx`, `data-subject-request-actions.tsx`, `web/src/app/meus-dados/`, `my-data-panel.tsx` |
| Minutas jurídicas | [`docs/legal/`](../../legal/README.md) |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0032](../../adr/0032-direitos-do-titular.md) | Consulta, exportação em segundo plano com arquivo por 7 dias, exclusão por SQL numa transação com pseudônimo no consumo e nos runs | Apagar runs e consumo (as métricas mudariam para trás); exportação síncrona |
| [0036](../../adr/0036-pedido-do-titular-e-prazo.md) | Pedido por token (só o próprio, desde a Fase 43), pelo próprio usuário, e prazo com dois avisos | Token com acesso a qualquer titular; pedido esperando aprovação do owner |
| [0045](../../adr/0045-prontidao-para-o-primeiro-cliente.md) | Retenção por instância, desligada por padrão; palavra de saída no canal; minutas jurídicas | Retenção por agente |
| [0041](../../adr/0041-trilha-de-auditoria.md), [0043](../../adr/0043-traces-por-otlp-e-casos-por-csv.md), [0044](../../adr/0044-canais-de-conversa-e-atendente.md) | Pseudônimo na trilha; OTLP sem conteúdo; conversas de canal no titular | — |
| [0067](../../adr/0067-pedido-com-varios-ids-e-comprovante.md) | Um item por id, refazer achando o id no dado que sobrou, comprovante em HTML com hash | Guardar o id cifrado; PDF; assinatura digital |

## 7. Problemas e bugs que resolvemos

### Dados que voltavam depois da exclusão

- **Sintoma:** o pedido terminava como feito e, segundos depois, a conversa e o consumo da pessoa estavam no banco de novo.
- **Causa:** só os canais, o chat do site e o link de teste esperavam a resposta em andamento. O run da API ou do painel grava tudo no fim, já depois da exclusão.
- **Solução:** todo run segura a trava do titular, e a exclusão espera por ela. Cancelar a tarefa não basta: o Agno grava o run interrompido em outra tarefa, e a trava só sai depois dela. As travas dividem uma conexão por processo, porque uma por run esgotaria o Postgres.
- **Onde:** Fase 67.

### Thread do Slack: a exclusão de um mexia nos dados dos outros

- **Sintoma:** quem abriu a thread escrevia "sair" e as mensagens de todos sumiam. Quem só participou saía, mas o texto dele continuava no resumo da conversa.
- **Causa:** a conversa e a sessão do agente são de quem abriu a thread, e a exclusão seguia esse dono. A resposta do atendente nem dizia a quem respondia.
- **Solução:** a exclusão segue o remetente de cada mensagem, e a resposta do atendente é gravada com ele.
- **Onde:** Fase 67.

### Exportações sem limite

- **Causa:** cada chamada abria um pedido e montava o arquivo na memória da API. Um token com a opção de titular podia ocupar a instância e guardar cópias iguais por 7 dias.
- **Solução:** limite por minuto, teto de exportações em andamento e reaproveitamento do pedido igual.
- **Onde:** Fase 67.

### Cópia feita durante a exclusão

- **Causa:** só a exportação da integração inteira esperava a exclusão. A de uma pessoa podia ler os dados antes da exclusão e ficar guardada por 7 dias.
- **Solução:** a exportação é recusada com 409 enquanto houver exclusão do mesmo titular.
- **Onde:** Fase 67.

### Exportação dizia quem aprovou

- **Causa:** o registro das decisões ia inteiro para o arquivo, com o id da conta de quem decidiu.
- **Solução:** o id sai, também dos arquivos já gravados, que são filtrados no download.
- **Onde:** Fase 67.

### Usuário final sem a conversa no Agno

- **Causa:** as sessões do usuário final eram procuradas só na tabela do Agno. Apagada a conversa por lá, os runs e as perguntas dele ficavam fora da consulta e da exclusão.
- **Solução:** os ids de sessão vêm também dos registros da API.
- **Onde:** Fase 67.

### Download da exportação fora da trilha

- **Causa:** a lista de leituras sensíveis cobria `/data-subjects/...`, e o arquivo sai por `/data-subject-requests/{id}/download`.
- **Solução:** os downloads da exportação e do comprovante entram, cada um numa linha, sem a janela de 10 minutos.

### Mensagens de canal e exclusões repetidas

A exportação e a exclusão consultam o remetente das mensagens. O pedido de exclusão impede o início de mensagens desse titular enquanto está pendente ou em execução. A verificação é repetida antes da chamada ao modelo para cobrir pedidos que chegam enquanto o agente está sendo montado. Se o titular já foi pseudonimizado e recebeu um orçamento mais recente, a exclusão mantém os limites mais recentes no pseudônimo.

A exclusão sinaliza as execuções dos canais e espera que elas terminem de gravar antes de apagar mensagens e sessões. Se a espera vencer, o pedido registra falha e pode ser repetido. Veja [o processamento dos canais](../08-conversas/README.md).

### Retenção e consumo

Na retenção automática, o consumo de competências encerradas passa a usar o pseudônimo do titular. O lançamento do mês corrente mantém a atribuição para preservar o teto por pessoa.

### O Agno não exclui por usuário

- **Causa:** o Agno só tem `delete_session`, por sessão, e não cobre todas as tabelas.
- **Solução:** exclusão por SQL numa transação, na ordem do `delete_session`, com os nomes das tabelas lidos do `PostgresDb`.
- **Onde:** #240, Fase 35.

### Token de integração lia dados de outros titulares

- **Causa:** a rota aceitava qualquer id, e o token podia pedir conversas de outras integrações e do painel.
- **Solução:** o token só pede o próprio `integration:<id>`.
- **Onde:** #285 e #289, Fase 43.

### Exportação ressuscitava dados apagados

- **Sintoma:** uma exportação já em andamento gravava o arquivo depois de a exclusão terminar.
- **Solução:** a gravação só acontece se o id ainda estiver no pedido; senão, `expired`.
- **Onde:** #289, Fase 43.

### Exclusão liberava o orçamento

Ver [módulo 10](../10-custo-e-orcamento/README.md#exclusão-do-titular-liberava-o-orçamento).

O limite por pessoa segue a mesma regra: a exclusão apaga o `person_key` dos meses fechados e mantém o do mês corrente, que é um hash sem o id. A retenção faz o mesmo com o que venceu.

### Pedido preso depois de um deploy

- **Causa:** a tarefa roda depois do 202 e não guarda o id para repetir.
- **Solução:** pedido parado há mais de 1 hora vira `failed`, e o aviso pede para refazer.
- **Onde:** #345, Fase 53.

### Atualização do Agno criou tabelas com `user_id`

- **Sintoma:** o Agno 3.2 trouxe métricas por usuário, que a exclusão não apagava.
- **Lição:** a cada atualização do Agno, reler quais tabelas têm `user_id`.
- **Onde:** #382.

### Consulta e exportação sem compactações e transcrições

- **Causa:** essas tabelas não têm `user_id`; a exclusão as apagava pela sessão, mas a consulta e a exportação não liam.
- **Solução:** as três operações usam a mesma lista de sessões do titular.
- **Onde:** #402.

### Exportação com diagnóstico cru

- **Solução:** sanitização também no download, para os arquivos antigos (#404), e `screened_tools` reduzido (#417).

### Retenção parava acima de 65 mil conversas

- **Sintoma:** com muito volume, a limpeza falhava a cada rodada e nada era apagado. A consulta, a exportação e a exclusão de um titular com muitas sessões tinham o mesmo limite.
- **Causa:** o `in_` do SQLAlchemy gasta um parâmetro por id, e o Postgres aceita 65535 por comando.
- **Solução:** `one_of` (`api/app/db.py`) manda a lista como um array só. Lista sem teto usa `one_of`, nunca `in_`.

### Aviso de prazo que nunca saía

- **Causa:** o pedido parado vira falha em 1 hora, e a busca do aviso de prazo só olhava pedido pendente ou em andamento.
- **Solução:** pedido que falhou e não foi refeito também conta.

### Arquivo e id que ficavam além do prazo

- **Causa:** o arquivo vencido só saía quando alguém abria a página, e a exportação interrompida mantinha o id em claro.
- **Solução:** o poller faz as duas limpezas.

### Quem apagava os próprios dados sumia da trilha

- **Causa:** a exclusão trocava o autor pelo pseudônimo mesmo com a conta ativa e em uso.
- **Solução:** o autor fica enquanto a conta existe. Quem já pediu a exclusão não repete o pedido: a remoção da conta tira o id da trilha e dos pedidos que a pessoa fez.

### Datas em dois formatos no Agno

- **Pegadinha:** o Agno grava época em segundos nas sessões e ISO 8601 nos traces. A retenção escolhe o formato pelo tipo da coluna.
- **Onde:** #341, Fase 52.

## 8. Limitações conhecidas

- **Backups e cópias do integrador** não são alcançados pela exclusão. Vale também para a trilha já enviada ao SIEM ([módulo 11](../11-acesso-e-seguranca/README.md#envio-contínuo-da-trilha)); o que ainda não saiu vai com o pseudônimo.
- **Uma pessoa com vários ids** (painel, WhatsApp, Slack): quem pede precisa saber os ids. A instância não descobre sozinha que dois ids são da mesma pessoa. A exceção é o telefone e o id da Meta no WhatsApp: pedir por um traz o outro ([módulo 08](../08-conversas/README.md#pessoa-sem-telefone-no-whatsapp)).
- **Quem abriu uma thread do Slack e sai** leva junto o histórico que o agente usava nela: as mensagens dos outros continuam na página Conversas, mas o agente recomeça sem contexto. Uma resposta que estava sendo preparada para outra pessoa naquele instante é cancelada.
- **Run em segundo plano com a fila durável desligada** (`BACKGROUND_QUEUE_DURABLE=false`) roda numa tarefa solta do Agno, sem a trava. O padrão é a fila ligada.
- **Run em outra réplica** não é cancelado pela exclusão, só esperado.
- **Refazer sem o id** depende de ainda haver dado com ele em claro. Usuário final de integração sem memória gravada só tem hash na instância: o painel pede o id.
- **Comprovante** relata o que a instância registrou. Não é assinado nem afirma conformidade com a lei.
- **Clientes finais de uma integração:** apagar `integration:<id>` apaga as conversas de todos os clientes daquela integração; a memória `integration:<id>:<end_user>` só sai pelo owner.
- **Visitante anônimo do chat do site** também só é achado pelo código da janela. O id some com a aba, e quem não o copiou não consegue pedir.
- **Visitante de link de teste** só é achado pelo código que a página mostrou a ele: sem conta, não há outro jeito de ligar a pessoa à conversa.
- **Pseudônimo e hash** são sha256 sem sal; um telefone é reversível por força bruta, e o hash fica para sempre no histórico de pedidos.
- **A exportação não é cópia integral:** diagnósticos saem mascarados e a trilha de ações da pessoa não entra.
- **Arquivo exportado** fica 7 dias no banco, só comprimido.
- **Retenção** depende do poller da suíte, roda uma vez por dia por processo e não cobre memórias (que têm prazo próprio), eval runs nem os pedidos.
- **"Sair" no canal** apaga tudo do número, em todos os canais do mesmo tipo, não só aquele atendimento.
- **Fora do código:** kit de LGPD (COM-01) e uso aceitável (COM-11) existem só como minutas em `docs/legal/`, dependem de advogado; não há encarregado (DPO) definido nem link de política de privacidade no login.

Com `CONVERSATION_RETENTION_DAYS` configurado, a retenção também expira os detalhes das suítes encerradas. As entradas, respostas e justificativas antigas são removidas. Vereditos, tempos, tokens e custos continuam no histórico. O prazo dos backups é administrado separadamente.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `api/tests/test_data_subjects.py` | Consulta só do titular, exportação sem dado de outro, arquivo vencido some, exclusão mantém as métricas, prazo, avisos uma vez, exportação não grava depois da exclusão, pedido interrompido |
| `api/tests/test_titular_auditoria.py` | Exclusão espera run, stream, workflow, página fechada e retomada; run novo recusado; trava refeita se a conexão cai; exportação recusada durante a exclusão e sem quem aprovou; conversa já apagada no Agno |
| `api/tests/test_evals_titular.py` | Exclusão completa e isolada sem mudar números; id com aspas e ponto e vírgula; compactações na exportação |
| `api/tests/test_titular_por_token.py`, `test_evals_titular_por_token.py` | Token sem a opção não pede; só os próprios pedidos; usuário pede os próprios dados |
| `api/tests/test_titular_varios_ids.py` | Id inválido apontado, falha parcial, refazer só o que falta e uma vez só, token sem brecha pela lista, comprovante estável e sem o id, pedido anterior à migração |
| `api/tests/test_titular_e_trilha.py` | Volume acima do limite do Postgres, autor da conta ativa, prazo de pedido que falhou, arquivo e id limpos pelo poller |
| `api/tests/test_retencao.py` | Apaga o vencido e mantém as métricas; desligada por padrão; lote OTLP não volta |
| `api/tests/test_runtime_privacy.py`, `test_viewer_sem_conteudo.py` | Logs, OTLP, Postgres e SSE filtrados; leitor sem conteúdo |
| `api/tests/test_link_de_teste.py` | Visitante exporta e apaga só a própria conversa, exclusão no meio de uma resposta e retenção |
| `web/src/test/data-subjects.test.tsx`, `titular-token.test.tsx` | Exclusão só com os ids digitados; vários ids; refazer; conferir o comprovante; origem e prazo; Meus dados com o e-mail |
