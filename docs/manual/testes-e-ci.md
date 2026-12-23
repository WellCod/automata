# Testes, evals e CI

O que é testado, quando roda e o que barra um PR.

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

## Como rodar

```bash
cd api && uv run pytest -m "not nightly"   # API, com testcontainers
cd api && uv run pytest -m nightly         # evals com LLM real (ANTHROPIC_API_KEY)
pnpm --filter web test                     # Vitest
pnpm --filter web test:e2e                 # Playwright
```
