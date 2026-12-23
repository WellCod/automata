# ADR-0065 — Orçamento por usuário final e por workflow, e alertas com limite próprio

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

O orçamento por chamador para na integração: um usuário final sozinho gasta o de todos. Workflow não tem orçamento. O alerta de erro tem limites fixos, e a latência não tem alerta.

## Decisão

**Usuário final e remetente.** A integração e o canal ganham um teto mensal por pessoa, um valor só para todas, conferido junto com os outros antes do run. Os tetos são cumulativos.

**Workflow** ganha orçamento próprio, somado das etapas e conferido antes do início e antes de cada etapa. Estourou no meio, o fluxo para com o motivo gravado.

**Alertas.** O owner escolhe, por instância e com exceção por agente, a taxa de erro, o p95 de latência, o mínimo de execuções e a janela. Os valores atuais viram o padrão.

**O que cada parte gastou.** O run do time guarda o consumo por membro, e o painel mostra a tabela de preços em uso com os modelos sem preço.

## Alternativas descartadas

- **Um orçamento cadastrado por pessoa:** não escala para usuário final anônimo.
- **Alerta por desvio estatístico:** pede volume que a maioria das instâncias não tem.

## Consequências

- Revisa o ADR-0021 e o ADR-0031 onde diziam que workflow não tem orçamento.
- O limite por pessoa depende de o integrador mandar o mesmo `end_user`.

## Detalhes da implementação

**Pessoa**

- **Identidade.** No canal, o remetente do webhook assinado. Na integração, o `factory_input.end_user` mandado com a credencial do sistema. O valor não sai da conversa nem do modelo.
- **Sem `end_user`, um balde só.** Vale também para todo o `/mcp`. Recusar a chamada quebraria integrações em uso, e deixar passar sem teto daria um jeito de escapar dele.
- **Run retomado por outra pessoa.** O gasto depois de uma aprovação ou revisão segue de quem pediu, não de quem decidiu. No canal, o run tem o id da mensagem, que diz o remetente. Na integração, a pessoa vem do consumo já gravado do run; se ele pausou antes de gastar, o consumo de depois fica sem pessoa.
- **Só um hash no consumo.** `usage_event.person_key` resume a integração ou o canal com a pessoa. Exclusão do titular e retenção apagam o dos meses fechados; o do mês corrente fica, para a exclusão não devolver o limite (mesma regra do ADR-0031).
- **Mensagem sem valores**, para quem conversa e no registro do bloqueio.

**Workflow**

- **O consumo continua no agente da etapa.** `usage_event.workflow_config_id` só diz em qual fluxo ele aconteceu, então analytics e teto da instância não contam em dobro.
- **Estouro no meio vira `blocked`**, com `budget_exceeded` e a etapa em `block_detail`, mesmo com a etapa marcada para seguir em erro.
- **A retomada não barra o início:** a decisão da pessoa é registrada, e o fluxo para antes da próxima etapa.
- **A suíte do workflow também conta e também é barrada**, como já é no agente.

**Corridas.** Os dois tetos leem o gasto no banco a cada conferência, sem o cache de 30 segundos dos outros. Não há reserva: execuções simultâneas podem passar juntas, e o excesso é o que já estava rodando. É o que os tetos atuais aceitam.

**Alertas**

- **A exceção substitui todos os valores**, não só os que mudam: quem lê o agente vê a regra inteira.
- **O p95 começa desligado** e conta só as respostas. O erro costuma voltar rápido e esconderia a lentidão.
- **Um aviso por hora, ou por janela quando ela é maior.** Sem aviso de volta ao normal, porque o pico de erro não tinha.

**Base e servidor MCP** (item da Fase 62, sem ADR próprio)

- **Base:** o sinal é a última vez que o conteúdo entrou ou foi conferido na origem (`last_ok_at`), não a última mudança. Sincronização avisa na segunda falha seguida.
- **MCP:** só ferramenta já aprovada que mudou ou sumiu, pelo catálogo que os runs e o teste de conexão gravam. O poller não conecta por conta própria: servidor fora do ar viraria aviso falso, e a credencial seria usada sem ninguém pedir. A mudança num servidor que ninguém usa só aparece no próximo teste.
- **`alert_episode`** guarda o que já foi avisado. Só item novo avisa.
