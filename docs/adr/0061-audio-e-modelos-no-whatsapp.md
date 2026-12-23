# ADR-0061 — Áudio e modelos de mensagem no WhatsApp

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

O canal responde áudio com um pedido para escrever, e o atendente não consegue retomar a conversa depois da janela de 24 horas do WhatsApp.

## Decisão

**Áudio transcrito** por um modelo de transcrição da OpenAI escolhido no canal, desligado por padrão. Teto de tamanho e duração, download só do endereço da Meta, áudio descartado depois da transcrição e texto tratado como mensagem comum, com os mesmos guardrails. O custo entra como custo lateral do agente.

**Modelos de mensagem** aprovados na Meta são lidos da conta e só o atendente os envia, com as variáveis preenchidas e uma prévia. O agente nunca inicia conversa. Passadas as 24 horas, a tela troca a caixa de texto pelo seletor de modelo.

## Alternativas descartadas

- **Transcrever sempre:** manda voz, que é dado pessoal, para mais um provedor sem o owner decidir.
- **Criar modelo pelo painel:** a aprovação é da Meta e já tem tela própria.

## Consequências

- O operador precisa dizer aos contatos que o áudio é transcrito; o aviso do canal ganha essa frase quando a opção está ligada.
- Falta testar com uma conta real da Meta: só há servidor falso nos testes.
