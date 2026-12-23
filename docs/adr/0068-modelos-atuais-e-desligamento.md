# ADR-0068 — Modelos atuais, preço por faixa e aviso de desligamento

**Status:** Proposto
**Data:** 2026-12-23

## Contexto

A matriz parou nos modelos do começo do projeto. A OpenAI já desligou o `o3-mini` (23/10/2026) e o `o3` (11/12/2026), e desliga o `gpt-4o` e o `gpt-4o-mini` em 14/01/2027. Um agente publicado num deles para de responder, e nada no painel avisava.

Trocar os nomes não basta, porque os modelos novos mudaram regras:

- **O raciocínio fica preso à conversa.** O Claude atual assina o raciocínio junto com tudo o que veio antes. Em contas da Anthropic criadas a partir de 31/08/2026, reenviar o raciocínio com o histórico mudado dá erro 400. O Automata muda o histórico por desenho: janela de turnos, compactação, compressão de resultado e memória no prompt.
- **A OpenAI separou as APIs.** No `gpt-6.1-terra`, ferramenta só funciona pela Responses API. No `gpt-6-luna`, a Chat Completions só aceita ferramenta com o raciocínio desligado.
- **O preço muda com o tamanho do prompt.** O Haiku 5.5 custa cinco vezes mais acima de 100 mil tokens de entrada, e os GPT-6 têm outra faixa acima de 272 mil.

## Decisão

**Oito modelos novos, e os antigos ficam.** Entram Fable 5.2, Opus 5.6, Sonnet 5.6 e Haiku 5.5, da Anthropic, e GPT-6.3 Astra, 6.2 Sol, 6.1 Terra e 6 Luna, da OpenAI. Os ids antigos continuam na matriz: a versão salva é imutável, precisa abrir no editor, e o histórico precisa de preço.

**Claude atual com descarte do raciocínio antigo.** Toda chamada pede `prefix_mismatch_behavior: "drop_block"`. Com o histórico mudado, o provedor ignora o raciocínio anterior e responde. O modelo sempre pensa, e a opção "pensamento estendido" decide se o resumo volta para o painel. O limite de saída sobe para 16 mil tokens, porque o raciocínio conta nele.

**GPT-6 pela Responses API, com `store=False`.** O padrão da API guarda a conversa na OpenAI, onde a exclusão do titular e a retenção do Automata não chegam. O raciocínio volta cifrado e é reenviado pelo próprio Automata.

**Custo por chamada.** O Agno entrega ao final os tokens somados do run, e dez chamadas curtas pareceriam uma longa. Os modelos novos gravam o custo em cada chamada, na faixa dela. Onde só existe o total, vale a faixa de cima quando ele passa do limite: o orçamento erra para mais, nunca para menos. O custo do run passa a somar modelo por modelo, porque o total informado só cobre as chamadas que vieram com valor.

**Desligamento à vista, sem bloqueio na escrita.** A data e o substituto ficam em `app/agents/shutdowns.py`. O painel não oferece o modelo desligado, marca o que vai sair e avisa quem ainda usa. A página da instância ganha a parte **Modelos em uso**. A API não recusa salvar: impedir a correção de um prompt por causa do modelo atrapalharia quem está consertando o agente.

**Recusa do provedor com texto.** Os modelos novos podem recusar um pedido com resposta 200 e sem texto. A pessoa recebe uma frase no lugar de uma resposta vazia.

## Alternativas descartadas

- **Trocar o modelo dos agentes sozinho.** Muda o comportamento sem ninguém pedir, e contradiz a versão imutável ([ADR-0002](0002-config-em-banco-proprio.md)).
- **Tirar os modelos desligados da matriz.** A versão salva deixaria de abrir, e o histórico perderia o preço.
- **Remover o raciocínio do histórico por conta própria.** Repetiria a conferência do provedor, e perderia o raciocínio também quando ele ainda vale.
- **GPT-6 pela Chat Completions sem raciocínio.** Não atende o Terra e tira do modelo o que ele faz melhor.
- **Cobrar sempre a faixa de cima.** Multiplicaria por cinco o custo mostrado do Haiku, e o orçamento pararia agentes à toa.

## Consequências

- Quem está em `o3` ou `o3-mini` precisa trocar o modelo e publicar. Rode a suíte antes: a troca muda a resposta.
- A lista de desligamentos é mantida à mão, junto com a tabela de preços.
- O raciocínio descartado pode baixar um pouco a qualidade depois de uma compactação. É o preço de não receber erro.
- O modelo pensa também quando é juiz ou classificador, com mais tokens e mais espera do que os antigos.
- O prazo de 120 s por chamada vale para os modelos novos. Resposta longa sem stream no Fable pode passar dele.
- Um modelo GPT-6 colocado por `EXTRA_MODELS` continua indo pela Chat Completions.
- Conferido na documentação dos provedores e com testes sem rede. Falta rodar com chaves reais.
