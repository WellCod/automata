# ADR-0074 — E-mail como canal de conversa e de campanha pelo Amazon SES

**Status:** Proposto
**Data:** 2026-12-28

## Contexto

O Automata só manda e-mail de aviso, por SMTP (ADR-0037). E-mail de atendimento precisa receber, manter o fio da conversa e cuidar de reputação. Gmail exige SPF, DKIM e DMARC de quem envia em volume, descadastro com um clique em marketing e queixa de spam abaixo de 0,3%.

## Decisão

**Amazon SES como primeiro provedor.** Envia, recebe (S3 e SNS) e avisa devolução e queixa. O modo de teste dele, com 200 mensagens por dia para endereços verificados, basta para estudar. O `boto3` já é dependência.

**O fio vem do endereço, não do assunto.** A resposta volta para um endereço com identificador assinado da conversa. `In-Reply-To` e `References` são segunda opção. O identificador acha a conversa, mas não prova quem escreveu.

**Remetente só vale com DMARC aprovado.** Sem isso, a mensagem entra como contato não conferido, sem histórico nem memória.

**Sem conversa entre robôs.** Resposta automática é reconhecida pelos cabeçalhos e não aciona o agente. Há teto de respostas por conversa e hora.

**HTML recebido vira texto.** Nada de imagem remota nem HTML de terceiro na tela. Anexo segue as regras de documento da ADR-0070.

**Campanha usa domínio de envio separado** do atendimento, com `List-Unsubscribe` de um clique (RFC 8058). O descadastro é uma rota pública com token assinado que só aceita `POST`: visita de antivírus ao link não descadastra ninguém. Devolução definitiva e queixa entram na supressão.

## Alternativas descartadas

- **IMAP e SMTP de uma caixa comum:** sem aviso confiável de devolução e queixa, e com senha de caixa guardada aqui.
- **Servidor de e-mail próprio:** reputação e operação que o projeto não quer ter.
- **Um domínio só:** uma campanha ruim derrubaria a entrega do atendimento.

## Consequências

- O canal só liga depois de conferir SPF, DKIM e DMARC no DNS.
- O recebimento do SES não existe em toda região: a escolha da região entra no guia.

## O que me faria reverter

Um segundo provedor pedido por alguém. A interface já separa envio, recebimento e eventos.
