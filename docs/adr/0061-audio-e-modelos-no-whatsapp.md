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

## Detalhes da implementação

Migration 0091. Código em `api/app/channels/`: `audio.py`, `voice.py`, `window.py` e `templates.py`.

### Áudio

- **Oferta.** `GET /api/v1/channels/transcription-models` lista os modelos com preço conhecido, e só com `OPENAI_API_KEY` e fora do modo demo. Hoje é um só, o `gpt-transcribe`, a US$ 0,0045 por minuto. Os `gpt-4o-transcribe` e o `whisper-1` ficaram de fora porque a OpenAI os desliga em 26/02/2027. Modelo sem preço não é oferecido: o gasto dele não contaria nos orçamentos.
- **Formato.** Só `audio/ogg`, que é a gravação de voz do WhatsApp e o formato cuja duração dá para medir sem dependência nova. Arquivo mp3, m4a ou amr recebe a resposta de hoje. Tetos: 2 MB e 5 minutos.
- **Duração.** Vale o maior entre a soma dos pacotes Opus e a posição final declarada, para o arquivo que mente não passar do teto.
- **Download.** O endereço vem da Graph API pelo id da mídia, e não do webhook, porque ele vale 5 minutos e a retomada passa disso. O token só vai para `https://lookaside.fbsbx.com`, porta 443. Redirecionamento e corpo comprimido são recusados, e o teto de bytes é conferido no stream.
- **Fila.** O áudio fica em `transcribing`, e o que a pessoa escreve depois espera o texto dele. Pronto, vira mensagem comum: palavra de saída, pedido de atendente, guardrails, retenção e titular valem. Com uma pessoa atendendo, o áudio também é transcrito.
- **Orçamento.** Os tetos do agente, de quem chama, da pessoa e da instância são conferidos antes do download. O custo entra em `usage_event` com o agente, a pessoa e o run do turno.
- **Aviso.** A frase vai junto do aviso de primeiro contato. Quem já tinha sido avisado recebe só a frase, antes da próxima resposta (`channel_conversation.audio_notice_at`). Se o envio dela falhar, a voz não sai da instância. Canal sem aviso de primeiro contato continua sem avisar, e a tela mostra isso ao owner.
- **O que fica.** Nem o áudio nem o id da mídia. A mensagem guarda o texto e a marca `from_audio`.

### Cobrança repetida

O reenvio da Meta é recusado na gravação. A marca `transcription_started` é gravada antes da chamada à OpenAI, e a retomada que a encontra não chama de novo: pede que a pessoa escreva. Sobra um caso: se a API cair entre a OpenAI cobrar e o banco gravar, aquele áudio foi cobrado e o custo não aparece aqui. O mesmo vale para a chamada que passa do prazo de 45 segundos.

### Janela e modelos

- **Janela.** Conta da hora do WhatsApp na última mensagem da pessoa. Uma recusa da Meta por janela (131047), no envio ou no webhook de status, fecha a nossa até a próxima mensagem. Reação não abre a janela.
- **Leitura.** `GET /{conta}/message_templates` pelo cursor, até 10 páginas de 100. O endereço `next` que a Meta devolve não é usado. O filtro por aprovado é feito aqui.
- **Cadastro.** O ID da conta do WhatsApp Business é opcional, não é segredo e fica em `channel.business_account_id`. Não há credencial nova, então a rotação de chaves não muda.
- **Suportado.** Cabeçalho de texto, corpo, rodapé e botões de resposta rápida, telefone e URL fixa, com variáveis numeradas ou nomeadas. O resto aparece desabilitado com o motivo. O toque na resposta rápida chega como texto.
- **Envio.** `POST /api/v1/conversations/{id}/template`, só de quem está com a conversa. A definição é relida da Meta e as variáveis são conferidas contra ela. Vale também dentro da janela, embora a tela só ofereça fora.
- **Clique repetido.** A tela gera um `request_id` por preenchimento, e a linha `sending` é gravada com a conversa travada antes do envio. O mesmo id só sai de novo se a Meta recusou. Sem resposta dela, a API devolve 409 e o atendente decide.
- **Quem saiu.** Exclusão pendente, ou palavra de saída como última mensagem quando a exclusão falhou, recusa o envio.
- **Trilha.** Modelo, idioma e quantidade de variáveis, sem o texto delas.

### Assumido da documentação em 2026-12-23, sem conta real

- **Host da mídia.** A Meta não documenta uma lista. `lookaside.fbsbx.com` é o do exemplo do webhook de áudio. Se ela usar outro, a transcrição falha com "endereço de mídia fora da Meta" e o log traz o host.
- **Áudio.** `mime_type` da gravação é `audio/ogg; codecs=opus`, e a mensagem traz `timestamp`.
- **Modelos.** Variável posicional por padrão. A regra de não aceitar quebra de linha, tabulação e mais de quatro espaços seguidos vem de relatos de erro, não da referência.
- **OpenAI.** Cobrança por minuto, com os segundos em `usage`. Sem eles vale a duração medida.
- A cobrança da Meta pela mensagem de modelo não entra no custo do Automata.
