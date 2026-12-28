# ADR-0075 — SMS e RCS por provedor, com simulador por padrão

**Status:** Proposto
**Data:** 2026-12-28

## Contexto

SMS alcança qualquer aparelho e RCS traz marca e botões. Os dois passam por operadora, e as regras no Brasil apertaram:

- a Anatel mandou, em novembro de 2026, bloquear código curto sem cadastro e proibiu dividir código entre empresas;
- pela Twilio, número comum brasileiro serve só para mensagem entre pessoas; código curto leva de 2 a 4 semanas e remetente com nome, cerca de 10;
- a Twilio proíbe marketing fora de 9h às 22h e aos domingos;
- o cadastro de RCS da Twilio não lista o Brasil, e a aprovação passa por operadora.

## Decisão

**Twilio como primeiro provedor,** com a interface de provedor da ADR-0073. A assinatura `X-Twilio-Signature` é conferida em todo webhook.

**Aceite no simulador e em aparelho de teste.** Envio real em massa no Brasil depende de cadastro de empresa e fica fora do critério da fase.

**Custo por parte, mostrado antes.** Um acento pode reduzir a parte de 160 para 70 caracteres. O editor conta as partes, mostra o custo e oferece tirar os acentos.

**Horário pela região da pessoa.** O DDD indica o fuso; na dúvida, vale a janela que serve a todos.

**RCS cai para SMS uma vez só.** A troca acontece quando o provedor confirma que o aparelho não aceita RCS, não por demora. O canal que entregou fica gravado.

**SMS não carrega dado pessoal nem link encurtado.** O texto é visível na tela bloqueada, e link encurtado é marca de golpe.

## Alternativas descartadas

- **RCS direto com o Google:** cadastro e contrato que não cabem num estudo.
- **Código de acesso (OTP) por SMS:** outro produto, com fraude própria.
- **Agregador nacional desde já:** bom para uso real; entra pela mesma interface quando houver empresa para cadastrar.

## Consequências

- O canal mais fácil de programar é o mais difícil de ligar de verdade.
- "PARAR" por SMS alimenta a mesma supressão das campanhas.

## O que me faria reverter

Uma empresa com código curto ou RCS aprovado em outro provedor.
