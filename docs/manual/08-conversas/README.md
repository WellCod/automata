---
tags: [módulo, conversas, memória, canais]
adrs: [0019, 0025, 0035, 0044, 0045, 0051, 0054, 0060, 0061]
---

# 08 · Conversas

[← Mapa](../00-mapa.md) · usa [01 · Agentes](../01-agentes/README.md) e [02 · Times](../02-times/README.md)

## 1. O que é

Este módulo cobre tudo o que faz um agente **conversar** em vez de responder mensagens soltas:

- **Memória da conversa.** O agente leva ao modelo as últimas 5 trocas da mesma conversa. Quando a conversa fica grande, pode **compactar**: as trocas antigas viram um resumo.
- **Memória do usuário.** Opcionalmente, o agente lembra fatos sobre a pessoa de uma conversa para outra ("prefere ser atendido por e-mail"). Cada agente só lê o que ele mesmo guardou, os dados pessoais são mascarados antes de gravar e a memória vence num prazo.
- **Canais.** Um agente, time ou workflow publicado atende no **WhatsApp**, no **Slack** e no **chat do site** da empresa. Cada pessoa vira uma conversa com histórico e memória próprios.
- **Atendente.** Quando o cliente pede uma pessoa, quando o agente decide transferir ou quando uma ferramenta espera aprovação, a conversa vai para a fila **Conversas**, onde alguém da equipe assume e responde pelo próprio canal.

No WhatsApp, o owner pode ligar a **transcrição de áudio**: a mensagem de voz vira texto e segue como qualquer outra. E o atendente pode mandar um **modelo de mensagem** aprovado na Meta quando a janela de 24 horas fecha.

Na primeira mensagem do canal, o cliente é avisado de que fala com uma IA. Escrevendo "SAIR", a conversa acaba e os dados dele são apagados.

## 2. Que problema resolve

- **"Qual era mesmo o meu pedido?"** Sem histórico, cada mensagem chegava sozinha ao modelo, e o agente não sabia do que se falava duas mensagens antes.
- **Conversa longa demais.** Levar tudo ao modelo encarece cada turno; cortar perde o começo. O resumo mantém o essencial.
- **Repetir tudo a cada atendimento.** A memória do usuário evita perguntar de novo o que o cliente já disse na semana passada.
- **O cliente está no WhatsApp**, não no painel. O canal leva o agente até lá.
- **Nem tudo o agente resolve.** A passagem para uma pessoa evita o cliente preso num robô.

## 3. Como usar

### Memória e compactação

1. Na configuração do agente, abra **Conversa** e ligue a **compactação** se as conversas forem longas. Ajuste o limite (padrão 16 mil tokens), quantos turnos recentes ficam inteiros e, se quiser, um modelo mais barato para o resumo.
2. Em **Memória do usuário**, ligue, escreva o que vale guardar e escolha o prazo (30, 90, 180 ou 365 dias).
3. O owner vê e apaga as memórias na aba **Memória** do agente. Cada pessoa vê e apaga as próprias em **Minhas memórias**.

### Canal

1. Publique o agente, o time ou o workflow.
2. Em **Canais** (owner), clique em **Novo canal**, escolha WhatsApp ou Slack, cole as credenciais do provedor e escolha quem responde.
3. Ajuste a passagem para atendente (palavras como "atendente" e "humano", e a mensagem), o aviso de primeiro contato e as palavras de saída.
4. Clique em **Testar** para conferir a credencial sem mandar mensagem.
5. No provedor, aponte o webhook para `https://<painel>/hooks/channels/<id do canal>`.

### WhatsApp sem conta na Meta

O simulador atende o canal no lugar da Meta e dá uma tela para escrever como cliente. Só existe no ambiente de desenvolvimento.

1. Suba com `just dev-whatsapp`, ou ponha `WHATSAPP_API_URL=http://whatsapp-simulator:9020` no `.env` e acrescente `--profile simulator` ao comando de desenvolvimento.
2. Abra `http://localhost:9020`. A tela mostra as credenciais fixas do número simulado.
3. No painel, crie o canal de WhatsApp com elas e escolha um token de verificação qualquer. **Testar** responde com o número "(simulador)".
4. Na tela do simulador, cole o endereço do webhook que o canal mostra e o mesmo token.
5. Crie um cliente, com ou sem telefone visível, e escreva.

Em cada cliente dá para escolher o que acontece com as respostas (lidas, só entregues, falham depois, recusadas na hora), fechar a janela de 24 horas e reagir a uma mensagem. A conta simulada tem um modelo aprovado, `pedido_a_caminho`.

### Chat no site

Em **Novo canal**, escolha **Chat no site**: endereços do site, aparência, limites e teto do mês. Salve e cole o trecho nas páginas. O passo a passo, com o CSP e a identificação de quem fez login, está em [`docs/chat-no-site.md`](../../chat-no-site.md).

### Áudio no WhatsApp

1. A API precisa da `OPENAI_API_KEY`. Sem ela, a opção não aparece.
2. Em **Canais**, edite o canal e escolha o modelo em **Transcrição de áudio**. Vem desligada: quem manda áudio recebe o pedido para escrever.
3. Mantenha a mensagem de primeiro contato. A frase que avisa da transcrição sai junto dela; sem a mensagem, ninguém é avisado.

### Modelos de mensagem

1. Crie o modelo no Gerenciador do WhatsApp e espere a aprovação da Meta.
2. Em **Canais**, preencha o **ID da conta do WhatsApp Business**. O token do canal precisa da permissão `whatsapp_business_management`. **Testar credencial** confere a leitura.
3. Em **Conversas**, assuma a conversa. Com a janela fechada, a caixa de texto dá lugar ao seletor: escolha o modelo, preencha as variáveis, confira a prévia e envie.

### Avaliação pelo cliente

O cliente avalia reagindo com 👍 ou 👎 à resposta do agente. No WhatsApp não há o que configurar. No Slack, dê ao app o escopo `reactions:read` e assine os eventos `reaction_added` e `reaction_removed`.

### Atender

1. Em **Conversas**, as conversas aparecem por estado: com o agente, com uma pessoa, encerradas.
2. **Assumir** tira o agente da conversa. **Responder** manda pelo canal. **Devolver ao agente** ou **Encerrar** fecham o atendimento.

3. O owner tem na conversa o link **Versão, custo e avaliação**, que abre a [conversa inteira](../09-execucao-e-observabilidade/README.md#conversa-inteira) pelos turnos do agente.

## 4. Como funciona por dentro

### Histórico

O agente e o líder do time recebem `add_history_to_context=True` com `num_history_runs=5`. O padrão do Agno é desligado, e o histórico só funciona com o banco que o `AgentFactory` injeta. A sessão é identificada pelo `session_id`, gerado antes da factory numa conversa nova ([módulo 01](../01-agentes/README.md)).

### Compactação

A seção `conversation` do payload vira o `Compaction` do Agno. Acima do limite, os turnos antigos viram um resumo **só na mensagem ao modelo**; a sessão gravada fica inteira. Com a compactação ligada, a janela vai até o limite e o corte de 5 turnos deixa de valer. O resumo usa o modelo escolhido, sem raciocínio estendido, e o custo entra no run pelo preço desse modelo.

O time não compacta: o `Team` do Agno não tem compactação.

### Memória do usuário

```mermaid
flowchart LR
    R["Run com usuário"] --> M["AgentMemoryManager<br/>lê pelo par usuário + dono"]
    M --> C[Contexto do modelo]
    C --> X["Captura de fatos<br/>depois de cada run"]
    X --> DB["MaskingDb<br/>mascara dado pessoal"] --> T[("agno_memories")]
```

- **Dono** da memória: o `agent_id` do agente ou o `team_id` do time. O `AgentMemoryManager` sobrescreve a leitura do Agno, que só filtra por usuário, para ler pelo par usuário + dono, e fixa o usuário da memória na montagem do agente.
- **Quem é o usuário:**

  | Origem do run | Usuário da memória |
  |---|---|
  | Painel | O próprio usuário |
  | Token de integração | `integration:<id>:<end_user>`, com o `end_user` mandado pelo integrador; sem ele, sem memória |
  | Canal | O remetente da mensagem |
  | Sem usuário, suíte, comparação de versões, membro de time, etapa de workflow | Sem memória |

- **Captura:** depois de cada run. Uma regra fixa proíbe guardar documento, cartão, senha, dado bancário e saúde; as instruções do agente somam a ela.
- **Máscara:** `MaskingDb` mascara dado pessoal antes de gravar, com os padrões próprios do agente.
- **Retenção:** o poller apaga, de hora em hora, as memórias sem atualização há mais que o prazo da versão vigente.

### Mensagem de um canal

```mermaid
flowchart TB
    P[WhatsApp ou Slack] --> W["Painel /hooks/channels/{id}<br/>repassa o corpo cru"]
    W --> H["API channel_hooks<br/>assinatura, 256 KB, 300/IP"]
    H --> G["accept: grava a mensagem"]
    G -->|200 depois de gravar| P
    G --> S["process em background"]
    S --> D{Pedido ou estado}
    D -->|SAIR| E[Fecha e apaga os dados]
    D -->|pede atendente| HO[Passa para atendente]
    D -->|acima do limite| L[ignored]
    D -->|com atendente| F[Espera a pessoa]
    D -->|com o agente| Q["drain: um turno por vez<br/>na conversa"]
    Q --> A["answer: agente, time ou workflow<br/>session_id = conversa"]
    A -->|chegou mais mensagem| Q
```

1. A API não tem porta publicada, então o webhook entra pelo painel, que repassa o corpo cru e os cabeçalhos de assinatura.
2. A API confere a assinatura (WhatsApp por `X-Hub-Signature-256`; Slack `v0`, com no máximo 5 minutos), extrai as mensagens, **grava** e só então responde 200. O agente roda depois, em segundo plano. Evento de outro número do mesmo app da Meta é ignorado, e aviso da Meta (`type: system`, como a troca de número) não é respondido. No WhatsApp, a pessoa é reconhecida pelo telefone ou pelo id que a Meta dá a ela ([sem telefone](#pessoa-sem-telefone-no-whatsapp)).
3. Cada mensagem usa uma chave de deduplicação. No Slack, eventos `message` e `app_mention` com o mesmo canal e horário da mensagem contam uma vez.
4. "SAIR" e o pedido de atendente são reconhecidos na entrada, na frente do limite e da fila: valem mesmo com o agente respondendo, e a resposta que estava a caminho é descartada. Num webhook com várias mensagens, o pedido é tratado primeiro. São atendidos na hora até 5 pedidos por hora de cada pessoa; os seguintes ficam gravados e o poller os cumpre a partir de 2 minutos, várias saídas num pedido de exclusão só. Depois vêm os limites de 20 por minuto e 200 por dia por remetente; mídia recebe um aviso de "só texto", menos o áudio com a [transcrição ligada](#áudio-vira-texto).
   - **Fila por conversa.** A tabela de mensagens é a fila. Uma conversa tem uma resposta por vez, entre réplicas (trava do Postgres), e as mensagens seguidas da mesma pessoa que chegaram enquanto o agente pensava viram um turno só, na ordem. Cada processo responde até `CHANNEL_MAX_CONCURRENT` (8) conversas ao mesmo tempo, e um canal sozinho ocupa no máximo três quartos disso (6); o resto espera. Se uma pessoa assumir durante a espera, o agente não roda.
   - **Aviso de IA.** Sai antes da primeira resposta, seja ela do agente, do "só texto" ou da passagem para atendente. Se o provedor recusar, sai na próxima.
5. O agente é montado com canário, a memória do remetente e a sessão da conversa. Com a passagem ligada, ganha a ferramenta `transferir_para_atendente`. Se uma pessoa da equipe já falou nesta conversa, as últimas 20 falas dela entram no contexto do agente, com dado pessoal mascarado.
6. A resposta passa pela máscara de dados. Se a conversa mudou de estado enquanto o agente pensava, a resposta não sai.
7. O run pausado por confirmação de ferramenta passa a conversa ao atendente: não há como aprovar pelo canal.
8. Mensagem presa (API caiu depois do 200): o poller retoma a partir de 2 minutos, com `SKIP LOCKED`; depois de 1 hora vira falha, menos o pedido de saída ou de atendente, que é cumprido. Por isso toda mensagem tratada sai de `received`: `answered` (o agente respondeu), `attendant` (ficou para uma pessoa), `ignored` com o motivo, `review` (espera uma revisão humana) ou `failed`.
9. O WhatsApp aceita o envio e pode recusar a entrega depois. O webhook de status marca a mensagem como `failed` com o motivo, e o atendente vê na conversa.

### Pessoa sem telefone no WhatsApp

Quem tem nome de usuário no WhatsApp pode esconder o telefone da empresa. A mensagem chega só com o id da pessoa naquela empresa (BSUID, como `BR.1349…`), que a Meta manda sempre.

- `whatsapp_identity` guarda uma linha por BSUID, com o telefone quando ele aparece e a **chave da pessoa**: a primeira identidade vista. É ela que vem depois de `whatsapp:` no `user_id` e na conversa, e não muda. Assim a conversa e a memória continuam quando o telefone some ou aparece.
- A resposta usa o que a última mensagem trouxe: `to` com o telefone, ou `recipient` com o id.
- Consulta, exportação e exclusão do titular alcançam as duas identidades, seja qual for a informada. "SAIR" também. A ligação sai na exportação, é apagada na exclusão e vence com a retenção.

### Simulador do WhatsApp

`WHATSAPP_API_URL` troca a origem da Graph API nas quatro chamadas do canal (envio, teste, modelos e consulta da mídia). O endereço recebe o token e o texto das conversas, então a API **não sobe** com ele fora de `APP_ENV=development`. O host dele sai sem a conferência de rede interna, e só no cliente do canal: MCP, webhooks e conectores seguem barrados.

O simulador é um processo à parte, com tudo em memória. Assina os eventos como a Meta, manda um por segundo e segue os formatos da referência de 2026-12-30: quem esconde o telefone não aparece com ele em campo nenhum, e o evento de falha vai sem `contacts`. Ele só manda webhook para `/hooks/channels/<id>` da API do próprio compose.

### Áudio vira texto

```mermaid
flowchart LR
    A[Áudio gravado<br/>só o id da mídia] --> N[Aviso da transcrição<br/>se ainda não saiu]
    N --> B{Orçamentos}
    B -->|estourado| X[ignored, com aviso]
    B --> D["Download da Meta<br/>2 MB, 5 min, ogg"]
    D --> T["OpenAI<br/>custo gravado"]
    T --> M[Texto na mensagem<br/>volta a received]
    M --> Q[Pedidos e fila de sempre]
    D -->|falha| O["ignored + só texto"]
    T -->|falha| O
```

- Nada disso roda no webhook. A mensagem fica `transcribing`, e o que a pessoa escreve depois espera o texto do áudio, para a resposta sair na ordem.
- O áudio só existe na memória do processo. O id da mídia, que daria acesso a ele na Meta, sai da mensagem no fim. A conversa mostra **Áudio transcrito**.
- "Sair" e "atendente" ditos no áudio valem como escritos. Com uma pessoa atendendo, o áudio também é transcrito.
- O token do canal só vai para `lookaside.fbsbx.com`, por HTTPS, e redirecionamento é recusado.
- A chamada à OpenAI é marcada antes de sair. Se a API cair ali, a retomada pede que a pessoa escreva, em vez de pagar de novo.

### Janela de 24 horas e modelos

A API calcula a janela da hora em que a pessoa mandou a última mensagem. `free_text_allowed` na conversa diz à tela o que mostrar, e `reply` fora da janela dá 409. Se a Meta recusar por janela antes disso, a nossa fecha junto até a próxima mensagem. O Slack não tem janela.

O modelo é relido da Meta a cada envio, e as variáveis são conferidas contra essa definição. Formato que não sabemos preencher (mídia no cabeçalho, botão com variável, código de acesso, carrossel) aparece desabilitado com o motivo. A mensagem é gravada como `sending` antes de sair, com o `request_id` da tela, e o segundo clique encontra essa linha. O agente não tem caminho até o envio de modelo.

### Workflow com revisão humana

1. O run para na revisão. A mensagem fica em `review`, a pessoa recebe um aviso de que a resposta depende de uma conferência, e a pendência aparece em **Aprovações**. A conversa continua com o agente: mensagem nova começa outro run.
2. Quem retoma o run tenta entregar na hora. O poller confere a cada minuto as mensagens em `review` cujo run já saiu da pausa, então a decisão pode chegar em qualquer réplica.
3. A trava da conversa e a troca de `review` por `processing` deixam só uma entrega acontecer.

| Desfecho | O que a pessoa recebe |
|---|---|
| Aprovado, com ou sem edição | A resposta do workflow |
| Recusado com "encerra o fluxo" | Que a equipe não seguiu com a resposta |
| Prazo vencido | Que a conferência não saiu a tempo |
| Cancelado | Que o pedido foi cancelado |
| Erro, ou run que não chegou ao banco em 1 hora | O aviso de falha |

Com uma pessoa da equipe na conversa, nada disso sai: a resposta fica registrada com o motivo. Um titular em exclusão também não recebe.

O workflow tem 300 segundos por mensagem, contra 90 do agente, e não ganha a ferramenta `transferir_para_atendente`: a passagem é pela palavra do cliente ou por quem assume no painel.

### Conversas sem atendente

Cada mensagem do cliente e cada passagem para atendente marcam o dia da conversa em `channel_activity`. A página **Resultados** conta dali as conversas que o agente levou sozinho ([módulo 09](../09-execucao-e-observabilidade/README.md#resultados)).

### Reação vira avaliação

A reação é lida à parte das mensagens (`whatsapp_reactions`, `slack_reactions`) e vai direto para `run_feedback` ([módulo 09](../09-execucao-e-observabilidade/README.md)). Não entra na conversa, não chama o agente e não gasta modelo.

- **De quem:** só da pessoa que fez a pergunta. Numa thread do Slack, a reação de outro participante é ignorada.
- **Em quê:** só na resposta do agente, achada pelo id que o provedor devolveu no envio. No Slack o canal também precisa bater.
- **WhatsApp:** há uma reação por mensagem. Outro emoji ou a retirada, que chega sem o campo `emoji`, desfazem a nota.
- **Slack:** as reações convivem. Vale a última entre 👍 e 👎; os outros emojis não contam, e tirar um polegar só desfaz a nota que ele deu.
- **Repetição e ordem:** a hora do evento na origem decide. O evento repetido ou atrasado não troca um mais novo; a reação retirada fica gravada sem nota para o reenvio da antiga não a trazer de volta.

### Chat do site

O canal `web` usa a mesma fila, o mesmo aviso, a mesma passagem e a mesma palavra de saída. Só as pontas mudam: a mensagem entra por `/widget/{canal}`, e a entrega é a própria página buscar.

```mermaid
flowchart LR
    S["Site do cliente<br/>widget.js"] -->|iframe| P["Painel<br/>/widget/{canal}"]
    P -->|"site no Referer"| A["API<br/>/widget/{canal}"]
    A -->|"prova de 1 h"| P
    P -->|"mensagem"| A
    A --> Q[Fila dos canais]
    Q --> D[(Conversa no banco)]
    D -->|"a página busca"| P
```

- **Origem:** o painel lê no `Referer` em que site a página abriu, a API confere na lista e devolve uma prova cifrada de 1 hora. Abrir a sessão exige a prova, e a lista é conferida de novo ali. O `frame-ancestors` da página traz só os sites do canal.
- **Quem é a pessoa:** `web:<canal>:v:<sorteado>` é anônimo, e `web:<canal>:u:<id do site>`, identificado. O sorteio é da API, e o `u` só sai de uma assinatura conferida: um não vira o outro.
- **Credencial:** vale 12 horas, só o hash fica em `widget_visitor`, e viaja num cabeçalho. A página a guarda no `sessionStorage` do `iframe`.
- **Memória** só para o identificado.
- **O que a página mostra:** mensagens do visitante, do agente e do atendente. Motivo interno, modelo e erro ficam na API. Nome do atendente também.
- **Busca das respostas:** a cada 2 segundos esperando, 3 com atendente e 15 parada. Fechada ou em segundo plano, para.
- **Limites e teto:** [módulo 10](../10-custo-e-orcamento/README.md#teto-do-chat-do-site).

### Limite por remetente

O canal pode ter um limite de gasto por pessoa no mês. Quem passa dele recebe uma frase sem valores, e o resto do canal segue atendendo ([módulo 10](../10-custo-e-orcamento/README.md#limite-por-pessoa)).

### Atendente

`/api/v1/conversations` exige `conversations:handle` (owner e editor). A fila "Com atendente" começa por quem espera há mais tempo. A conversa tem um dono: quem responde primeiro fica com ela, e outra pessoa recebe 409 até usar **Assumir no lugar**. Assumir põe a conversa em `human`; a resposta vai para o destino da última mensagem do cliente e é gravada como `attendant:<id>`. Cada ação entra na trilha de auditoria.

Cliente esperando além de `PENDING_ALERT_MINUTES` (15 por padrão) gera o aviso `conversation.waiting` para os destinos que o assinam em **Alertas**, uma vez por espera ([ADR-0049](../../adr/0049-prazo-e-aviso-de-pendencia.md)). A espera começa na primeira mensagem depois da última resposta que saiu.

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Histórico, compactação, dono da memória | `api/app/agents/factory.py` (`HISTORY_RUNS`, `compaction_for`, `memory_owner`) |
| Memória: leitura, máscara, captura | `api/app/agents/memory.py` |
| Retenção e rotas de memória | `api/app/agents/memory_admin.py`, `api/app/routers/memories.py` |
| Schemas | `api/app/schemas/config.py` (`ConversationSettings`, `MemorySettings`) |
| Canal: provedores e envio | `api/app/channels/providers.py` |
| Simulador da Cloud API (desenvolvimento) | `api/scripts/whatsapp_simulator/` (`server.py`, `page.html`) |
| Canal: processamento, passagem, saída | `api/app/channels/service.py` |
| Canal: resposta depois da revisão | `api/app/channels/reviews.py` |
| Dias de conversa e atendente | `api/app/channels/activity.py`, `api/app/models/channel_activity.py` |
| WhatsApp: telefone e id da mesma pessoa | `api/app/channels/identity.py` |
| Canal: áudio até o texto | `api/app/channels/audio.py` (Meta, OpenAI, duração, orçamento), `voice.py` (fila) |
| Canal: janela de 24 horas e modelos | `api/app/channels/window.py`, `templates.py` |
| Chat do site: sessão, origem e identidade | `api/app/widget/visitors.py`, `api/app/models/widget.py`, `api/app/schemas/widget.py` |
| Chat do site: conversa, titular e rotas | `api/app/widget/chat.py`, `subject.py`, `api/app/routers/widget_public.py` |
| Chat do site: script e página | `web/public/widget.js`, `widget-chat.js`, `widget-chat.css`, `web/src/app/widget/[id]/route.ts`, `site-chat-settings.tsx` |
| Reações como avaliação | `api/app/channels/reactions.py`, `api/app/feedback.py` |
| Webhook, cadastro e fila do atendente | `api/app/routers/channel_hooks.py`, `channels.py`, `conversations.py` |
| Modelos e migrations | `api/app/models/channel.py`; `0058` (canais), `0060` (aviso e saída), `0091` (áudio e modelos), `0093` (chat do site), `0094` (identidade do WhatsApp) |
| Painel | `conversation-editor.tsx`, `memory-editor.tsx`, `memories-panel.tsx`, `template-sender.tsx`, `web/src/app/{canais,conversas,minhas-memorias}/`, `web/src/app/hooks/channels/[id]/route.ts` |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0019](../../adr/0019-compactacao-de-conversa.md) | Compactação opcional por agente, com 16 mil tokens de padrão | Ligar para todos; aumentar o histórico; o limite de 150 mil do Agno |
| [0025](../../adr/0025-memoria-do-usuario.md) | Memória opcional, lida pelo par usuário + agente, mascarada antes de gravar, com prazo | Memória compartilhada; memória pela ferramenta do modelo; mascarar só na exibição |
| [0035](../../adr/0035-memoria-e-conversa-em-time.md) | Memória no time por `team_id`; modelo próprio do resumo | Memória por membro; dividir entre agente e time |
| [0044](../../adr/0044-canais-de-conversa-e-atendente.md) | Canal próprio por cadastro, webhook assinado, sessão = conversa, passagem para atendente | Interfaces do Agno (agente fixo no boot, credencial no ambiente); helpdesk externo |
| 0051 (Fase 60) | A tabela de mensagens é a fila, com uma resposta por vez em cada conversa e teto por processo | Fila do Agno no Redis (opcional na instância); uma conexão do pool por resposta |
| [0057](../../adr/0057-workflow-para-fora-e-webhook-de-saida.md) | Workflow no canal, com aviso na revisão e entrega a partir do banco | Só quem pausou entrega; passar para atendente toda revisão |
| [0060](../../adr/0060-widget-de-chat.md) | Chat do site como canal, num `iframe`, com a credencial em cabeçalho | Desenhar o chat na página do cliente; cookie de terceiros |
| [0061](../../adr/0061-audio-e-modelos-no-whatsapp.md) | Transcrição opcional por canal; modelo aprovado enviado só pelo atendente | Transcrever sempre; criar modelo pelo painel |
| [0045](../../adr/0045-prontidao-para-o-primeiro-cliente.md) | `end_user` no token de integração; aviso de IA e palavra de saída | — |

## 7. Problemas e bugs que resolvemos

### Canal desligado continuava respondendo a fila

- **Sintoma:** o owner desligava o canal no meio de um abuso, e as mensagens que esperavam vaga ainda chamavam o modelo, usavam ferramentas e eram respondidas.
- **Causa:** o canal era lido uma vez, ao receber a mensagem. Depois da espera, só a situação da conversa era conferida.
- **Solução:** canal e agente são lidos de novo quando a mensagem sai da fila, também na transcrição de áudio. Com o canal desligado, ela fica `cancelled`. O "SAIR" pendente é cumprido mesmo assim.
- **Onde:** Fase 67.

### O bot do Slack mencionava o canal inteiro a pedido de alguém

- **Sintoma:** quem fizesse o agente repetir `<!channel>` ou `<https://...|rótulo>` conseguia uma menção geral, ou um link com nome falso, em nome do bot da empresa.
- **Causa:** o texto do modelo ia ao Slack sem escapar `&`, `<` e `>`, que lá são comandos.
- **Solução:** o envio escapa os três, e o corte de tamanho não parte um escape. A entrada desfaz o escape que o Slack aplica, para o agente ler `<` e não `&lt;`.
- **Onde:** Fase 67.

### Sessão aberta durante a troca da chave de identificação

- **Causa:** a sessão era gravada depois de conferir a assinatura com a chave antiga, e a troca só encerrava as que já enxergava. Uma sessão no meio do caminho valia por até 12 horas.
- **Solução:** a entrada identificada prende a linha do canal antes de ler a chave, e a troca espera por ela. A linha é presa antes de apagar as sessões vencidas, para as duas não se travarem.
- **Onde:** Fase 67.

### Um canal cheio parava os outros

- **Sintoma:** algumas conversas longas num canal deixavam WhatsApp, Slack e chat do site esperando, até a mensagem vencer sem resposta.
- **Causa:** as vagas de resposta do processo eram uma fila só para todos os canais.
- **Solução:** cada canal tem a própria parte, menor que o total, e espera por ela antes de disputar a vaga comum. Resposta, transcrição e entrega depois da revisão usam a mesma conta (`slot`).
- **Onde:** Fase 67.

### "SAIR" repetido enchia a lista de titulares

- **Sintoma:** uma pessoa mandando "SAIR" em sequência no WhatsApp ou no Slack criava um pedido de exclusão por mensagem. Alternado com o pedido de atendente, também disparava avisos às integrações.
- **Causa:** os dois pedidos passam na frente do limite de mensagens, de propósito, e não tinham limite próprio.
- **Solução:** acima de 5 por hora, o pedido espera a retomada. Nenhum é descartado: a saída precisa ser sempre cumprida.
- **Onde:** Fase 67.

### Um anônimo gastava o dia inteiro do chat do site

- **Sintoma:** todos os visitantes recebiam "limite de hoje" com uma pessoa só conversando.
- **Causa:** o anônimo abre outra sessão quando quer, e o limite por visitante recomeça. Só sobrava o do canal, que é de todos.
- **Solução:** os anônimos de uma mesma rede usam até um quarto do limite diário do canal.
- **Onde:** Fase 67.

### Mensagem do WhatsApp sem telefone sumia

- **Sintoma:** quem tem nome de usuário e não mostra o telefone escrevia e nunca recebia resposta. Nada aparecia em Conversas nem no log, e a Meta recebia 200.
- **Causa:** o canal lia a pessoa só em `messages[].from`, que a Meta deixou de garantir, e pulava em silêncio a mensagem sem ele.
- **Solução:** a pessoa vem do telefone ou do BSUID (`from_user_id`), ligados em `whatsapp_identity`. Mensagem sem nenhum dos dois ainda é pulada, mas com aviso no log.
- **Onde:** `api/app/channels/identity.py` e `_whatsapp_person`, em `api/app/channels/providers.py`; `test_whatsapp_sem_telefone.py`.

### Visitante do site com id enorme e resposta com asteriscos

- **Sintoma:** em Conversas, o atendente via `web:<canal>:v:<código>` no lugar do nome, e o visitante lia `**Troca e devolução**` com os asteriscos.
- **Causa:** a tela mostrava o id cru, e o chat do site e o link de teste tratavam a resposta do modelo só como texto.
- **Solução:** a lista mostra "Visitante" e o começo do código (ou o id que o site informou), com o id inteiro na conversa aberta, que é o que a página Titulares pede. As duas páginas públicas aplicam só o negrito; o resto da marcação e qualquer HTML continuam como texto. No WhatsApp e no Slack, o envio troca `**texto**` por `*texto*`, que é o negrito deles; o texto gravado não muda.
- **Onde:** `personLabel` em `web/src/lib/api/channels.ts`, `web/public/widget-chat.js`, `web/src/components/share-chat.tsx` e `_single_star_bold`, em `api/app/channels/providers.py`.

### Erro interno do modelo enviado como resposta

- **Sintoma:** com o provedor do modelo fora do ar, a pessoa recebia no WhatsApp ou no Slack o texto do erro, e não o aviso para tentar de novo.
- **Causa:** o Agno não levanta exceção quando o modelo falha: devolve o erro como texto do run, e o canal o tratava como resposta.
- **Solução:** run que termina em erro vira o aviso de falha, em agente, time e workflow. A mensagem de guardrail e a de orçamento continuam saindo, porque são escritas para quem lê.
- **Onde:** `_answer`, em `api/app/channels/service.py`, com teste nos três canais.

### Rajada de mensagens respondida fora de ordem

- **Sintoma:** quem escrevia "oi", "meu pedido" e "é o 4421" recebia três respostas, às vezes trocadas, e cada uma sem ver as outras.
- **Causa:** cada mensagem rodava o agente por conta própria, ao mesmo tempo, na mesma sessão. O número de conexões com o banco também crescia com a rajada.
- **Solução:** uma resposta por vez na conversa, com o que chegou no meio junto num turno só, e teto de respostas por processo.
- **Onde:** Fase 60.

### Turno com várias mensagens respondido de novo

- **Causa:** só a primeira mensagem do turno guardava que o modelo já tinha sido chamado. Se a API caísse ali, a retomada tratava as outras como não vistas e respondia de novo.
- **Solução:** a marca (`meta.model_started`) vai em todas as mensagens do turno, e a queda vira falha para o turno inteiro.
- **Onde:** Fase 60.

### Recomeçar a conversa do site abria uma página negada

- **Sintoma:** no chat do site, "Começar outra conversa" mostrava uma página de erro. Só aparecia num navegador de verdade, não no jsdom.
- **Causa:** o botão recarregava a página do `iframe`. Recarregada por dentro, ela não manda o `Referer` do site, que é a prova de onde abriu, e o painel a negava.
- **Correção:** a página pede ao script do site que recrie o `iframe` (`automata:open`).

### Erro do provedor mostrado ao visitante do site

- **Sintoma:** com o modelo fora do ar, o visitante lia o texto interno do erro.
- **Causa:** o Agno termina o run com `status = error` e põe a mensagem do erro no conteúdo. O bloqueio de guardrail termina igual, com um texto que é para o visitante.
- **Correção:** no canal do site, o run com erro só vira resposta se o tracking o gravou como `blocked`; senão sai o aviso de falha.

### Canal parado sem ninguém saber

- **Sintoma:** com o token do provedor vencido, os clientes ficavam sem resposta e nada aparecia fora da conversa.
- **Solução:** a **Caixa de entrada** lista os canais com envio recusado nas últimas 24 horas e nenhum aceito depois. A partir de 3 recusas sai o aviso `channel.failing`, um por dia. A janela de 24 horas do WhatsApp não conta: é regra da conversa.
- **Onde:** `api/app/channels/health.py`, Fase 60.

### "Sair" que não era obedecido

- **Causa:** o limite por minuto vinha antes da palavra de saída; no Slack, "@app sair" chegava com a menção no texto; e a retomada mandava ao agente um "sair" que tinha ficado preso.
- **Solução:** o pedido é reconhecido ao gravar, fica na mensagem (`meta.command`) e é cumprido antes do limite e também na retomada. A menção no começo do texto é retirada.
- **Onde:** Fase 60.

### Reação do WhatsApp respondida com "só entendo texto"

- **Causa:** a reação chega na mesma lista das mensagens, com `type: "reaction"`, e todo tipo sem texto virava mensagem vazia.
- **Solução:** a reação saiu da leitura de mensagens e virou avaliação.
- **Onde:** Fase 62.

### Aviso de IA que nunca saía

- **Causa:** a conversa era marcada como avisada ao gravar a mensagem. Se a primeira fosse um áudio ou o envio falhasse, o aviso se perdia.
- **Solução:** o aviso é reservado na hora de enviar e liberado de novo quando o envio falha.
- **Onde:** Fase 60.

### Agente que esquecia o que o atendente combinou

- **Causa:** as falas da pessoa ficam na tabela do canal, e o histórico do agente só tem os turnos dele.
- **Solução:** as falas entram no contexto do agente quando a conversa volta para ele. As do cliente durante o atendimento ficam de fora: texto de terceiro não ganha peso de instrução.
- **Onde:** Fase 60.

### Saída em threads compartilhadas

A pessoa que abriu a thread pode encerrar a conversa. A saída de qualquer uma apaga só as mensagens dela e as respostas dadas a ela, e preserva as dos outros ([módulo 12](../12-privacidade-e-lgpd/README.md#exclusão)). A retomada espera o prazo de processamento e só assume uma mensagem sem worker ativo. Se a chamada ao modelo já havia sido admitida, uma execução interrompida vira falha e precisa de uma nova mensagem para ser refeita.

Durante uma exclusão pendente ou em execução, o canal pausa a admissão de mensagens do titular, inclusive as que já estavam na fila. A exclusão aguarda a montagem do agente, a execução e as gravações do worker. Se a espera ultrapassar dois minutos, o pedido fica como falha e pode ser repetido. Isso preserva os dados até que seja seguro apagar.

### Resposta do atendente sem destinatário na thread do Slack

- **Sintoma:** a resposta a um participante aparecia na exportação de quem abriu a thread, e não na dele.
- **Causa:** a mensagem do atendente era gravada sem dizer a quem respondia, e sem isso ela conta como de quem abriu.
- **Solução:** grava o remetente da última mensagem recebida, que é para quem a resposta vai.
- **Onde:** Fase 67.

### Redis lento no webhook

- **Sintoma:** a espera pelo Redis no limite por IP também atrasava outras requisições da API.
- **Solução:** o webhook consulta o limitador em uma thread antes de ler o corpo e consultar o canal.

### Conversas sem memória

- **Sintoma:** "qual era meu pedido?" não via as mensagens anteriores.
- **Causa:** `add_history_to_context` vem desligado no Agno e nunca tinha sido ligado.
- **Solução:** 5 turnos no agente e no líder.
- **Onde:** #134, Fase 17.

### Memória vazaria entre agentes

- **Causa:** o `MemoryManager` do Agno lê só por usuário (ainda no 3.2.1).
- **Solução:** `AgentMemoryManager` lê pelo par usuário + dono. Run sem usuário não tem memória, porque o Agno o trataria como `"default"` e todos os anônimos dividiriam.
- **Onde:** #185, Fase 26.

### Todos os clientes de um site dividiam a memória

- **Causa:** num token de integração, o Agno força o `sub` do token como usuário e ignora o enviado.
- **Solução:** memória desligada nesse caso (#338) e, depois, o `end_user` mandado pelo integrador (#349).
- **Não bastou:** o dono calculado só ligava a memória; o Agno continuava lendo e gravando pelo `sub`, e as pessoas do mesmo token seguiam dividindo. O `AgentMemoryManager` agora fixa o dono na montagem.
- **Onde:** Fases 51 e 53, e a revisão do módulo de integrações.

### Na thread do Slack, uma pessoa lia a memória de outra

- **Causa:** o run usava o usuário de quem abriu a conversa.
- **Solução:** remetente gravado em cada mensagem e usado no run.
- **Onde:** #343, Fase 52.

### Resposta atrasada depois da passagem

- **Sintoma:** a resposta à primeira mensagem saía depois de o cliente pedir um atendente na segunda.
- **Causa:** o agente demora, e outra mensagem muda o estado no meio.
- **Solução:** o estado é conferido de novo antes de enviar; a resposta atrasada fica `ignored`.
- **Onde:** #330, Fase 50.

### Assinatura fora do ASCII dava 500

- **Causa:** `hmac.compare_digest` com texto levanta `TypeError` fora do ASCII.
- **Solução:** comparar em bytes.
- **Onde:** #343.

### Mensagem respondida duas vezes

- **Sintoma:** dois minutos depois de responder, o agente respondia de novo a mesma mensagem; ao devolver uma conversa ao agente, ele respondia o que o cliente tinha escrito para o atendente.
- **Causa:** a retomada de mensagem presa pega toda mensagem `received` com mais de 2 minutos em conversa com o bot, mas o fluxo normal nunca tirava a mensagem desse status. O teste da retomada não pegava porque a mensagem respondida tinha menos de 2 minutos.

O prazo também podia vencer durante a montagem do agente. A reserva da mensagem agora cobre o processamento inteiro entre réplicas. A admissão do modelo fica gravada antes da chamada, para que a retomada possa tratar com segurança uma resposta cujo resultado ficou desconhecido.
- **Solução:** toda mensagem tratada ganha um status final (`answered`, `attendant`, `ignored` ou `failed`). No mesmo PR, o limite diário passou a gravar o próprio motivo em vez de "limite por minuto".
- **Onde:** achado ao escrever este manual (2026-12-06).

### Mensagem aceita e perdida num deploy

- **Causa:** o processamento roda depois do 200 ao provedor.
- **Solução:** o poller retoma mensagens presas com `SKIP LOCKED`. Desde a Fase 60 a mensagem também é gravada antes do 200: antes, uma queda entre os dois a perdia de vez.
- **Onde:** #345, Fase 53.

### Rascunho do atendente ia para outra conversa

- **Sintoma:** o texto escrito para um cliente continuava na caixa depois de escolher outra conversa na fila, pronto para ser enviado à pessoa errada.
- **Causa:** a caixa era um estado único da tela, sem ligação com a conversa aberta.
- **Solução:** um rascunho por conversa, com a marca "Rascunho" na fila. O envio que termina depois da troca limpa só a conversa enviada, e ela fica com o botão travado até lá.
- **Onde:** `web/src/app/conversas/page.tsx`.

## 8. Limitações conhecidas

- **Rascunho só na tela:** sair de "Conversas" ou recarregar a página apaga os rascunhos do atendente.
- **Time sem compactação**; membros de time sem memória própria.
- **Workflow sem memória**, nem nas etapas: a factory do workflow não passa o dono da memória aos agentes delas.
- **Prazo da memória** pela versão vigente: config só com rascunho nunca expira; o prazo conta da última atualização, e ler não renova.
- **Encerrar não abre conversa nova:** a próxima mensagem volta ao agente com a mesma sessão e o mesmo histórico. Só "SAIR" apaga.
- **Quem troca de número vira pessoa nova:** o BSUID muda junto, e juntar por engano entregaria o histórico de alguém a outra pessoa. O mesmo vale entre empresas com portfólios diferentes na Meta.
- **Conversa anterior à ligação:** se a pessoa já conversou pelo telefone e a primeira mensagem depois da atualização chega sem ele, não há como saber que é ela, e a conversa começa de novo.
- **Versão da Graph API:** `GRAPH_VERSION` usa a v25.0, que a Meta mantém até 2028-07-29. Depois do prazo as chamadas passam sozinhas à versão seguinte.
- **Áudio só do WhatsApp e só gravação de voz** (ogg): arquivo mp3 ou m4a, imagem e documento recebem o "só texto". Teto de 2 MB e 5 minutos.
- **"Sair" falado acima do limite** de mensagens não é ouvido: o áudio nem é transcrito.
- **Queda durante a transcrição:** a OpenAI pode ter cobrado um áudio cujo custo não foi gravado. A pessoa recebe o pedido para escrever.
- **Workflow decidido depois da janela de 24 horas:** a resposta falha. Só o atendente manda modelo.
- **Modelos do WhatsApp:** até 1.000 lidos por conta, sem mídia nem variável em botão. O que a Meta cobra pelo envio não entra no custo.
- **Nada conferido com conta real:** o host da mídia e o formato dos modelos vêm da documentação da Meta de 2026-12-23.
- **O simulador não é prova:** repete o que a documentação diz, não o que a Meta faz. Não tem áudio, imagem, botão nem cobrança, não reenvia webhook que falhou, e esquece tudo ao reiniciar. Que a janela fechada chega como falha depois do aceite é suposição: a referência não diz.
- **Chat do site aberto a programas:** a lista de sites não segura um cliente HTTP forjado, e o visitante anônimo recomeça como outro. O teto do canal é o que limita o gasto.
- **Resposta do atendente depois de a aba fechar:** o anônimo não a vê. A tela avisa quando a sessão terminou.
- **Últimas 100 mensagens** na janela do site, sem anexo e sem stream.
- **Reação sem comentário:** o canal só dá a nota. Com 👍 e 👎 ao mesmo tempo no Slack, tirar o último não devolve a nota do primeiro.
- **Sem aprovação pelo canal:** run pausado por ferramenta vai para o atendente, e revisão de workflow se decide no painel.
- **Revisão com o laço da API desligado** (`EVAL_SCHEDULER_ENABLED=false`): só entrega quando a decisão chega neste processo. Prazo vencido e outra réplica dependem do laço.
- **Queda no meio da entrega** da resposta revisada deixa a mensagem como falha, sem repetir: não dá para saber se ela saiu.
- **Atendente em thread do Slack com várias pessoas:** a resposta conta como dada a quem escreveu por último, mesmo que o texto seja para outra.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `api/tests/test_factory_runtime.py` | Turnos anteriores na mesma sessão, no agente e no time; compactação ponta a ponta; time recusa compactação |
| `api/tests/test_evals_compactacao.py`, `test_resumo_compactacao.py` | Limites, padrão, modelo do resumo e custo dele |
| `api/tests/test_memory.py`, `test_evals_memoria.py`, `test_evals_memoria_time.py` | Memória só do dono e do usuário, dado pessoal mascarado, time separado, retenção |
| `api/tests/test_memory_admin.py` | Owner vê e apaga, usuário vê só as suas |
| `api/tests/test_padroes_seguros.py` | Memória por usuário final do integrador |
| `api/tests/test_canais_fila.py` | Gravação antes do 200, turno único em ordem, teto, "sair" e atendente acima do limite, aviso de IA, entrega recusada, contexto do atendente |
| `api/tests/test_channels.py`, `test_evals_canais.py` | Cadastro, assinatura, reenvio, passagem pelos três caminhos, atendente, "SAIR", remetente da thread, mensagem presa, canário por pessoa, time no Slack |
| `api/tests/test_simulador_do_whatsapp.py` | Endereço da Meta trocado só em desenvolvimento e só para um host, estados, falha, recusa e janela do simulador, telefone escondido fora dos eventos, conversa completa com o canal |
| `api/tests/test_whatsapp_sem_telefone.py` | Resposta pelo id, mesma conversa quando o telefone some ou aparece, reação, atendente, "SAIR", titular pelas duas identidades, retenção |
| `api/tests/test_audio_no_whatsapp.py` | Desligado por padrão, token só para a Meta, tetos de bytes e duração, custo do agente e da pessoa, orçamento estourado, reenvio e queda sem cobrar duas vezes, aviso, "sair" falado, exclusão no meio |
| `api/tests/test_modelos_de_mensagem.py` | Só aprovados, paginação e teto, formatos não suportados, variáveis conferidas na API, janela, clique repetido, quem saiu, trilha sem as variáveis |
| `api/tests/test_chat_do_site.py` | Origem, sessão, isolamento entre visitantes e canais, assinatura e reuso, memória só do identificado, atendente, revisão, "sair", titular, retenção, limites e teto com respostas simultâneas |
| `web/src/test/widget-routes.test.ts`, `widget-script.test.ts`, `widget-page.test.ts`, `site-chat-settings.test.tsx` | Cabeçalhos da página e dos caminhos parecidos, cookie do painel fora do repasse, origem do `postMessage`, texto do modelo sem HTML, cadastro no painel |
| `api/tests/test_canal_workflow.py` | Workflow no canal: aviso, resposta única depois da decisão, outra réplica, recusa, prazo, cancelamento, atendente, thread com duas pessoas |
| `api/tests/test_avaliacao_canal.py` | Reação avalia, troca e desfaz sem virar mensagem nem run, só de quem perguntou |
| `web/src/test/channel-hooks-route.test.ts`, `conversations.test.tsx`, `memory.test.tsx`, `conversation.test.tsx` | Repasse do webhook, fila do atendente, modelo fora da janela, transcrição no canal, memória e compactação no editor |
