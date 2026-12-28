# ADR-0070 — WhatsApp: pessoa sem telefone visível, mensagens interativas, mídia e custo

**Status:** Proposto
**Data:** 2026-12-28

## Contexto

O canal só rodou contra servidor falso. A leitura da documentação da Meta em 2026-12-28 mostrou diferenças que o código não trata:

- **O telefone deixou de ser garantido.** Quem usa nome de usuário pode chegar sem `messages[].from`, só com o id por empresa (BSUID) em `from_user_id`. `whatsapp_messages` descarta mensagem sem `from`: a API responde 200 e a pessoa fica sem resposta.
- **Conversa passou a custar.** Desde 2026-10-01, a mensagem livre dentro da janela de 24 horas é cobrada depois de 1.000 entregues por número e mês, e a de utilidade é cobrada na janela. A ADR-0061 deixou a cobrança da Meta fora do custo.
- **Botão, lista, imagem e documento** recebem hoje o aviso de "só texto".

## Decisão

**Identidade em tabela própria.** `whatsapp_identity` liga telefone e BSUID à mesma pessoa. Mensagem com os dois grava os dois; mensagem com um só acha a pessoa pelo que veio. O `user_id` que já existe não muda. Pessoa vista primeiro só com BSUID ganha `whatsapp:<bsuid>` e fica com ele quando o telefone aparece. O envio usa `recipient` no lugar de `to`.

**Troca de número não junta conversas.** O BSUID muda quando a pessoa troca de número. Ela começa como pessoa nova: juntar por engano entregaria o histórico de alguém a outro.

**Telefone só quando precisa.** O atendente pode pedir o contato pelo botão da própria Meta (`REQUEST_CONTACT_INFO`). O agente não pede sozinho.

**Mensagens interativas com limite conferido aqui.** Até 3 botões de 20 caracteres, ou lista de até 10 opções. O agente as envia por uma ferramenta do canal, com o texto passando pelos mesmos guardrails de saída. O toque volta como mensagem comum.

**Imagem e documento recebidos** são desligados por padrão, como o áudio. Imagem vai ao modelo que enxerga; documento tem o texto extraído no worker de ingestão, com os tetos da base de conhecimento, e não entra na base. O arquivo não fica guardado.

**Custo do canal separado do custo do modelo.** O webhook de status traz se a mensagem foi cobrada e a categoria. O valor vem de uma tabela que o owner preenche por categoria, com data. Sem valor, a tela mostra a quantidade e diz que falta o preço. O custo do canal conta no teto da instância.

## Alternativas descartadas

- **Trocar tudo para BSUID:** perderia o vínculo das conversas e memórias atuais, e o SMS e a voz precisam do telefone.
- **Preço da Meta fixo no código:** muda por país, moeda e categoria, e a conta em reais tem tabela própria.
- **Guardar os arquivos recebidos:** dado pessoal sem uso definido.

## Consequências

- Titular, retenção e exclusão passam a olhar as duas identidades.
- A imagem segue fora do classificador de entrada (ADR-0030), e a tela avisa ao ligar.
- A mudança de 2026-11-05 da Meta não altera isto: traz códigos de erro novos e o id comum a um grupo de empresas em mais respostas.
- Quem conversou pelo telefone e volta sem ele antes de a ligação existir começa como pessoa nova.

## O que me faria reverter

A Meta voltar a mandar o telefone em toda mensagem, ou o teste com número real mostrar outro formato.
