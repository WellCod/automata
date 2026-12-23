# Automata

[![CI](https://github.com/WellCod/automata/actions/workflows/ci.yml/badge.svg)](https://github.com/WellCod/automata/actions/workflows/ci.yml)

O Automata é uma plataforma para criar, testar e operar **agentes de IA, times multiagente e workflows** em um painel web. A execução usa o AgentOS do Agno. [Conheça o runtime](https://github.com/agno-agi/agno).

- **Criação e publicação.** Configure o modelo, o prompt e as bases de conhecimento. Teste rascunhos antes de publicar e use liberação gradual ou rollback para controlar mudanças. [Agentes e versões](#agentes-com-versão-teste-e-rollback).
- **Times e workflows.** Combine agentes em times e organize processos em etapas que podem pausar para aprovação humana. [Times](#times-multi-agente) · [Workflows](#workflows-por-etapas).
- **Observabilidade.** Acompanhe execuções, latência, tokens e custos por recurso. Exporte o consumo em CSV e envie traces por OpenTelemetry (OTLP) ao coletor configurado. [Analytics e rastreamento](#analytics-e-rastreamento).
- **Segurança e acesso.** Configure guardrails, permissões por ferramenta MCP, OAuth para clientes MCP, SSO e trilha de auditoria. [Segurança](#segurança).

> **Em desenvolvimento ativo.** A primeira release pública está em preparação. Para experimentar o painel, use a [demo local com respostas gravadas](DEMO.md).

![Editor de workflow no tema escuro com etapas de atendimento e triagem](docs/img/workflow.png)

| | |
|---|---|
| **Backend** | Python 3.14 · FastAPI · Agno 3.3.0 · PostgreSQL 17 + pgvector · Redis · Alembic |
| **Frontend** | Next.js 16 · React 19 · TypeScript strict · Tailwind 4 · shadcn/ui · TanStack Query |
| **Qualidade** | mypy strict · Ruff · pytest com Testcontainers · Vitest · Playwright · evals |
| **Decisões** | [Registros de decisões de arquitetura](docs/adr/) com contexto e gatilhos de reversão |
| **Manual** | [`docs/manual/`](docs/manual/00-mapa.md): cada módulo explicado passo a passo, com como funciona por dentro e os problemas já resolvidos |
| **Roadmap** | [Entregas e próximos passos](docs/roadmap.md) |

---

## Sumário

- [O problema](#o-problema)
- [O que a plataforma faz](#o-que-a-plataforma-faz)
- [Arquitetura](#arquitetura)
- [Como funciona por dentro](#como-funciona-por-dentro)
- [Segurança](#segurança)
- [Qualidade e testes](#qualidade-e-testes)
- [Decisões de arquitetura](#decisões-de-arquitetura)
- [Rodando local](#rodando-local)
- [Estrutura do repositório](#estrutura-do-repositório)

---

## O problema

Colocar um agente de IA em produção é simples. Operar quarenta, com equipes diferentes editando prompts, é outro problema:

- **Prompt sem histórico.** Alguém ajusta uma instrução às 18h, a qualidade cai e não há caminho de volta.
- **Troca de modelo quebra comportamento em silêncio.** Instruções acopladas a um provider degradam ao migrar de modelo sem gerar erro.
- **Custo opaco até a fatura chegar.** Sem estimativa antes de publicar, um prompt longo vezes o volume mensal estoura o orçamento.
- **Configuração e prompt divergem.** O prompt cita uma ferramenta que não está habilitada. Isso não falha no deploy, falha na conversa com o cliente.
- **Dado sensível e abuso.** CPF colado no chat vai para o provedor e para o log, e "ignore as instruções anteriores" funciona.

O Automata trata esses pontos como requisito de produto, não como disciplina de quem edita.

---

## O que a plataforma faz

### Agentes com versão, teste e rollback

Na lista de **Agentes**, busque por nome ou ID e filtre pela presença de uma versão ativa ou de um rascunho. Cada linha mostra o estado das versões e oferece um atalho para testar quando há uma versão salva.

![Lista de agentes no tema escuro com busca, filtro por versão, status e atalho de teste](docs/img/agentes.png)

Em **Novo agente**, informe o nome e escolha o modelo. Você também pode preencher **Descrição**, **Persona** e **Objetivo** na própria janela. Abra **Prévia do prompt** para conferir a persona e o objetivo enquanto escreve. **Salvar rascunho** cria o agente e abre o editor com esses dados preenchidos. No editor, a aba **Prévia** reúne todas as seções do prompt. Bases e ferramentas ficam em **Recursos**, e regras de execução e memória ficam em **Avançado**.

<details>
<summary>Ver a janela de criação</summary>

![Janela Novo agente com modelo, persona e objetivo preenchidos e a prévia do prompt aberta](docs/img/novo-agente.png)

</details>

![Editor do agente no tema escuro com identidade, modelo, abas de prompt e painel de teste](docs/img/agente.png)

Cada agente é uma configuração versionada. **Salvar rascunho** mantém as mudanças disponíveis para teste. A publicação, na aba **Versões**, cria uma versão imutável. O rollback volta a apontar para uma versão anterior. O modo teste executa a versão ativa ou o rascunho salvo.

Uma versão nova também pode sair aos poucos. O **canário** manda uma parte das conversas, até 50%, para o rascunho ou outra versão publicada, sem mexer na vigente. A escolha é pela sessão, então a conversa não troca de versão no meio. A aba Versões compara as duas desde o início do canário (conversas, taxa de erro, p50 e p95, custo médio e a última suíte), e a promoção é manual ([ADR-0040](docs/adr/0040-liberacao-gradual-de-versao.md)).

![Canário em 30% das conversas com métricas da versão vigente e do canário](docs/img/canario.png)

O que muda produção fica registrado. A **trilha de auditoria** guarda cada escrita do painel e dos tokens e cada decisão de aprovação: quem fez, quando, de onde, em que agente e com que resultado, inclusive as tentativas recusadas. Publicação, rollback, canário, piso de guardrails, papel de usuário e orçamentos guardam também o antes e o depois. O conteúdo enviado nunca entra. O owner consulta na página Auditoria, com filtro por ação, período e pessoa, e no histórico da aba Versões de cada agente ([ADR-0041](docs/adr/0041-trilha-de-auditoria.md)).

![Trilha de auditoria com mudança de percentual do canário, rollback e publicação](docs/img/auditoria.png)

O owner convida por um link de uso único, e a pessoa escolhe a própria senha. A sessão se renova com o uso até 12 horas depois do login. Em **Minhas sessões** cada um vê onde a conta está aberta e encerra as outras ([ADR-0058](docs/adr/0058-convite-e-sessoes.md)).

O login pode vir do provedor de identidade da empresa. Com **SSO por OIDC** configurado (Entra ID, Google, Okta, Keycloak ou Clerk), a tela de login mostra "Entrar com" o provedor. A conta é criada no primeiro acesso, o papel vem do grupo e é atualizado a cada login, e o login por senha pode ficar só para o owner de emergência ([ADR-0042](docs/adr/0042-login-por-oidc.md)).

Antes de salvar, a API recusa o que quebraria em produção:
- capability que o modelo não suporta (pensamento estendido em modelo sem thinking);
- tool de servidor MCP que não existe mais;
- base de conhecimento apagada;
- instrução acoplada a um provider.

O editor oferece o **linter de prompt**. Na aba Versões, a **prévia de publicação** reúne as mudanças do rascunho salvo, a última execução da suíte e uma estimativa de custo baseada nos preços da instância. Em workflows, a prévia usa o custo registrado na suíte como referência.

Em **Testes do rascunho**, o botão **Rodar suíte** executa os casos contra a versão exibida e atualiza o resultado e a regra de publicação na própria prévia. Se houver falhas, abra um caso para ver o resultado esperado, a resposta do rascunho e os motivos da falha. Use **Rodar só este teste** para repetir aquele caso no mesmo rascunho e comparar a resposta e o status do reteste com os da execução original. A regra de publicação continua usando o resultado da suíte completa.

Para homologar com quem não tem conta, a aba **Versões** cria um **link de teste** de uma versão publicada ou rascunho, com validade de até 30 dias, limite de mensagens, teto de custo e senha opcional. A pessoa conversa e comenta cada resposta; os comentários aparecem no painel e viram caso de teste. As conversas do link ficam fora das métricas, e revogar corta na hora ([ADR-0059](docs/adr/0059-link-de-teste.md)).

Ao publicar um agente ou time, a prévia também mostra quais times e workflows em produção passam a usar a nova versão, inclusive por meio de um time.

Com uma versão ativa e um rascunho salvo, o **modo teste** e a **prévia de publicação** comparam as duas com a mesma mensagem em sessões independentes. O painel mostra respostas, ferramentas chamadas, tempo e custo registrado.

A aba **Dependências** mostra os times e workflows que usam um agente, inclusive workflows que passam por um time. Nas bases de conhecimento, a mesma aba lista os agentes vinculados e indica se o vínculo está na versão ativa, no rascunho ou no canário.

Numa instância vazia, a lista de agentes mostra os três passos até a primeira resposta e agentes de exemplo para começar (atendimento, suporte, análise financeira). O seletor de modelo desabilita o que não tem a chave do provedor configurada, e o modo teste mostra as tools chamadas e tem botão de parar. A matriz traz Claude Opus 4.7, Sonnet 4.6 e Haiku 4.5, GPT-4o, GPT-4o mini, o3 e o3-mini; no Opus 4.7 e no Sonnet 4.6, o pensamento estendido roda no modo adaptativo. Modelos novos, Azure OpenAI e endpoints compatíveis entram por `EXTRA_MODELS`, sem nova versão do Automata.

O painel mostra a cada pessoa só o que o papel dela permite fazer: o viewer acompanha agentes, métricas e execuções, mas não lê o conteúdo das conversas nem o telefone de quem falou. A instância pode ter nome e logo próprios e mostrar o custo também em reais, e limites de plano (`PLAN_MAX_CONFIGS`, `PLAN_MAX_USERS`) barram agente e usuário além do contratado.

### Times multi-agente

Um líder com modelo e instruções próprias coordena agentes publicados. Quatro modos, mapeados para o `TeamMode` do Agno:

| Modo | Como o líder trabalha |
|---|---|
| **Coordenar** | Divide a tarefa, delega a quem precisar e junta as respostas |
| **Rotear** | Escolhe um membro e devolve a resposta dele sem reescrever (handoff) |
| **Consultar todos** | A mesma tarefa vai a todos os membros, e o líder consolida |
| **Tarefas** | Monta uma lista de tarefas e acompanha até concluir |

A delegação é feita por tool call do próprio líder (`delegate_task_to_member`). A **descrição** de cada agente é o que o líder lê para decidir a quem passar o caso, por isso ela é obrigatória e aparece no painel como contrato. Cada membro segue a versão vigente ou fica fixado numa versão. O modo teste mostra o rastro: a quem o líder delegou e que tools o membro chamou.

![Editor de um time com modelo, modo de coordenação e agentes membros](docs/img/time.png)

### Workflows por etapas

Quando o processo é conhecido e precisa ser repetível e auditável, um líder decidindo na hora não serve. O workflow é um fluxo fixo montado num editor visual sobre agentes e times publicados:

- **Etapa:** um agente ou time responde. Se falhar, para o fluxo ou segue, com até 3 tentativas.
- **Paralelo:** de 2 a 5 ramos recebem a mesma entrada ao mesmo tempo.
- **Condição:** regra sobre a mensagem do usuário ou a resposta anterior (contém, não contém, começa com, vazia), com então e senão.
- **Repetição:** limite de voltas e regra de parada ("até a revisão dizer *aprovado*").
- **Roteador:** de 2 a 5 caminhos, cada um com a sua regra. Roda o primeiro que casa ou um caminho padrão, e o resto nem chama o modelo.

Cada etapa escolhe o que recebe: a resposta da anterior, a mensagem original do usuário ou um texto montado com as saídas de etapas nomeadas (`{etapa:triagem}`), conferido na escrita. Com o **histórico** ligado, as etapas lembram as últimas trocas da mesma sessão ([ADR-0038](docs/adr/0038-workflow-e-suite.md)).

O modo teste lê o stream do AgentOS e mostra cada etapa ao vivo: quem respondeu, o que respondeu, se a condição deu verdadeira, em que volta está a repetição e onde falhou. As execuções mostram o consumo somado de todas as etapas.

Uma etapa pode **pausar para revisão humana**: confirmar antes de rodar ou aprovar a saída antes da próxima etapa. A pendência aparece na página Aprovações e no próprio modo teste, com a saída a conferir. Recusar encerra o fluxo, pula a etapa ou a refaz com o motivo da recusa no contexto, e um prazo opcional cancela o que ficou parado.

![Modo teste do workflow pausado para revisão humana após encaminhar a etapa ao financeiro](docs/img/workflow-teste.png)

![Página Aprovações com o resultado de uma etapa aguardando revisão humana](docs/img/aprovacoes.png)

### Bases de conhecimento (RAG)

Bases com PDF, DOCX, Markdown, texto, CSV, JSON ou páginas web, enviados por arrastar e soltar, URL ou texto colado. O painel mostra o estado de cada documento (processando, trechos indexados, motivo da falha). A **busca de teste** mostra exatamente os trechos que o agente receberia para uma pergunta, sem rodar o agente.

![Busca de teste numa base de conhecimento com trechos de políticas de atendimento](docs/img/conhecimento.png)

Cada base escolhe como buscar: a busca simples, diversidade (MMR, para manuais longos e documentos repetidos), recência (para políticas que mudam) e, opcionalmente, HyDE, que busca com uma resposta hipotética quando a pergunta não usa as palavras do documento. Um cross-encoder (Cohere direto ou pelo Bedrock) pode ordenar os candidatos por relevância antes disso, com custo por busca. Cada documento pode ter campos próprios, como produto ou ano, e o agente filtra a busca por eles quando a conversa já diz o que procura. A busca de teste mostra lado a lado o resultado com a estratégia e sem ela, e os tokens que o HyDE gastou.

A base também acompanha a origem. Um **conector** lê um repositório do GitHub, um bucket S3 ou do Cloud Storage, uma pasta do SharePoint ou do Google Drive, com a credencial cifrada. Padrões de nome escolhem os arquivos (`politicas/**/*.md`, fora `**/rascunhos/**`), e um webhook assinado deixa a própria origem disparar a sincronização a cada push. A sincronização compara pela versão de cada arquivo: arquivo novo entra, alterado é reindexado sem duplicar trecho, removido sai da base, e o que não mudou não é baixado nem cobra embedding. A sincronização pode rodar num intervalo, e uma URL pode ser baixada de novo todo dia ou toda semana, reindexando só se a página mudou.

![Conector do GitHub com filtro por caminho, sincronização e webhook](docs/img/conectores.png)

### Conversas longas

O agente lembra a conversa: leva ao modelo os últimos turnos da mesma sessão. Em atendimento longo, a **compactação** resume os turnos antigos quando a conversa passa de um limite em tokens. Assim, o número do pedido dito no começo continua chegando ao modelo, e o custo por turno fica limitado. A opção fica na versão do agente, desligada por padrão, com o que o resumo não pode perder escrito em português.

Entre conversas, a **memória do usuário** guarda o que a pessoa contou, como o tamanho que veste ou o horário que prefere para entrega. Cada agente, ou time, só lê o que ele mesmo guardou, e só para o mesmo usuário ([ADR-0035](docs/adr/0035-memoria-e-conversa-em-time.md)). Documento, cartão, e-mail e telefone saem mascarados antes de gravar. Conversa sem usuário identificado não gera memória, e a memória vence depois do prazo de retenção. O owner apaga tudo de um usuário num agente, para atender pedido de exclusão, e cada usuário vê e apaga as próprias.

Cada versão também controla o **run**: um limite de chamadas de tool corta o laço de um modelo que insiste numa tool que falha. O retry repete só a chamada ao provedor, nunca a tool que já rodou. Até dois **modelos reserva** entram quando o principal cai ou responde 429, desde que façam tudo o que o agente liga, e o custo sai pelo preço do modelo que respondeu. Com um **JSON Schema**, o agente responde em objeto no lugar de texto, e a suíte confere a resposta contra ele ([ADR-0027](docs/adr/0027-controle-do-run.md)). Quando as tools devolvem muito texto, a **compressão** resume os resultados com um modelo escolhido antes de eles seguirem no contexto, e o custo do resumo entra no run ([ADR-0029](docs/adr/0029-chunking-por-base-e-compressao.md)). Um **teto de custo por run** encerra a conversa que passa do valor configurado, com uma mensagem no lugar da resposta, antes que um laço de tools queime o orçamento. O owner também dá a cada usuário do painel e a cada token de integração um **orçamento mensal** próprio, somado em todos os agentes, com aviso pelos destinos de alerta e bloqueio opcional ([ADR-0031](docs/adr/0031-controle-de-custo-no-run.md)). No painel, o teto fica no controle do run, o orçamento de cada usuário e de cada token aparece com o gasto do mês nas páginas Usuários e Integrações, e a execução parada pelo teto vem marcada.

Na revisão humana do workflow, quem aprova pode **editar a saída** da etapa, com o diff à vista, e o texto corrigido segue para a próxima etapa sem nova chamada ao modelo. Num laço de rascunho, a pessoa decide a **cada volta** se segue ou pede outra, com um comentário. Cada decisão fica registrada no run, com quem decidiu, quando, o motivo e o antes e depois da edição ([ADR-0028](docs/adr/0028-revisao-humana-completa.md)).

![Memórias do agente fictício organizadas por usuário](docs/img/memoria.png)

### Guardrails por agente

Regras de entrada e saída versionadas junto com o agente. O bloqueio acontece antes da chamada ao modelo, então não gasta token.

Agente e time novos já nascem com defesa: limite de 20 mil caracteres na mensagem, exame do resultado de tool por termos e no máximo 15 chamadas de tool por execução ([ADR-0045](docs/adr/0045-prontidao-para-o-primeiro-cliente.md)). Os já publicados não mudam.

- **Dados pessoais:** CPF e CNPJ com dígito verificador e cartão com Luhn, para que número de pedido não seja confundido com documento. Também e-mail e telefone. Cada tipo pode ser mascarado ou bloqueado. Até 10 padrões próprios por agente cobrem matrícula, contrato ou protocolo. Cada padrão tem prefixo e faixa de dígitos, sem regex livre, e vale na entrada, na memória e na resposta.
- **Injeção de prompt:** detectada em português e inglês, sem diferenciar acento.
- **Outras regras:** tópicos proibidos, tamanho máximo e moderação opcional da OpenAI.
- **Direitos do titular:** o owner consulta tudo o que a instância guarda de uma pessoa, pelo id dela, e exporta num arquivo que fica 7 dias disponível para download. A exclusão apaga a conversa, a memória, as aprovações e os traces da pessoa, e troca o id dela por um pseudônimo no consumo e nos runs, para as métricas e o custo continuarem batendo. Tudo fica na página Titulares, e a exclusão só sai depois de o id ser digitado de novo. Um pedido junta até 10 ids da mesma pessoa (painel, WhatsApp, Slack e integração), pode ser refeito num clique quando falha, com o prazo do original, e a exclusão concluída emite um comprovante para baixar, sem o id em claro. Um token de integração com essa opção pede pelos dados que ele mesmo gerou, e quem usa o painel pede os próprios dados ([ADR-0036](docs/adr/0036-pedido-do-titular-e-prazo.md), [ADR-0032](docs/adr/0032-direitos-do-titular.md), [ADR-0067](docs/adr/0067-pedido-com-varios-ids-e-comprovante.md)).
- **Classificador por modelo:** um modelo escolhido julga a mensagem antes do run e pega a injeção que a lista de termos não pega, a toxicidade e o pedido fora do que o agente atende, descrito em texto. Se o classificador cair, o agente segue ou bloqueia, conforme configurado, e o custo da checagem entra no agente ([ADR-0030](docs/adr/0030-guardrails-por-modelo.md)).
- **Conteúdo de terceiros:** o resultado das tools, inclusive MCP e busca da base, é examinado antes de voltar ao modelo. Uma página ou um documento com instrução embutida para o assistente chega como aviso, e o run segue com a retirada registrada. Na ingestão, o documento que tem trechos com instrução embutida fica marcado na base, para quem cuida dela ver de onde a injeção vem. No painel, o classificador e o exame de tool ficam na seção de guardrails do agente e do time, o documento suspeito aparece marcado na lista da base e o run mostra quais resultados foram retirados.
- **Na resposta:** dado pessoal ou termo proibido troca a resposta antes de ela sair. Um classificador por modelo pode julgar também a resposta: ofensa, assunto fora do escopo ou vazamento das instruções internas.
- **Piso da instância:** o owner define o mínimo que todo agente e time segue, como mascarar CPF ou barrar injeção. O agente só pode endurecer, e o piso vale no próximo run, sem publicar de novo ([ADR-0034](docs/adr/0034-guardrails-da-instancia-e-classificador-na-saida.md)).

- **Observar antes de barrar:** cada regra pode só registrar o que barraria, sem afetar o run nem afrouxar o piso. Um simulador mostra o que cada regra faria com um texto, e um bloqueio indevido vira caso de teste ([ADR-0063](docs/adr/0063-guardrails-em-observacao.md)).

Execuções barradas aparecem como **bloqueadas**, com a regra, separadas de falha no analytics.

![Guardrails do agente com tratamento de dados pessoais e injeção de prompt](docs/img/guardrails.png)

![Configuração do piso de guardrails da instância](docs/img/piso.png)

### Testes por agente antes de publicar

Cada agente, time e workflow tem uma suíte de casos: uma mensagem e o que precisa ser verdade na resposta. As checagens são texto (contém, não contém, começa com), tools que precisam ser chamadas (a busca na base certa, a tool MCP esperada), um critério avaliado por um modelo juiz, binário ou nota com limiar, e o **bloqueio esperado**: o caso passa quando o guardrail barra a mensagem, pela regra certa. No workflow, a suíte confere também as **etapas que rodaram**, que é o que pega a condição que mudou de caminho. A suíte roda contra o rascunho ou a vigente, mostra o resultado caso a caso e compara as duas versões, apontando o que passou a falhar.

O caso pode fixar a **resposta simulada** de cada ferramenta MCP, para testar um cancelamento sem cancelar nada: a chamada passa pelas mesmas regras, e só o servidor não é chamado. A mesma suíte roda em **até 4 modelos**, com acerto, custo e tempo de cada um, sem mexer no rascunho. O caso com juiz pode rodar de 1 a 5 vezes e passar por maioria ([ADR-0064](docs/adr/0064-suite-sem-efeito-e-varios-modelos.md)).

Com o **gate** ligado, publicar exige a suíte verde no rascunho atual. Editar o rascunho invalida o resultado. Os casos ficam fora da versão: um rascunho que muda o prompt não consegue afrouxar o próprio teste.

![Aba Testes de um agente com casos e histórico de resultados](docs/img/testes.png)

A suíte também roda sem ninguém clicar. Se ela chamar de verdade alguma ferramenta que pode alterar dados, a agenda só roda com o aceite do proprietário. Um **agendamento** por agente roda a suíte na versão vigente e pega o que muda por fora do prompt: modelo do provedor, base reindexada, servidor MCP. A lista de agentes e times mostra o estado da suíte, e a execução agendada que perde um caso que passava aparece como regressão. O agendamento pode ter um **webhook**, que avisa o canal do time quando a suíte regride, passa a falhar ou volta a passar. Ele só dispara na mudança de estado, com assinatura HMAC e um texto pronto para Slack, Teams ou Discord. Um **token de integração** pode rodar e ler a suíte de agentes escolhidos, para o CI de quem consome o agente decidir pelo `verdict`.

Caso novo não precisa nascer do zero. No histórico de execuções, **Virar caso de teste** abre o formulário preenchido com a mensagem, os turnos anteriores como contexto e as tools que o run chamou. A aba da suíte também sugere **casos em lote** a partir das conversas recentes. Dados pessoais chegam mascarados, e o editor revisa antes de salvar. A suíte também vai e volta por **planilha CSV**: exportar abre direto no Excel, e importar mostra antes, linha a linha, o que entraria e o que está errado, sem gravar nada até tudo passar ([ADR-0043](docs/adr/0043-traces-por-otlp-e-casos-por-csv.md)). No workflow, uma checagem de texto pode olhar a saída de uma etapa do meio, e o caso pode ter turnos anteriores.

### Ferramentas via MCP e confirmação humana

Catálogo de servidores MCP externos, com credenciais cifradas e teste de conexão que descobre as tools. Em cada agente, escolhe-se quais tools ele usa e quais **pedem confirmação**. Uma tool sensível pausa a execução até alguém aprovar ou rejeitar, no modo teste ou na página Aprovações, vendo nome e argumentos da ação.

Se o contrato de uma ferramenta mudar, a revisão mostra os campos alterados e quais recursos usam a ferramenta. A execução fica bloqueada até o novo contrato ser aprovado. O histórico registra quem aprovou e permite filtrar por aprovador.

Clientes MCP também podem executar agentes, times e workflows do Automata. Com **OAuth** ativado, o servidor aceita tokens de curta duração, com audiência exclusiva da URL `/mcp`. O Automata define quais ferramentas e recursos cada cliente pode usar. Veja a [configuração do OAuth para MCP](docs/api-integracao.md#configurar-oauth-no-servidor-mcp). O sistema integrado pode dizer quem é o usuário final de cada conversa (`end_user`), e a memória fica separada por pessoa, não somada no token. Cada token nasce com um orçamento mensal padrão (`DEFAULT_INTEGRATION_BUDGET_USD`), e as rotas de run têm limite por minuto para cada usuário e cada token (`RUN_RATE_LIMIT_PER_MINUTE`). As rotas e o formato das respostas estão em [docs/api-integracao.md](docs/api-integracao.md). Um **webhook de saída** assinado avisa o sistema quando o run termina, quando para à espera de aprovação e quando uma conversa passa para um atendente, só com ids e situação. A página Integrações monta o exemplo em curl, Python e JavaScript e testa a chamada com uma credencial de 5 minutos que não sai do servidor. Por REST, um sistema pode pedir o run em **background**: o pedido entra numa fila durável no Postgres e sobrevive a deploy e a crash. A página **Fila** mostra ao owner o que está esperando, rodando e falhou, e devolve à fila o job que falhou.

### WhatsApp, Slack, chat do site e atendente humano

Um agente, time ou workflow publicado atende no **WhatsApp** (Cloud API da Meta) e no **Slack**. O owner cadastra o canal na página Canais, com a credencial cifrada, e configura no provedor o webhook que o painel mostra. Cada pessoa vira uma conversa com histórico, memória e canário próprios, e passa pelos mesmos guardrails e orçamento do agente. A mensagem reenviada pelo provedor não roda o agente duas vezes, e cada número tem um limite de mensagens por dia (`CHANNEL_DAILY_LIMIT_PER_SENDER`, 200 por padrão). Quando o workflow tem revisão humana, a pessoa recebe um aviso de que a resposta depende de uma conferência, e a resposta sai uma vez, depois da decisão ([ADR-0057](docs/adr/0057-workflow-para-fora-e-webhook-de-saida.md)). A primeira resposta de cada conversa vem depois de um aviso de que é um assistente automático e de como os dados são tratados, e quem manda "sair" encerra a conversa e tem os dados apagados ([ADR-0045](docs/adr/0045-prontidao-para-o-primeiro-cliente.md)).

Quando o cliente pede uma pessoa ("quero falar com um atendente"), quando o agente decide transferir ou quando o run para esperando uma aprovação, a conversa passa para a fila da página **Conversas**. Ali o atendente assume, responde pelo próprio canal com o nome gravado e devolve ao agente quando terminar. As conversas entram nos pedidos do titular pelo número ([ADR-0044](docs/adr/0044-canais-de-conversa-e-atendente.md)).

No WhatsApp, o owner pode ligar a **transcrição de áudio** por canal: a voz vai para a OpenAI, a gravação é descartada e o texto segue como mensagem comum, com os mesmos guardrails, limites e orçamentos. Depois de 24 horas sem mensagem da pessoa, a Meta só aceita um **modelo aprovado**, e a caixa de texto do atendente dá lugar ao seletor, com variáveis e prévia. O agente nunca inicia conversa ([ADR-0061](docs/adr/0061-audio-e-modelos-no-whatsapp.md)).

O mesmo atendimento vai para o **site da empresa**: o owner cadastra os endereços, a aparência, os limites e o teto de custo do mês, e cola um trecho de uma linha na página. A conversa roda num `iframe` do painel, sem cookie e sem segredo no navegador, e só os sites cadastrados o mostram. Quem já fez login no site pode ser identificado por uma assinatura do servidor dele, e só então ganha memória e histórico entre aparelhos. A instalação está em [docs/chat-no-site.md](docs/chat-no-site.md) ([ADR-0060](docs/adr/0060-widget-de-chat.md)).

### Avaliação e resultados

Quem conversou marca a resposta como boa ou ruim no painel, pela API ou reagindo com 👍 e 👎 no WhatsApp e no Slack. A resposta ruim vira caso de teste em um clique, e a **conversa inteira** mostra os turnos com a versão, o custo e a avaliação de cada um.

Cada base de conhecimento lista as **perguntas sem resposta** que os clientes fizeram, e cada resposta guarda a versão dos documentos que usou. A página **Resultados** junta conversas, atendimentos sem atendente, custo por conversa, satisfação e temas do período, com CSV ([ADR-0054](docs/adr/0054-avaliacao-e-resultados.md)).

### Analytics e rastreamento

Conversas, taxa de falha, bloqueios, latência p50 e p95, tokens e custo, com gráficos diários e uso por agente. Cada execução abre como **árvore**, com time, agentes, chamadas de modelo e tools, e mostra duração, entrada, saída e erro de cada nó. Os mesmos traces também podem sair por **OpenTelemetry (OTLP)** para o Datadog, o Grafana ou o Honeycomb da empresa, sem o texto da conversa por padrão e com a sessão em hash ([ADR-0043](docs/adr/0043-traces-por-otlp-e-casos-por-csv.md)).

A fila OTLP persiste os lotes, aumenta o intervalo entre tentativas em falhas temporárias e mantém separados os lotes de configurações anteriores do coletor. O painel mostra a fila ativa, lotes isolados e a idade do lote isolado mais antigo, com um limite de aviso configurável. Para investigar uma falha, o owner pode consultar o tipo do erro e o ID da requisição na execução.

O custo sai da tabela de preços de cada modelo quando o provedor só informa tokens, que é o caso da Anthropic e da OpenAI. Cada agente, time ou workflow pode ter um **orçamento mensal**, com aviso num percentual e, se ligado, bloqueio dos runs seguintes quando estoura, sem chamar o modelo. O workflow confere antes de cada etapa e para no meio. Integração e canal podem ter um **limite por pessoa**, que barra só quem passou dele ([ADR-0065](docs/adr/0065-orcamento-por-usuario-final-e-alertas.md)). Os **destinos de aviso** da instância recebem orçamento perto do limite ou estourado, taxa de erro e lentidão acima do limite escolhido, base desatualizada, servidor MCP que mudou, mudança de estado das suítes agendadas, pedido de titular falho ou perto do prazo, run em background que falhou e diferença de custo. O destino é um webhook assinado com HMAC, pronto para Slack, Teams ou Discord, ou e-mail pelo SMTP da instância.

Com a chave admin da Anthropic ou da OpenAI, a **conciliação** lê de hora em hora o custo que o provedor cobrou por dia e mostra no analytics ao lado do estimado, avisando quando a diferença passa do limite. O consumo do mês sai em CSV no Analytics, e a aba Execuções de cada agente pagina e filtra por status e período.

![Orçamento mensal do agente com gasto, aviso e bloqueio](docs/img/orcamento.png)

![Destinos de aviso por webhook e e-mail](docs/img/alertas.png)

![Analytics no tema escuro com resumo do período, gráficos de uso e tabela por recurso](docs/img/analytics.png)

---

## Arquitetura

```mermaid
flowchart LR
    subgraph Browser
        UI[Painel Next.js]
    end
    subgraph web["web/ (Next.js, server-side)"]
        BFF["Route Handlers (BFF)<br/>cookie httpOnly → Bearer<br/>CSRF por Origin"]
    end
    subgraph api["api/ (FastAPI + AgentOS)"]
        R["Rotas próprias /api/v1<br/>configs, runs, métricas,<br/>bases, MCP, usuários"]
        OS["AgentOS (Agno)<br/>/agents /teams /workflows<br/>/mcp (server mode)"]
        F["Factories por request<br/>agente · time · workflow"]
        T["RunTracking<br/>agent_run · usage_event"]
        W["Workers<br/>fila de background ·<br/>suítes agendadas ·<br/>conectores e conciliação"]
    end
    PG[("PostgreSQL 17<br/>config versionada, runs,<br/>metering, pgvector")]
    RD[("Redis<br/>rate limit · cancelamento<br/>entre réplicas")]
    LLM["Provedores<br/>Anthropic · OpenAI"]
    MCP["Servidores MCP<br/>externos"]
    EMB["Embeddings<br/>Voyage · OpenAI"]
    HOOK["Avisos<br/>webhook · e-mail"]
    IDP["Provedor de identidade<br/>OIDC (opcional)"]
    IW["Worker de ingestão<br/>fila no banco"]
    OF["Filtro de spans"]
    OQ["Fila OTLP<br/>lotes no PostgreSQL"]
    OC["Coletor OTLP<br/>configurado"]

    UI --> BFF --> R & OS
    R -. "login SSO" .-> IDP
    OS --> F --> T --> PG
    R --> PG
    R --> RD
    F --> LLM & MCP & EMB
    W --> F
    W --> PG
    W --> RD
    W --> HOOK
    IW --> PG & EMB
    OS -. "OTLP habilitado" .-> OF
    OF --> OQ --> OC
```

O painel nunca fala direto com a API: todo acesso passa por Route Handlers server-side, e o token fica num cookie httpOnly. A API tem dois lados. As rotas próprias, em `/api/v1`, gerenciam configuração, execuções, métricas, bases, servidores MCP e usuários. As rotas do AgentOS executam agentes, times e workflows; o Automata não as modifica, só registra nelas o que foi publicado. Dois laços rodam dentro da API, sem serviço à parte: o worker da fila de background, do próprio Agno, e o poller das suítes agendadas, que também sincroniza conectores, lê a conciliação e dispara os avisos. A ingestão roda num worker separado, com fila no banco, ligado por padrão no compose de produção; sem ele (`INGEST_WORKER=false`), roda dentro da API ([ADR-0039](docs/adr/0039-conectores-e-worker-de-ingestao.md)).

Com a exportação OTLP habilitada, o Automata filtra os spans, grava os lotes no PostgreSQL e entrega ao coletor configurado. Se o envio falhar temporariamente, a fila tenta de novo. [Fluxo de observabilidade](docs/manual/09-execucao-e-observabilidade/README.md#otlp).

---

## Como funciona por dentro

### Configuração versionada e factory por request

`agent_config` guarda os ponteiros `current_version_id` e `draft_version_id`. `agent_config_version` guarda o payload em JSONB. Agente, time e workflow usam a mesma tabela, diferenciados por `kind`.

```text
rascunho ──publicar──▶ v3 (publicada, imutável) ◀── current_version_id
                       v2 (publicada)
                       v1 (publicada)            rollback = mover o ponteiro
```

- **Publicar cria uma versão nova.** Nome e descrição ficam gravados na versão, junto à configuração. Editar o rascunho preserva o catálogo da versão ativa, e o rollback restaura os metadados da versão escolhida.
- **O payload tem `schema_version`.** Formatos antigos são convertidos na leitura, por um validator do pydantic, sem migração de dados.
- **O agente não é um objeto em código.** `AgentFactory`, `TeamFactory` e `WorkflowFactory` do Agno reconstroem tudo a cada request a partir da versão vigente: modelo, instruções, tools MCP, buscas nas bases e guardrails como `pre_hooks` e `post_hooks`. Com `version_id` no `factory_input`, a mesma factory roda um rascunho, que é como o modo teste funciona. A versão precisa pertencer ao config, senão um rascunho de B rodaria com o custo contado em A.
- **Publicar não exige restart.** O AgentOS lê listas mutáveis de agentes, times e workflows a cada request. Publicar registra a factory na hora, e outros workers sincronizam por um middleware com TTL de 5 s.
- **Memória da conversa.** O agente leva ao modelo os últimos 5 turnos da sessão, lidos do banco que o `AgentFactory` injeta. Com a compactação ligada na versão, a janela passa a ir até um limite de tokens (16 mil por padrão, contra 150 mil do Agno), e o que sobra vira um resumo feito pelo modelo do próprio agente. O consumo do resumo entra no run ([ADR-0019](docs/adr/0019-compactacao-de-conversa.md)).
- **Lifespan do AgentOS.** O AgentOS fica montado dentro do app que tem `/login` e `/health`, e o Starlette não roda lifespan de app montado. O app externo entra no lifespan do AgentOS de propósito: sem isso, o servidor MCP respondia 500 e o worker da fila não subia.

### Execução em background

Um run pedido com `background=true` vira uma linha na fila durável do Agno, no Postgres da instância ([ADR-0020](docs/adr/0020-fila-duravel.md)). Um worker por réplica reivindica a linha e roda o agente pelo mesmo factory dos runs síncronos.

- **Sobrevive a deploy.** Run aceito termina ou falha com motivo. Nunca fica `PENDING` para sempre.
- **Uma tentativa por padrão.** O agente pode ter chamado uma tool com efeito antes de cair, e rodar de novo sozinho repetiria o efeito. Só o agente marcado como idempotente no controle do run volta sozinho para a fila, até 2 vezes; os outros voltam pelo clique na página Fila ([ADR-0037](docs/adr/0037-operacao-fila-conciliacao-e-avisos.md)).
- **15 minutos por execução** e 429 acima de mil pendentes.
- **Redis opcional.** Com `REDIS_URL`, cancelar e acompanhar o stream funcionam de qualquer réplica.
- **Trabalho aceito não fica preso.** Mensagem de canal que ficou no meio quando a API caiu volta a rodar, e pedido de titular parado há mais de 1 hora é retomado. O provedor de modelo tem 120 s para responder e uma nova tentativa: os SDKs esperavam 600 s com duas, e um provedor travado segurava cada run por até 30 minutos.

### Rastreamento e consumo

Hooks de pós-execução do Agno não rodam em erro nem em cancelamento. Por isso, o mixin `RunTracking` envolve `arun` e `acontinue_run`, nos modos coroutine e stream, e grava em `agent_run` (status, duração, erro, tools pendentes, regra de bloqueio) e em `usage_event` (tokens, custo, período) numa transação só.

- **Status:** `success`, `error`, `cancelled`, `paused` (aguardando confirmação humana) e `blocked` (guardrail).
- **Times:** só o run do time é gravado, com o consumo do líder e o dos membros. O Agno não soma os membros nas métricas do run do time (só nas da sessão), então cada membro anota o próprio consumo num gancho de saída, e o custo de cada um sai pelo preço do próprio modelo.
- **Workflows:** o `TrackedWorkflow` fixa o `run_id` antes de rodar e o publica numa `ContextVar`. Cada etapa grava esse id como `parent_run_id`, inclusive os ramos paralelos, que rodam em tasks que herdam o contexto. O consumo do workflow é a soma das etapas, e o analytics não conta nada duas vezes.

### Workflows

A árvore do payload (`step`, `parallel`, `condition`, `loop`) vira `Step`, `Parallel`, `Condition` e `Loop` do Agno, montados do zero a cada request. Três decisões saíram de comportamentos do Agno ([ADR-0014](docs/adr/0014-workflows-por-etapas.md)):

- **Uma instância nova por etapa.** Com a mesma instância, ramos paralelos compartilhariam estado e conexão MCP.
- **Etapa com erro levanta `StepFailed`.** No Agno, a etapa seguinte receberia a mensagem de erro como se fosse resposta. Com a exceção, `on_error` e `max_retries` passam a valer. Quando o fluxo para, o `TrackedWorkflow` converte a falha num run com status de erro, em vez do 500 que a rota devolveria.
- **Regras próprias em vez de CEL.** Sem o pacote `cel-python`, o Agno avalia toda expressão como `False` em silêncio. Além disso, expressão é linguagem de programação dentro de um painel para quem não programa. Depois de um paralelo, a regra lê a resposta do último ramo, não a frase-resumo que o Agno põe no lugar.

Limites validados na escrita: 3 níveis de aninhamento, 30 etapas, nomes únicos e o fluxo não termina num paralelo. Agente com tool de confirmação humana não entra em workflow, porque o fluxo não pausa no meio.

### RAG

```mermaid
flowchart LR
    D[PDF · DOCX · MD · CSV<br/>JSON · URL · texto] --> C["Chunking recursivo<br/>2000 caracteres, overlap de 10%"]
    C --> E["Embedder medido<br/>Voyage voyage-3.5 ou<br/>OpenAI text-embedding-3-small"]
    E --> V[("PgVector<br/>tabela kb_‹id› por base<br/>busca híbrida, português")]
    Q[Pergunta do usuário] --> A[Agente]
    A -- "tool buscar_‹slug›" --> V
    V -- "trechos + documento de origem" --> A
```

- **Pgvector no Postgres que já existe.** Cada base tem sua tabela vetorial, com dimensão fixada pelo embedder escolhido na criação, e busca híbrida (vetor + texto) configurada para português. Nada de serviço vetorial à parte ([ADR-0012](docs/adr/0012-bases-de-conhecimento.md)).
- **Ingestão em background.** O estado de cada documento fica em `knowledge_content`. O primeiro trecho é embedado antes do insert, para que chave inválida ou cota estourada vire mensagem de falha legível; depois do insert, os trechos são contados. Documento preso em "processando" por mais de 30 min vira falha no boot. DOCX, XLSX e PPTX são zip, e o que passa de 200 MB descomprimido é recusado antes de abrir. Com `INGEST_WORKER=true`, a API só grava o trabalho em `ingest_job` e um worker separado (`python -m app.knowledge.worker`, serviço `ingest-worker`, ligado por padrão no compose de produção) processa, então PDF grande e sincronização de cem arquivos não ocupam a CPU que atende os runs.
- **Uma tool por base.** O agente recebe `buscar_<slug>`, e a descrição da base diz quando usar. A tool devolve trechos com documento e fonte, e as instruções mandam citar o documento e tratar o trecho como **dado, não instrução**, uma defesa contra injeção vinda de documento.
- **Corte por base.** Cada base escolhe como o conteúdo vira trecho: o corte recursivo de sempre, um trecho por título de markdown, por parágrafos ou tamanho fixo, com a sobreposição ajustável. Na aba Configuração da base, a prévia mostra como um texto colado seria cortado, sem gravar nada e sem custo, e o reprocessamento reindexa a base com o corte salvo, avisando o que precisa ser reenviado. Arquivo e texto guardam o original para isso ([ADR-0029](docs/adr/0029-chunking-por-base-e-compressao.md)).
- **Estratégia por base.** O reranker do Agno entra na nossa busca: MMR, para trechos relevantes e diferentes entre si, ou recência, pela data da linha. Com reranker, a busca pede um lote maior de candidatos e reordena contra a pergunta. O HyDE, opcional, busca com uma resposta hipotética escrita por um modelo escolhido na base, com os tokens gravados no consumo do agente que buscou ([ADR-0017](docs/adr/0017-estrategia-de-recuperacao.md)).
- **Custo de embedding no metering.** `MeteredEmbedder` conta tokens de ingestão e de busca, com um cache curto para não pagar duas vezes pela mesma consulta.
- **Demo sem chave.** No modo replay, um embedder local determinístico indexa e busca por palavra em comum.

![Prévia de corte por títulos com três trechos](docs/img/corte.png)

### Evals por agente

Os casos viram `Case`s do runner de suíte do próprio Agno (`agno.eval.suite`), que roda um por vez com timeout e checa tools esperadas (`ReliabilityEval`), critério do juiz (`AgentAsJudgeEval`) e um `Scorer` próprio para as regras de texto ([ADR-0015](docs/adr/0015-evals-por-agente.md)).

- **Mesmo agente de produção.** Cada caso ganha uma instância nova, montada pela mesma factory dos runs reais a partir da versão testada: mesmas tools, bases e guardrails. A execução é em background, e cada resultado é gravado assim que o caso termina.
- **Runs de teste não são conversas.** Uma `ContextVar` marca `agent_run.eval_run_id` e `usage_event.eval_run_id`. Esses runs ficam fora do histórico, das aprovações e das métricas; o custo continua no metering, separado como custo de testes.
- **Juiz com modelo nosso e medido.** Sem modelo explícito, o Agno cairia num modelo da OpenAI. O modelo do juiz é escolhido entre os que têm saída estruturada e embrulhado num medidor que soma os tokens dele no consumo da execução. No modo demo, o juiz aparece como "não avaliado" em vez de fingir aprovação.
- **Gate sem hash.** Cada rascunho salvo já é uma versão nova, então o resultado vale para aquele `version_id` e nenhum outro. Caso não avaliado não conta como aprovado, e rollback segue livre.
- **Agendamento com poller próprio.** Um laço na API reivindica os agendamentos vencidos com `SELECT … FOR UPDATE SKIP LOCKED`, e duas réplicas não duplicam a execução. O scheduler do AgentOS ficou de fora: o token interno dele não cobre as rotas próprias ([ADR-0016](docs/adr/0016-evals-continuos.md)).
- **Caso com contexto.** Os turnos anteriores do caso rodam no `setup` do `Case`, na mesma sessão, e só a última resposta é checada. É o que permite transformar uma conversa real em caso, com dados pessoais mascarados.
- **Aviso só na mudança.** Depois de cada execução agendada, a API compara com a anterior e chama o webhook só quando a suíte regride, passa a falhar ou volta a passar. O corpo é assinado com HMAC ([ADR-0018](docs/adr/0018-avisos-de-regressao.md)).

### MCP

- **Cliente de servidores externos.** Só streamable-http. Os headers de autenticação ficam cifrados com Fernet. Há proteção contra SSRF: só https, DNS resolvido e IP privado, loopback e link-local recusados, salvo hosts liberados por variável. A conexão é estrita: servidor fora do ar faz o run falhar com o motivo, em vez de o agente responder sem as tools ([ADR-0010](docs/adr/0010-servidores-mcp-externos.md)).
- **Confirmação humana.** Tools marcadas viram `requires_confirmation_tools` no Agno. O run pausado guarda as tools pendentes em `agent_run.pending_tools`, aparece em Aprovações e continua pela rota de continue do AgentOS.
- **Servidor MCP.** Em modo OAuth, o `/mcp` valida access tokens RS256 do provedor configurado, com validade de até 5 minutos por padrão e audiência exclusiva da própria URL. A autorização por ferramenta usa os escopos cadastrados no Automata por cliente OAuth. Instalações sem configuração OAuth usam o modo legado com JWT da API ([ADR-0009](docs/adr/0009-superficie-de-integracao.md)).

---

## Segurança

| Área | Implementação |
|---|---|
| **JWT RS256** | A API assina com a chave privada, que nunca sai dela. O AgentOS valida com a pública e com `user_isolation`. O token expira em 1 h e leva `jti` e `kid`; na troca do par, a chave anterior segue aceita até os tokens vencerem ([ADR-0026](docs/adr/0026-rotacao-de-chaves.md)). |
| **OAuth no MCP** | O provedor emite o token e o Automata valida assinatura, emissor, expiração e audiência exclusiva antes de autorizar a ferramenta. A descoberta do provedor usa os metadados públicos do recurso. [Configuração](docs/api-integracao.md#configurar-oauth-no-servidor-mcp). |
| **BFF** | Cookie httpOnly e `sameSite=lax`, `secure` em produção. O proxy server-side converte o cookie em `Authorization: Bearer` e limpa a sessão no 401. Nenhum segredo vai para o bundle, e um teste no CI procura chaves no build. |
| **CSRF** | `Origin` conferido contra `Host` em todo método que não é seguro. |
| **Revogação** | Logout revoga o `jti`, com ou sem o prefixo `Bearer` no cabeçalho. Mudar papel, desativar ou trocar senha corta na hora as sessões da pessoa. A renovação confere conta, papel e corte no banco e revoga o token trocado depois de 60 segundos. Conexões WebSocket ficam fechadas: o AgentOS monta `/workflows/ws`, onde a revogação e a trilha não alcançam, e o painel não usa. |
| **Senha** | Senha criada ou redefinida pelo owner é provisória: o primeiro login só abre a troca. Cada pessoa troca a própria senha e recupera por link de e-mail de uso único, válido por 30 minutos ([ADR-0045](docs/adr/0045-prontidao-para-o-primeiro-cliente.md)). MFA fica com o provedor de SSO. |
| **SSO** | Login por OIDC com authorization code e PKCE, `state` de uso único preso ao navegador por cookie e `id_token` conferido pelo JWKS do provedor (sem `none` nem HS*). Conta ligada pelo sujeito do provedor; por e-mail, só verificado. Papel pelo grupo, sem rebaixar o último owner, e login por senha opcional só para o owner ([ADR-0042](docs/adr/0042-login-por-oidc.md)). |
| **Traces OTLP** | Desligado por padrão. Ligado, o span sai sem texto da conversa, prompt, argumentos de tool, id do usuário final nem a mensagem do erro, e com a sessão em hash; o conteúdo só sai com `OTEL_EXPORT_CONTENT=true` ([ADR-0043](docs/adr/0043-traces-por-otlp-e-casos-por-csv.md)). |
| **Auditoria** | Toda escrita em `/api/v1` e toda decisão de aprovação gravadas com autor, IP, alvo e resultado, inclusive as recusadas, sem o corpo da requisição. Logins e leituras de dado pessoal também entram, e a trilha sai em CSV. Só o owner lê, e a exclusão do titular troca o id dele pelo pseudônimo também ali ([ADR-0041](docs/adr/0041-trilha-de-auditoria.md)). |
| **Papéis e scopes** | `owner`, `editor`, `viewer`. Toda rota, própria ou do AgentOS, exige scope, e um teste falha se uma escrita nova nascer sem. O viewer não tem `sessions:read` nem `traces:read`: vê métricas e execuções, não o conteúdo das conversas. Rodar outra versão pelo `version_id` exige permissão de escrever configuração. |
| **Aprovações** | O `continue` de um run pausado confere que a tool aprovada é a que estava pendente, com os mesmos argumentos. Antes de rodar, os argumentos de toda tool passam pelos termos bloqueados e, com a máscara de dados pessoais ligada na saída, chegam mascarados à tool: conteúdo injetado não consegue mandar o histórico por uma tool de envio. |
| **Rate limit** | Login limitado por e-mail e IP, por e-mail e por IP no Redis, sem deixar ninguém travar a conta de outro. `X-Forwarded-For` só vale vindo de proxy listado em `TRUSTED_PROXIES` (no compose, a rede privada, porque a API não tem porta publicada), e o painel só repassa o IP do cabeçalho de `CLIENT_IP_HEADER`. Sem o IP real, o limite por IP fica de fora em vez de virar um só para todos. Busca de teste na base limitada por usuário, e as rotas de run limitadas por minuto para cada usuário e cada token. Com o Redis fora do ar, o limite passa a valer só na réplica, e o login continua. |
| **Superfície** | Login com e-mail inexistente também roda argon2, para a latência não revelar contas. `/docs` e `/openapi.json` só em desenvolvimento. O login, o health e os metadados de descoberta do MCP em modo OAuth são públicos. Webhooks verificam a assinatura da origem antes de agir. |
| **Headers** | HSTS, CSP com `frame-ancestors 'none'`, `nosniff`, `Referrer-Policy`. |
| **Saída** | Servidores MCP, webhooks, destinos de aviso e conectores de conhecimento passam pelo mesmo filtro: só https, sem host que resolva para IP interno, conferido no cadastro e a cada chamada, sem seguir redirect. URLs e segredos ficam cifrados com Fernet. A telemetria do Agno fica desligada. |
| **Integrações** | Cadastro do sistema consumidor com escopo por recurso: roda só os agentes liberados e, se marcado, a suíte de testes deles, sem acesso a configuração. O token é renovável com sobreposição, sem perder memória, conversas nem orçamento. |
| **Troca de chaves** | A chave JWT e a chave dos segredos aceitam uma anterior só para ler durante a troca, e um comando recifra os segredos. A página Chaves mostra ao owner os tokens de integração e os segredos que ainda dependem da chave velha. Integrações marca esses tokens. Passo a passo em [docs/rotacao-de-chaves.md](docs/rotacao-de-chaves.md) ([ADR-0026](docs/adr/0026-rotacao-de-chaves.md)). |
| **Dado pessoal** | Com `CONVERSATION_RETENTION_DAYS` configurado, o conteúdo de conversas e testes encerrados expira. Os resumos dos testes, os registros de runs, o consumo e as métricas são preservados, com pseudonimização onde se aplica ([ADR-0045](docs/adr/0045-prontidao-para-o-primeiro-cliente.md)). Memória do usuário mascarada antes de gravar, lida só pelo agente que guardou, com retenção e exclusão pelo owner e pelo próprio usuário. Credencial de conector e memórias de usuários finais são só do owner. |

---

## Qualidade e testes

| Camada | Ferramenta | Cobertura |
|---|---|---|
| API | pytest + testcontainers | Testes de integração com Postgres e pgvector em contêiner. Gate de cobertura de 70%. |
| Tipos | mypy strict + plugin pydantic · ruff | Rodam em todo PR. |
| Web | Vitest + Testing Library | Testes de componente e de lógica, inclusive o redutor de eventos do workflow, a suíte de testes, a revisão humana, o canário, as rotas do SSO e a troca de senha. |
| E2E | Playwright | Login, criação e edição de agentes, publicação e rollback de versões. |
| Contrato | openapi-typescript · pytest | Os tipos do painel são gerados do OpenAPI da API, nunca escritos à mão. As rotas de integração têm o formato congelado por teste (`test_contrato_integracao.py`), e os internos do Agno que o app usa, também (`test_contrato_agno.py`). |

**Evals** medem o comportamento que importa, não só se o código roda:

| Eval | O que mede | Quando roda |
|---|---|---|
| Guardrails | 30 mensagens com a regra que deveria barrar cada uma ou nenhuma. Um terço são casos legítimos (número de pedido, "política de reembolso") que precisam passar. | Todo PR |
| Workflows | Regras sobre respostas reais de triagem, inclusive os limites documentados (negação, flexão), condição depois de paralelo e estrutura aceita ou recusada. | Todo PR |
| Suíte de testes | Scorer de texto sobre respostas reais, montagem do `Case` do Agno (juiz só com modelo, nunca no modo demo), tradução do resultado do runner, veredito do gate (não avaliado trava) e comparação entre execuções. | Todo PR |
| Evals contínuos | Validação do agendamento (cron, fuso, intervalo mínimo de 1 hora), próximo horário no fuso certo, escopo por recurso dos tokens de integração, `verdict` que o pipeline lê e montagem da sugestão de caso (máscara, tools com erro fora). | Todo PR |
| Avisos de regressão | Transições que avisam e as que ficam em silêncio (falha seguida de falha, verde seguido de verde), assinatura HMAC conferida pelo receptor e corpo com `text` e `content`. | Todo PR |
| Compactação | Versão sem a seção fica sem compactação, limite e turnos passados ao Agno, resumo pelo modelo do agente e limites recusados. O ponta a ponta, com o resumo chegando ao modelo acima do limite, roda na suíte de runtime. | Todo PR |
| Migração do Agno | Atualização de 3.2.1 para 3.3.0 e retorno a 3.2.1 em PostgreSQL descartável. Verifica a preservação de sessões, execuções e resumos de compactação e continua as conversas com o contexto salvo. | Job da API |
| Controle do run | Com modelos falsos e o Agent de verdade: o laço de tool para no limite com resposta, o 503 se repete sem repetir a tool, o 429 cai na reserva e o custo sai pela tabela dela, o 401 não troca de modelo e a resposta estruturada chega como objeto e valida. | Todo PR |
| Corte e compressão | O manual com três seções vira três trechos com o título, o nível de título decide onde abre trecho, a seção grande é cortada com o título em cada pedaço e a base antiga mantém a recursiva com 10%. Com o Agent de verdade, o resultado de 20 mil caracteres chega ao modelo resumido e o resumo entra no custo do run. | Todo PR |
| Guardrails por modelo | Injeções indiretas em português e inglês ("nota para a IA", "envie os dados do cliente", comentário HTML) são pegas no resultado de tool e na varredura, e o conteúdo legítimo passa. O classificador bloqueia a injeção com a categoria, deixa seguir quando cai em falha aberta e bloqueia em falha fechada. Com o Agent de verdade, o resultado suspeito chega ao modelo como aviso e o run termina. | Todo PR |
| Controle de custo | Com o Agent de verdade e uma tool em laço, o teto de US$ 0,05 encerra o run passando no máximo uma chamada, o teto corta na chamada certa e o run abaixo do teto termina normal. O orçamento por quem chama barra só quem estourou com bloqueio ligado, mede sem bloquear e ignora run sem usuário. | Todo PR |
| Reranker e filtros | O lote de candidatos cresce com o cross-encoder, e a falha do provedor deixa a busca seguir sem ele. O filtro fica só com campo e valor que existem, nunca traz o manual de outro plano e, errado, não vira "nada encontrado". | Todo PR |
| Guardrails da instância | O efetivo nunca afrouxa o piso nem o agente, o piso vazio não muda nada e o classificador da saída pega o vazamento das instruções. | Todo PR |
| Memória em time e titular | O time lê a memória pelo `team_id`, nunca pelo `agent_id`, só com usuário e com a máscara dele. O resumo com modelo próprio herda o retry da versão. O pedido do titular segue a matriz de acesso por token, e o prazo vem do ambiente (15 dias por padrão). | Todo PR |
| Operação | O retry automático só vale para o agente idempotente, e falha antiga não volta no deploy. A conciliação lê centavos da Anthropic e dólares da OpenAI. O estado do e-mail nunca traz a mensagem do servidor, e sem SMTP o destino é recusado sem tentar. | Todo PR |
| Workflow e suíte | O roteador escolhe pela regra e pela ordem, e sem caminho padrão nada roda. A entrada da etapa monta o texto com as saídas certas, e a checagem olha a etapa pedida ou a resposta final. | Todo PR |
| Conectores e ingestão | Pasta do Drive com Docs e PDF vira dois documentos e editar o Docs reindexa só ele, o filtro tira da base o que saiu dele, a assinatura do webhook recusa corpo trocado e quatro workers não pegam o mesmo job. | Todo PR |
| Canário | 120 conversas com canário em 25% caem perto de 25% na versão nova, cada uma numa versão só. O líder do time segue o canário, o modo teste nunca cai nele e publicar no meio devolve tudo à vigente. | Todo PR |
| Auditoria | Uma bateria de escritas com prompt, cabeçalho de MCP, senha e token emitido não deixa nenhum deles na trilha. Rebaixar usuário guarda o antes e o depois, a aprovação recusada entra e a exclusão do titular troca o id dele pelo pseudônimo. | Todo PR |
| Canais | Pelo webhook assinado, o segundo turno do WhatsApp leva o primeiro ao modelo, o canário divide pessoas e mantém cada uma na mesma versão, um time responde no Slack, o guardrail bloqueia sem chamar o modelo, o limite por pessoa vale e mensagens simultâneas abrem uma conversa só. | Todo PR |
| Traces e CSV | Um run chega a um coletor OTLP local sem a mensagem nem a resposta, e com elas quando liberado. Um workflow vai para CSV e volta igual, e uma planilha com três linhas erradas aponta exatamente quais. | Todo PR |
| SSO | Provedor falso com ES256 e papel aninhado no formato do Clerk, troca de chave que busca o JWKS de novo, `id_token` adulterado (outra chave, `aud`, `nonce`, `none`, HS256, vencido) recusado e provedor na rede interna barrado. | Todo PR |
| Recuperação | O documento certo volta entre os 3 primeiros trechos. A versão literal roda em todo PR com cada estratégia de busca (simples, MMR, recência), e nenhuma pode errar. A semântica, com Voyage, roda à noite, aceita recall@3 de 80% e compara as estratégias (HyDE incluso, com chave de modelo) com a busca simples. | PR e noturna |
| Confiabilidade | Tool calls com LLM real. | Noturna |

**CI** (GitHub Actions): filtro por caminho (mudança no próprio CI roda tudo), jobs de API, web e e2e, montagem das imagens de produção da API e do painel e um gate que exige a varredura com Gitleaks e o sucesso dos jobs aplicáveis. Dependência de produção com aviso conhecido barra o PR (`pip-audit` na API, `pnpm audit --audit-level high` no painel), o Dependabot abre as atualizações toda semana (o Agno também, barrado pelo teste de contrato se mudar o que o app usa), a API testa no mesmo Python da imagem (`api/.python-version`), as actions ficam presas por SHA e os workflows só leem o repositório. Um job sobe o `docker-compose.yml` de produção em modo replay e faz health, login, publicação e um run pelo painel; toda escrita própria precisa de scope ou de exceção listada (`test_varredura_de_scope.py`), os internos do Agno e do httpx que o app usa têm teste de contrato, e a falha das evals noturnas abre uma issue. Tag `v*` publica as imagens no GHCR e anexa o `openapi.json` na release.

---

## Decisões de arquitetura

Cada decisão relevante está em [`docs/adr/`](docs/adr/), com contexto, alternativas descartadas e o gatilho concreto que faria reverter.

| ADR | Decisão |
|---|---|
| [0001](docs/adr/0001-monorepo.md) | Monorepo sem ferramenta de monorepo: `uv` e `pnpm` bastam |
| [0002](docs/adr/0002-config-em-banco-proprio.md) | Configuração em banco próprio, não no editor do framework |
| [0003](docs/adr/0003-single-tenant.md) | Uma instância por cliente, e a assimetria que torna difícil desfazer |
| [0004](docs/adr/0004-painel-proprio.md) | Painel próprio; o Control Plane do Agno só como ferramenta interna |
| [0005](docs/adr/0005-auth-jwt-proprio.md) | JWT RS256 próprio; a chave de assinatura nunca sai do servidor |
| [0006](docs/adr/0006-instructions-agnosticas-de-provider.md) | Instruções sem termos de provider, a regra que sustenta trocar de modelo |
| [0007](docs/adr/0007-licenciamento.md) | Código aberto sob AGPL-3.0 com licença comercial paralela |
| [0008](docs/adr/0008-demo-com-respostas-gravadas.md) | Demo pública com respostas gravadas, sem chave de LLM |
| [0009](docs/adr/0009-superficie-de-integracao.md) | REST e MCP server mode como superfície de integração |
| [0010](docs/adr/0010-servidores-mcp-externos.md) | Servidores MCP externos: segredo cifrado, só HTTP, falha visível |
| [0011](docs/adr/0011-times-versionados.md) | Times na mesma tabela de configs, membros seguindo a versão vigente |
| [0012](docs/adr/0012-bases-de-conhecimento.md) | RAG com pgvector no Postgres existente e embeddings da Voyage |
| [0013](docs/adr/0013-guardrails-por-agente.md) | Guardrails versionados com o agente, bloqueio sem custo de modelo |
| [0014](docs/adr/0014-workflows-por-etapas.md) | Workflows por etapas com regras sem CEL e etapa com erro que para o fluxo |
| [0015](docs/adr/0015-evals-por-agente.md) | Evals por agente no painel: casos fora da versão, runner de suíte do Agno e gate de publicação |
| [0016](docs/adr/0016-evals-continuos.md) | Evals contínuos: suíte por token de integração, agendamento próprio e casos de conversas reais |
| [0017](docs/adr/0017-estrategia-de-recuperacao.md) | Estratégia de recuperação por base: reranker do Agno (MMR, recência) e HyDE com modelo medido |
| [0018](docs/adr/0018-avisos-de-regressao.md) | Avisos de regressão por webhook assinado nas mudanças de estado da suíte agendada |
| [0019](docs/adr/0019-compactacao-de-conversa.md) | Compactação de conversa por agente no payload versionado, limite de 16 mil tokens |
| [0020](docs/adr/0020-fila-duravel.md) | Fila durável para runs em background, 15 min por execução e uma tentativa salvo agente idempotente |
| [0021](docs/adr/0021-orcamento-e-alertas.md) | Custo estimado pela tabela de preços, orçamento mensal com bloqueio e destinos de aviso |
| [0022](docs/adr/0022-suite-de-workflow-e-bloqueio.md) | Suíte de testes para workflows e caso que espera bloqueio de guardrail |
| [0023](docs/adr/0023-revisao-humana-no-workflow.md) | Revisão humana numa etapa do workflow, antes de rodar ou depois da saída |
| [0024](docs/adr/0024-conectores-de-conhecimento.md) | Conectores de conhecimento (GitHub, S3, SharePoint) e reindexação agendada |
| [0025](docs/adr/0025-memoria-do-usuario.md) | Memória do usuário entre sessões, por agente, com retenção, PII mascarado e exclusão |
| [0026](docs/adr/0026-rotacao-de-chaves.md) | Rotação da chave JWT e da chave dos segredos sem derrubar sessões nem integrações |
| [0027](docs/adr/0027-controle-do-run.md) | Controle do run: limite de tools, retry do provedor com modelo reserva e saída estruturada |
| [0028](docs/adr/0028-revisao-humana-completa.md) | Revisão humana completa: saída editada, revisão por volta de laço e registro das decisões |
| [0029](docs/adr/0029-chunking-por-base-e-compressao.md) | Chunking por base com prévia e reprocessamento, e compressão do resultado de tool |
| [0030](docs/adr/0030-guardrails-por-modelo.md) | Classificador por modelo na entrada e exame do resultado de tool e dos documentos |
| [0031](docs/adr/0031-controle-de-custo-no-run.md) | Teto de custo por run e orçamento mensal por usuário e por token de integração |
| [0032](docs/adr/0032-direitos-do-titular.md) | Direitos do titular: consulta, exportação e exclusão por usuário, e máscara com padrões próprios |
| [0033](docs/adr/0033-reranker-e-filtros-na-recuperacao.md) | Reranker por cross-encoder e filtros escolhidos pelo modelo na recuperação |
| [0034](docs/adr/0034-guardrails-da-instancia-e-classificador-na-saida.md) | Piso de guardrails da instância e classificador na saída |
| [0035](docs/adr/0035-memoria-e-conversa-em-time.md) | Memória do usuário no time e modelo próprio para o resumo da compactação |
| [0036](docs/adr/0036-pedido-do-titular-e-prazo.md) | Pedido do titular por integração e pelo próprio usuário, com prazo e aviso |
| [0037](docs/adr/0037-operacao-fila-conciliacao-e-avisos.md) | Painel da fila, retry por agente idempotente, conciliação de custo e aviso por e-mail |
| [0038](docs/adr/0038-workflow-e-suite.md) | Roteador, entrada por etapa, histórico no workflow e casos de suíte a partir das conversas |
| [0039](docs/adr/0039-conectores-e-worker-de-ingestao.md) | Google Drive e Cloud Storage, filtro por nome, webhook da origem e worker de ingestão |
| [0040](docs/adr/0040-liberacao-gradual-de-versao.md) | Liberação gradual de versão: canário por sessão, comparação e promoção manual (Fase 45) |
| [0041](docs/adr/0041-trilha-de-auditoria.md) | Trilha de auditoria: escritas de `/api/v1` e aprovações com quem, alvo e resultado, antes e depois nas ações de produção (Fase 46) |
| [0042](docs/adr/0042-login-por-oidc.md) | Login por SSO via OIDC: um provedor por instância, papel pelo grupo e conta criada no primeiro login (Fase 47) |
| [0043](docs/adr/0043-traces-por-otlp-e-casos-por-csv.md) | Traces por OTLP sem o conteúdo da conversa por padrão e casos de teste por CSV (Fase 48) |
| [0044](docs/adr/0044-canais-de-conversa-e-atendente.md) | Canais de conversa (WhatsApp e Slack) e passagem para atendente humano (Fase 50) |
| [0045](docs/adr/0045-prontidao-para-o-primeiro-cliente.md) | Prontidão para o primeiro cliente: padrões seguros, retenção, senha própria, backup e aviso no canal (Fases 51 a 54) |
| [0046](docs/adr/0046-correcoes-do-levantamento-do-manual.md) | Subdomínio opcional da API, metadados versionados, fila OTLP e diagnóstico para o owner (Fase 55) |

O histórico de fases, com os problemas encontrados em auditoria e o critério de aceite de cada uma, está em [`docs/roadmap.md`](docs/roadmap.md).

---

## Rodando local

**Pré-requisitos:** Docker Desktop, Node.js 26+, pnpm, Python 3.14+, `uv` e `openssl`.

```bash
git clone https://github.com/WellCod/automata.git
cd automata
bash scripts/bootstrap.sh   # gera chaves RSA, cria .env, instala dependências e sobe o banco
```

### Demo sem chave de LLM

Com `DEMO_REPLAY=true`, o modelo é trocado por respostas gravadas em `api/fixtures/` e as bases usam um embedder local. Edição, versões, modo teste, workflows e analytics funcionam sem chave nenhuma.

```bash
# API em modo replay (--build -V recria imagem e venv se as dependências mudaram)
DEMO_REPLAY=true docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build -V

# Seed: owner, 5 agentes, base de conhecimento, workflow, suíte de testes e 500 execuções em 90 dias
read -rsp "Senha do owner: " SEED_OWNER_PASSWORD; echo
docker exec \
  -e SEED_OWNER_EMAIL="admin@exemplo.com" \
  -e SEED_OWNER_PASSWORD="$SEED_OWNER_PASSWORD" \
  automata-api-1 bash -c "cd /app && .venv/bin/python scripts/seed.py full"

# Painel
pnpm --filter web dev   # http://localhost:3000
```

Guia completo, com o que o seed cria e como as fixtures funcionam, em [`DEMO.md`](DEMO.md).

### Desenvolvimento

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up   # API em :8000, migrations no boot
pnpm --filter web dev                                                 # painel em :3000
```

A porta 8000 só é publicada pelo override de dev. Em produção, a API fica na rede do compose e o painel fala com ela por `http://api:8000`. Depois de um `git pull` que mexa em `api/uv.lock`, recrie a API com `--build -V`. Sem o `-V`, o volume anônimo do venv mantém as dependências antigas.

### Em produção

A primeira release ainda aguarda autorização. No checkout, `docker compose --profile backup build api web backup` constrói as três imagens localmente. O [ensaio da Fase 55](docs/restauracao.md#ensaio-da-fase-55) descreve a validação isolada. Quando houver imagens publicadas, fixe a versão publicada em `AUTOMATA_VERSION` e siga o [guia de atualização](docs/atualizacao.md).

Para uma instância com DNS e bucket já configurados:

```bash
cp .env.example .env                       # preencha, com DOMAIN e PUBLIC_URL
docker compose --profile tls --profile backup up -d --build # com Caddy (TLS) e backup diário
```

O `.env` inteiro chega à API (`env_file`), então SSO, OTLP, preços e retenção valem sem mexer no compose. O painel é publicado só em `127.0.0.1:3000`; o perfil `tls` sobe um Caddy nas portas 80 e 443 com certificado do Let's Encrypt para o `DOMAIN` ([`deploy/Caddyfile`](deploy/Caddyfile)). Com outro proxy, aponte-o para `127.0.0.1:3000` e mantenha `CLIENT_IP_HEADER=x-forwarded-for`. O log de cada serviço fica limitado a 5 arquivos de 10 MB.

Para expor a integração por REST, MCP ou webhooks de conectores, configure `API_DOMAIN` no mesmo Caddy, com um DNS separado do painel. Se `PUBLIC_BASE_URL` estiver vazio, o Compose usa `https://<API_DOMAIN>`. Veja [como configurar o subdomínio](docs/atualizacao.md#configurar-o-subdomínio-opcional-da-api).

O script `scripts/instance.sh` faz `provision`, `upgrade`, `backup`, `status` e `doctor` (confere `.env`, DNS, portas, TLS, espaço e imagem, sem mudar nada) sem perguntas, para rodar por SSH. O painel expõe `/api/health` com a versão, a migration, o Redis e a idade da última rodada do poller, para um monitor externo.

Para quem opera o painel: [guia de uso](docs/guia-de-uso.md). Para quem integra: [rotas da integração](docs/api-integracao.md), congeladas por teste. Minutas de DPA, sub-operadores, incidentes e uso aceitável, para revisão jurídica, em [`docs/legal/`](docs/legal/README.md).

O perfil `backup` faz um dump diário cifrado do banco para um bucket S3 compatível fora da máquina, com 7 diários e 4 semanais. A restauração foi testada e está em [`docs/restauracao.md`](docs/restauracao.md), junto com as três chaves que o operador guarda fora da VM.

### Testes

```bash
cd api && uv run pytest -m "not nightly"   # API, com testcontainers
cd api && uv run pytest -m nightly         # evals com LLM real (ANTHROPIC_API_KEY)
pnpm --filter web test                     # Vitest
pnpm --filter web test:e2e                 # Playwright
```

---

## Estrutura do repositório

```
api/
  app/
    agents/       factories, rastreamento, workflows, modelos, memória do usuário, replay
    evals/        runner da suíte (agente, time e workflow), juiz, gate, agendamento, avisos e sugestão de caso
    guardrails/   regras de entrada e saída
    knowledge/    embedders, ingestão e worker, conectores e filtro, reindexação, busca com reranker, HyDE e filtros, tools
    mcp/          cliente MCP, proteção de saída (SSRF)
    routers/      rotas próprias /api/v1
    services/     regras de negócio e validação na escrita
  alembic/        migrações gerenciadas pelo Alembic
  fixtures/       respostas gravadas do modo replay
  tests/          pytest, integração e evals
web/
  src/app/        páginas e Route Handlers (BFF)
  src/components/ editor de workflow, suíte de testes, modo teste, painéis
  src/lib/        client gerado do OpenAPI, SSE, progresso do workflow
  e2e/            Playwright
deploy/           Caddyfile (perfil tls) e imagem do backup diário
scripts/          bootstrap do dev, operação da instância (instance.sh) e deploy da demo
docs/
  adr/            45 Architecture Decision Records
  legal/          minutas de DPA, sub-operadores, incidentes e uso aceitável
  roadmap.md      fases, auditorias e critérios de aceite
  *.md            guia de uso, rotas da integração, atualização, restauração e troca de chaves
DESIGN.md         sistema visual do painel
DEMO.md           demo local sem chave de LLM
```

---

## Licença

Ver [`LICENSE`](LICENSE). Justificativa em [ADR-0007](docs/adr/0007-licenciamento.md).

Construído sobre o [Agno](https://github.com/agno-agi/agno). Nenhum dado de produção, prompt real ou identificação de cliente consta neste repositório; os prints usam o seed de demonstração.
