# O que a plataforma faz

Cada funcionalidade em detalhe, com telas. A versão curta está no [README](../../README.md); o passo a passo de cada módulo, no [mapa do manual](00-mapa.md).

## Agentes com versão, teste e rollback

Na lista de **Agentes**, busque por nome ou ID e filtre pela presença de uma versão ativa ou de um rascunho. Cada linha mostra o estado das versões e oferece um atalho para testar quando há uma versão salva.

![Lista de agentes no tema escuro com busca, filtro por versão, status e atalho de teste](../img/agentes.png)

Em **Novo agente**, informe o nome e escolha o modelo. Você também pode preencher **Descrição**, **Persona** e **Objetivo** na própria janela. Abra **Prévia do prompt** para conferir a persona e o objetivo enquanto escreve. **Salvar rascunho** cria o agente e abre o editor com esses dados preenchidos. No editor, a aba **Prévia** reúne todas as seções do prompt. Bases e ferramentas ficam em **Recursos**, e regras de execução e memória ficam em **Avançado**.

<details>
<summary>Ver a janela de criação</summary>

![Janela Novo agente com modelo, persona e objetivo preenchidos e a prévia do prompt aberta](../img/novo-agente.png)

</details>

![Editor do agente no tema escuro com identidade, modelo, abas de prompt e painel de teste](../img/agente.png)

Cada agente é uma configuração versionada. **Salvar rascunho** mantém as mudanças disponíveis para teste. A publicação, na aba **Versões**, cria uma versão imutável. O rollback volta a apontar para uma versão anterior. O modo teste executa a versão ativa ou o rascunho salvo.

Uma versão nova também pode sair aos poucos. O **canário** manda uma parte das conversas, até 50%, para o rascunho ou outra versão publicada, sem mexer na vigente. A escolha é pela sessão, então a conversa não troca de versão no meio. A aba Versões compara as duas desde o início do canário (conversas, taxa de erro, p50 e p95, custo médio e a última suíte), e a promoção é manual ([ADR-0040](../adr/0040-liberacao-gradual-de-versao.md)).

![Canário em 30% das conversas com métricas da versão vigente e do canário](../img/canario.png)

O que muda produção fica registrado. A **trilha de auditoria** guarda cada escrita do painel e dos tokens e cada decisão de aprovação: quem fez, quando, de onde, em que agente e com que resultado, inclusive as tentativas recusadas. Publicação, rollback, canário, piso de guardrails, papel de usuário e orçamentos guardam também o antes e o depois. O conteúdo enviado nunca entra. O owner consulta na página Auditoria, com filtro por ação, período e pessoa, e no histórico da aba Versões de cada agente ([ADR-0041](../adr/0041-trilha-de-auditoria.md)). Também pode enviar a trilha continuamente ao SIEM da empresa, em lotes assinados e em ordem ([ADR-0062](../adr/0062-envio-da-trilha.md)).

![Trilha de auditoria com mudança de percentual do canário, rollback e publicação](../img/auditoria.png)

O owner convida por um link de uso único, e a pessoa escolhe a própria senha. A sessão se renova com o uso até 12 horas depois do login. Em **Minhas sessões** cada um vê onde a conta está aberta e encerra as outras ([ADR-0058](../adr/0058-convite-e-sessoes.md)).

O login pode vir do provedor de identidade da empresa. Com **SSO por OIDC** configurado (Entra ID, Google, Okta, Keycloak ou Clerk), a tela de login mostra "Entrar com" o provedor. A conta é criada no primeiro acesso, o papel vem do grupo e é atualizado a cada login, e o login por senha pode ficar só para o owner de emergência ([ADR-0042](../adr/0042-login-por-oidc.md)).

Antes de salvar, a API recusa o que quebraria em produção:
- capability que o modelo não suporta (pensamento estendido em modelo sem thinking);
- tool de servidor MCP que não existe mais;
- base de conhecimento apagada;
- instrução acoplada a um provider.

O editor oferece o **linter de prompt**. Na aba Versões, a **prévia de publicação** reúne as mudanças do rascunho salvo, a última execução da suíte e uma estimativa de custo baseada nos preços da instância. Em workflows, a prévia usa o custo registrado na suíte como referência.

Em **Testes do rascunho**, o botão **Rodar suíte** executa os casos contra a versão exibida e atualiza o resultado e a regra de publicação na própria prévia. Se houver falhas, abra um caso para ver o resultado esperado, a resposta do rascunho e os motivos da falha. Use **Rodar só este teste** para repetir aquele caso no mesmo rascunho e comparar a resposta e o status do reteste com os da execução original. A regra de publicação continua usando o resultado da suíte completa.

Para homologar com quem não tem conta, a aba **Versões** cria um **link de teste** de uma versão publicada ou rascunho, com validade de até 30 dias, limite de mensagens, teto de custo e senha opcional. A pessoa conversa e comenta cada resposta; os comentários aparecem no painel e viram caso de teste. As conversas do link ficam fora das métricas, e revogar corta na hora ([ADR-0059](../adr/0059-link-de-teste.md)).

Ao publicar um agente ou time, a prévia também mostra quais times e workflows em produção passam a usar a nova versão, inclusive por meio de um time.

Com uma versão ativa e um rascunho salvo, o **modo teste** e a **prévia de publicação** comparam as duas com a mesma mensagem em sessões independentes. O painel mostra respostas, ferramentas chamadas, tempo e custo registrado.

A aba **Dependências** mostra os times e workflows que usam um agente, inclusive workflows que passam por um time. Nas bases de conhecimento, a mesma aba lista os agentes vinculados e indica se o vínculo está na versão ativa, no rascunho ou no canário.

Numa instância vazia, a lista de agentes mostra os três passos até a primeira resposta e agentes de exemplo para começar (atendimento, suporte, análise financeira). O seletor de modelo desabilita o que não tem a chave do provedor configurada, e o modo teste mostra as tools chamadas e tem botão de parar. A instância já vem com modelos da Anthropic e da OpenAI, e o seletor mostra quais, com a data dos que o provedor vai desligar. Outros modelos, Azure OpenAI e endpoints compatíveis entram por `EXTRA_MODELS`, sem nova versão do Automata.

O painel mostra a cada pessoa só o que o papel dela permite fazer: o viewer acompanha agentes, métricas e execuções, mas não lê o conteúdo das conversas nem o telefone de quem falou. A instância pode ter nome e logo próprios e mostrar o custo também em reais, e limites de plano (`PLAN_MAX_CONFIGS`, `PLAN_MAX_USERS`) barram agente e usuário além do contratado.

## Times multi-agente

Um líder com modelo e instruções próprias coordena agentes publicados. Quatro modos, mapeados para o `TeamMode` do Agno:

| Modo | Como o líder trabalha |
|---|---|
| **Coordenar** | Divide a tarefa, delega a quem precisar e junta as respostas |
| **Rotear** | Escolhe um membro e devolve a resposta dele sem reescrever (handoff) |
| **Consultar todos** | A mesma tarefa vai a todos os membros, e o líder consolida |
| **Tarefas** | Monta uma lista de tarefas e acompanha até concluir |

A delegação é feita por tool call do próprio líder (`delegate_task_to_member`). A **descrição** de cada agente é o que o líder lê para decidir a quem passar o caso, por isso ela é obrigatória e aparece no painel como contrato. Cada membro segue a versão vigente ou fica fixado numa versão. O modo teste mostra o rastro: a quem o líder delegou e que tools o membro chamou.

![Editor de um time com modelo, modo de coordenação e agentes membros](../img/time.png)

## Workflows por etapas

Quando o processo é conhecido e precisa ser repetível e auditável, um líder decidindo na hora não serve. O workflow é um fluxo fixo montado num editor visual sobre agentes e times publicados:

- **Etapa:** um agente ou time responde. Se falhar, para o fluxo ou segue, com até 3 tentativas.
- **Paralelo:** de 2 a 5 ramos recebem a mesma entrada ao mesmo tempo.
- **Condição:** regra sobre a mensagem do usuário ou a resposta anterior (contém, não contém, começa com, vazia), com então e senão.
- **Repetição:** limite de voltas e regra de parada ("até a revisão dizer *aprovado*").
- **Roteador:** de 2 a 5 caminhos, cada um com a sua regra. Roda o primeiro que casa ou um caminho padrão, e o resto nem chama o modelo.

Cada etapa escolhe o que recebe: a resposta da anterior, a mensagem original do usuário ou um texto montado com as saídas de etapas nomeadas (`{etapa:triagem}`), conferido na escrita. Com o **histórico** ligado, as etapas lembram as últimas trocas da mesma sessão ([ADR-0038](../adr/0038-workflow-e-suite.md)).

O modo teste lê o stream do AgentOS e mostra cada etapa ao vivo: quem respondeu, o que respondeu, se a condição deu verdadeira, em que volta está a repetição e onde falhou. As execuções mostram o consumo somado de todas as etapas.

Uma etapa pode **pausar para revisão humana**: confirmar antes de rodar ou aprovar a saída antes da próxima etapa. A pendência aparece na página Aprovações e no próprio modo teste, com a saída a conferir. Recusar encerra o fluxo, pula a etapa ou a refaz com o motivo da recusa no contexto, e um prazo opcional cancela o que ficou parado.

![Modo teste do workflow pausado para revisão humana após encaminhar a etapa ao financeiro](../img/workflow-teste.png)

![Página Aprovações com o resultado de uma etapa aguardando revisão humana](../img/aprovacoes.png)

## Bases de conhecimento (RAG)

Bases com PDF, DOCX, Markdown, texto, CSV, JSON ou páginas web, enviados por arrastar e soltar, URL ou texto colado. O painel mostra o estado de cada documento (processando, trechos indexados, motivo da falha). A **busca de teste** mostra exatamente os trechos que o agente receberia para uma pergunta, sem rodar o agente.

![Busca de teste numa base de conhecimento com trechos de políticas de atendimento](../img/conhecimento.png)

Cada base escolhe como buscar: a busca simples, diversidade (MMR, para manuais longos e documentos repetidos), recência (para políticas que mudam) e, opcionalmente, HyDE, que busca com uma resposta hipotética quando a pergunta não usa as palavras do documento. Um cross-encoder (Cohere direto ou pelo Bedrock) pode ordenar os candidatos por relevância antes disso, com custo por busca. Cada documento pode ter campos próprios, como produto ou ano, e o agente filtra a busca por eles quando a conversa já diz o que procura. A busca de teste mostra lado a lado o resultado com a estratégia e sem ela, e os tokens que o HyDE gastou.

A base também acompanha a origem. Um **conector** lê um repositório do GitHub, um bucket S3 ou do Cloud Storage, uma pasta do SharePoint ou do Google Drive, com a credencial cifrada. Padrões de nome escolhem os arquivos (`politicas/**/*.md`, fora `**/rascunhos/**`), e um webhook assinado deixa a própria origem disparar a sincronização a cada push. A sincronização compara pela versão de cada arquivo: arquivo novo entra, alterado é reindexado sem duplicar trecho, removido sai da base, e o que não mudou não é baixado nem cobra embedding. A sincronização pode rodar num intervalo, e uma URL pode ser baixada de novo todo dia ou toda semana, reindexando só se a página mudou.

![Conector do GitHub com filtro por caminho, sincronização e webhook](../img/conectores.png)

## Conversas longas

O agente lembra a conversa: leva ao modelo os últimos turnos da mesma sessão. Em atendimento longo, a **compactação** resume os turnos antigos quando a conversa passa de um limite em tokens. Assim, o número do pedido dito no começo continua chegando ao modelo, e o custo por turno fica limitado. A opção fica na versão do agente, desligada por padrão, com o que o resumo não pode perder escrito em português.

Entre conversas, a **memória do usuário** guarda o que a pessoa contou, como o tamanho que veste ou o horário que prefere para entrega. Cada agente, ou time, só lê o que ele mesmo guardou, e só para o mesmo usuário ([ADR-0035](../adr/0035-memoria-e-conversa-em-time.md)). Documento, cartão, e-mail e telefone saem mascarados antes de gravar. Conversa sem usuário identificado não gera memória, e a memória vence depois do prazo de retenção. O owner apaga tudo de um usuário num agente, para atender pedido de exclusão, e cada usuário vê e apaga as próprias.

Cada versão também controla o **run**: um limite de chamadas de tool corta o laço de um modelo que insiste numa tool que falha. O retry repete só a chamada ao provedor, nunca a tool que já rodou. Até dois **modelos reserva** entram quando o principal cai ou responde 429, desde que façam tudo o que o agente liga, e o custo sai pelo preço do modelo que respondeu. Com um **JSON Schema**, o agente responde em objeto no lugar de texto, e a suíte confere a resposta contra ele ([ADR-0027](../adr/0027-controle-do-run.md)). Quando as tools devolvem muito texto, a **compressão** resume os resultados com um modelo escolhido antes de eles seguirem no contexto, e o custo do resumo entra no run ([ADR-0029](../adr/0029-chunking-por-base-e-compressao.md)). Um **teto de custo por run** encerra a conversa que passa do valor configurado, com uma mensagem no lugar da resposta, antes que um laço de tools queime o orçamento. O owner também dá a cada usuário do painel e a cada token de integração um **orçamento mensal** próprio, somado em todos os agentes, com aviso pelos destinos de alerta e bloqueio opcional ([ADR-0031](../adr/0031-controle-de-custo-no-run.md)). No painel, o teto fica no controle do run, o orçamento de cada usuário e de cada token aparece com o gasto do mês nas páginas Usuários e Integrações, e a execução parada pelo teto vem marcada.

Na revisão humana do workflow, quem aprova pode **editar a saída** da etapa, com o diff à vista, e o texto corrigido segue para a próxima etapa sem nova chamada ao modelo. Num laço de rascunho, a pessoa decide a **cada volta** se segue ou pede outra, com um comentário. Cada decisão fica registrada no run, com quem decidiu, quando, o motivo e o antes e depois da edição ([ADR-0028](../adr/0028-revisao-humana-completa.md)).

![Memórias do agente fictício organizadas por usuário](../img/memoria.png)

## Guardrails por agente

Regras de entrada e saída versionadas junto com o agente. O bloqueio acontece antes da chamada ao modelo, então não gasta token.

Agente e time novos já nascem com defesa: limite de 20 mil caracteres na mensagem, exame do resultado de tool por termos e no máximo 15 chamadas de tool por execução ([ADR-0045](../adr/0045-prontidao-para-o-primeiro-cliente.md)). Os já publicados não mudam.

- **Dados pessoais:** CPF e CNPJ com dígito verificador e cartão com Luhn, para que número de pedido não seja confundido com documento. Também e-mail e telefone. Cada tipo pode ser mascarado ou bloqueado. Até 10 padrões próprios por agente cobrem matrícula, contrato ou protocolo. Cada padrão tem prefixo e faixa de dígitos, sem regex livre, e vale na entrada, na memória e na resposta.
- **Injeção de prompt:** detectada em português e inglês, sem diferenciar acento.
- **Outras regras:** tópicos proibidos, tamanho máximo e moderação opcional da OpenAI.
- **Direitos do titular:** o owner consulta tudo o que a instância guarda de uma pessoa, pelo id dela, e exporta num arquivo que fica 7 dias disponível para download. A exclusão apaga a conversa, a memória, as aprovações e os traces da pessoa, e troca o id dela por um pseudônimo no consumo e nos runs, para as métricas e o custo continuarem batendo. Tudo fica na página Titulares, e a exclusão só sai depois de o id ser digitado de novo. Um pedido junta até 10 ids da mesma pessoa (painel, WhatsApp, Slack e integração), pode ser refeito num clique quando falha, com o prazo do original, e a exclusão concluída emite um comprovante para baixar, sem o id em claro. Um token de integração com essa opção pede pelos dados que ele mesmo gerou, e quem usa o painel pede os próprios dados ([ADR-0036](../adr/0036-pedido-do-titular-e-prazo.md), [ADR-0032](../adr/0032-direitos-do-titular.md), [ADR-0067](../adr/0067-pedido-com-varios-ids-e-comprovante.md)).
- **Classificador por modelo:** um modelo escolhido julga a mensagem antes do run e pega a injeção que a lista de termos não pega, a toxicidade e o pedido fora do que o agente atende, descrito em texto. Se o classificador cair, o agente segue ou bloqueia, conforme configurado, e o custo da checagem entra no agente ([ADR-0030](../adr/0030-guardrails-por-modelo.md)).
- **Conteúdo de terceiros:** o resultado das tools, inclusive MCP e busca da base, é examinado antes de voltar ao modelo. Uma página ou um documento com instrução embutida para o assistente chega como aviso, e o run segue com a retirada registrada. Na ingestão, o documento que tem trechos com instrução embutida fica marcado na base, para quem cuida dela ver de onde a injeção vem. No painel, o classificador e o exame de tool ficam na seção de guardrails do agente e do time, o documento suspeito aparece marcado na lista da base e o run mostra quais resultados foram retirados.
- **Na resposta:** dado pessoal ou termo proibido troca a resposta antes de ela sair. Um classificador por modelo pode julgar também a resposta: ofensa, assunto fora do escopo ou vazamento das instruções internas.
- **Piso da instância:** o owner define o mínimo que todo agente e time segue, como mascarar CPF ou barrar injeção. O agente só pode endurecer, e o piso vale no próximo run, sem publicar de novo ([ADR-0034](../adr/0034-guardrails-da-instancia-e-classificador-na-saida.md)).

- **Observar antes de barrar:** cada regra pode só registrar o que barraria, sem afetar o run nem afrouxar o piso. Um simulador mostra o que cada regra faria com um texto, e um bloqueio indevido vira caso de teste ([ADR-0063](../adr/0063-guardrails-em-observacao.md)).

Execuções barradas aparecem como **bloqueadas**, com a regra, separadas de falha no analytics.

![Guardrails do agente com tratamento de dados pessoais e injeção de prompt](../img/guardrails.png)

![Configuração do piso de guardrails da instância](../img/piso.png)

## Testes por agente antes de publicar

Cada agente, time e workflow tem uma suíte de casos: uma mensagem e o que precisa ser verdade na resposta. As checagens são texto (contém, não contém, começa com), tools que precisam ser chamadas (a busca na base certa, a tool MCP esperada), um critério avaliado por um modelo juiz, binário ou nota com limiar, e o **bloqueio esperado**: o caso passa quando o guardrail barra a mensagem, pela regra certa. No workflow, a suíte confere também as **etapas que rodaram**, que é o que pega a condição que mudou de caminho. A suíte roda contra o rascunho ou a vigente, mostra o resultado caso a caso e compara as duas versões, apontando o que passou a falhar.

O caso pode fixar a **resposta simulada** de cada ferramenta MCP, para testar um cancelamento sem cancelar nada: a chamada passa pelas mesmas regras, e só o servidor não é chamado. A mesma suíte roda em **até 4 modelos**, com acerto, custo e tempo de cada um, sem mexer no rascunho. O caso com juiz pode rodar de 1 a 5 vezes e passar por maioria ([ADR-0064](../adr/0064-suite-sem-efeito-e-varios-modelos.md)).

Com o **gate** ligado, publicar exige a suíte verde no rascunho atual. Editar o rascunho invalida o resultado. Os casos ficam fora da versão: um rascunho que muda o prompt não consegue afrouxar o próprio teste.

![Aba Testes de um agente com casos e histórico de resultados](../img/testes.png)

A suíte também roda sem ninguém clicar. Se ela chamar de verdade alguma ferramenta que pode alterar dados, a agenda só roda com o aceite do proprietário. Um **agendamento** por agente roda a suíte na versão vigente e pega o que muda por fora do prompt: modelo do provedor, base reindexada, servidor MCP. A lista de agentes e times mostra o estado da suíte, e a execução agendada que perde um caso que passava aparece como regressão. O agendamento pode ter um **webhook**, que avisa o canal do time quando a suíte regride, passa a falhar ou volta a passar. Ele só dispara na mudança de estado, com assinatura HMAC e um texto pronto para Slack, Teams ou Discord. Um **token de integração** pode rodar e ler a suíte de agentes escolhidos, para o CI de quem consome o agente decidir pelo `verdict`.

Caso novo não precisa nascer do zero. No histórico de execuções, **Virar caso de teste** abre o formulário preenchido com a mensagem, os turnos anteriores como contexto e as tools que o run chamou. A aba da suíte também sugere **casos em lote** a partir das conversas recentes. Dados pessoais chegam mascarados, e o editor revisa antes de salvar. A suíte também vai e volta por **planilha CSV**: exportar abre direto no Excel, e importar mostra antes, linha a linha, o que entraria e o que está errado, sem gravar nada até tudo passar ([ADR-0043](../adr/0043-traces-por-otlp-e-casos-por-csv.md)). No workflow, uma checagem de texto pode olhar a saída de uma etapa do meio, e o caso pode ter turnos anteriores.

## Ferramentas via MCP e confirmação humana

Catálogo de servidores MCP externos, com credenciais cifradas e teste de conexão que descobre as tools. Em cada agente, escolhe-se quais tools ele usa e quais **pedem confirmação**. Uma tool sensível pausa a execução até alguém aprovar ou rejeitar, no modo teste ou na página Aprovações, vendo nome e argumentos da ação.

Se o contrato de uma ferramenta mudar, a revisão mostra os campos alterados e quais recursos usam a ferramenta. A execução fica bloqueada até o novo contrato ser aprovado. O histórico registra quem aprovou e permite filtrar por aprovador.

Clientes MCP também podem executar agentes, times e workflows do Automata. Com **OAuth** ativado, o servidor aceita tokens de curta duração, com audiência exclusiva da URL `/mcp`. O Automata define quais ferramentas e recursos cada cliente pode usar. Veja a [configuração do OAuth para MCP](../api-integracao.md#configurar-oauth-no-servidor-mcp). O sistema integrado pode dizer quem é o usuário final de cada conversa (`end_user`), e a memória fica separada por pessoa, não somada no token. Cada token nasce com um orçamento mensal padrão (`DEFAULT_INTEGRATION_BUDGET_USD`), e as rotas de run têm limite por minuto para cada usuário e cada token (`RUN_RATE_LIMIT_PER_MINUTE`). As rotas e o formato das respostas estão em [docs/api-integracao.md](../api-integracao.md). Um **webhook de saída** assinado avisa o sistema quando o run termina, quando para à espera de aprovação e quando uma conversa passa para um atendente, só com ids e situação. A página Integrações monta o exemplo em curl, Python e JavaScript e testa a chamada com uma credencial de 5 minutos que não sai do servidor. Por REST, um sistema pode pedir o run em **background**: o pedido entra numa fila durável no Postgres e sobrevive a deploy e a crash. A página **Fila** mostra ao owner o que está esperando, rodando e falhou, e devolve à fila o job que falhou.

## WhatsApp, Slack, chat do site e atendente humano

Um agente, time ou workflow publicado atende no **WhatsApp** (Cloud API da Meta) e no **Slack**. O owner cadastra o canal na página Canais, com a credencial cifrada, e configura no provedor o webhook que o painel mostra. Cada pessoa vira uma conversa com histórico, memória e canário próprios, e passa pelos mesmos guardrails e orçamento do agente. A mensagem reenviada pelo provedor não roda o agente duas vezes, e cada número tem um limite de mensagens por dia (`CHANNEL_DAILY_LIMIT_PER_SENDER`, 200 por padrão). Quando o workflow tem revisão humana, a pessoa recebe um aviso de que a resposta depende de uma conferência, e a resposta sai uma vez, depois da decisão ([ADR-0057](../adr/0057-workflow-para-fora-e-webhook-de-saida.md)). A primeira resposta de cada conversa vem depois de um aviso de que é um assistente automático e de como os dados são tratados, e quem manda "sair" encerra a conversa e tem os dados apagados ([ADR-0045](../adr/0045-prontidao-para-o-primeiro-cliente.md)).

Quando o cliente pede uma pessoa ("quero falar com um atendente"), quando o agente decide transferir ou quando o run para esperando uma aprovação, a conversa passa para a fila da página **Conversas**. Ali o atendente assume, responde pelo próprio canal com o nome gravado e devolve ao agente quando terminar. As conversas entram nos pedidos do titular pelo número ([ADR-0044](../adr/0044-canais-de-conversa-e-atendente.md)).

No WhatsApp, o owner pode ligar a **transcrição de áudio** por canal: a voz vai para a OpenAI, a gravação é descartada e o texto segue como mensagem comum, com os mesmos guardrails, limites e orçamentos. Depois de 24 horas sem mensagem da pessoa, a Meta só aceita um **modelo aprovado**, e a caixa de texto do atendente dá lugar ao seletor, com variáveis e prévia. O agente nunca inicia conversa ([ADR-0061](../adr/0061-audio-e-modelos-no-whatsapp.md)).

O mesmo atendimento vai para o **site da empresa**: o owner cadastra os endereços, a aparência, os limites e o teto de custo do mês, e cola um trecho de uma linha na página. A conversa roda num `iframe` do painel, sem cookie e sem segredo no navegador, e só os sites cadastrados o mostram. Quem já fez login no site pode ser identificado por uma assinatura do servidor dele, e só então ganha memória e histórico entre aparelhos. A instalação está em [chat-no-site.md](../chat-no-site.md) ([ADR-0060](../adr/0060-widget-de-chat.md)).

## Avaliação e resultados

Quem conversou marca a resposta como boa ou ruim no painel, pela API ou reagindo com 👍 e 👎 no WhatsApp e no Slack. A resposta ruim vira caso de teste em um clique, e a **conversa inteira** mostra os turnos com a versão, o custo e a avaliação de cada um.

Cada base de conhecimento lista as **perguntas sem resposta** que os clientes fizeram, e cada resposta guarda a versão dos documentos que usou. A página **Resultados** junta conversas, atendimentos sem atendente, custo por conversa, satisfação e temas do período, com CSV ([ADR-0054](../adr/0054-avaliacao-e-resultados.md)).

## Analytics e rastreamento

Conversas, taxa de falha, bloqueios, latência p50 e p95, tokens e custo, com gráficos diários e uso por agente. Cada execução abre como **árvore**, com time, agentes, chamadas de modelo e tools, e mostra duração, entrada, saída e erro de cada nó. Os mesmos traces também podem sair por **OpenTelemetry (OTLP)** para o Datadog, o Grafana ou o Honeycomb da empresa, sem o texto da conversa por padrão e com a sessão em hash ([ADR-0043](../adr/0043-traces-por-otlp-e-casos-por-csv.md)).

A fila OTLP persiste os lotes, aumenta o intervalo entre tentativas em falhas temporárias e mantém separados os lotes de configurações anteriores do coletor. O painel mostra a fila ativa, lotes isolados e a idade do lote isolado mais antigo, com um limite de aviso configurável. Para investigar uma falha, o owner pode consultar o tipo do erro e o ID da requisição na execução.

O custo sai da tabela de preços de cada modelo quando o provedor só informa tokens, que é o caso da Anthropic e da OpenAI. Cada agente, time ou workflow pode ter um **orçamento mensal**, com aviso num percentual e, se ligado, bloqueio dos runs seguintes quando estoura, sem chamar o modelo. O workflow confere antes de cada etapa e para no meio. Integração e canal podem ter um **limite por pessoa**, que barra só quem passou dele ([ADR-0065](../adr/0065-orcamento-por-usuario-final-e-alertas.md)). Os **destinos de aviso** da instância recebem orçamento perto do limite ou estourado, taxa de erro e lentidão acima do limite escolhido, base desatualizada, servidor MCP que mudou, mudança de estado das suítes agendadas, pedido de titular falho ou perto do prazo, run em background que falhou e diferença de custo. O destino é um webhook assinado com HMAC, pronto para Slack, Teams ou Discord, ou e-mail pelo SMTP da instância.

Com a chave admin da Anthropic ou da OpenAI, a **conciliação** lê de hora em hora o custo que o provedor cobrou por dia e mostra no analytics ao lado do estimado, avisando quando a diferença passa do limite. O consumo do mês sai em CSV no Analytics, e a aba Execuções de cada agente pagina e filtra por status e período.

![Orçamento mensal do agente com gasto, aviso e bloqueio](../img/orcamento.png)

![Destinos de aviso por webhook e e-mail](../img/alertas.png)

![Analytics no tema escuro com resumo do período, gráficos de uso e tabela por recurso](../img/analytics.png)
