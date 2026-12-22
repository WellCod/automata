# ADR-0049 — Prazo e aviso de pendência humana

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Quando uma ferramenta exige confirmação (ADR-0010), o run pausa e espera uma pessoa. A revisão de etapa de workflow tem prazo (ADR-0023) e o poller cancela a vencida; a aprovação de ferramenta não tinha. Sem decisão, ela ficava em Aprovações para sempre, e aprovar semanas depois executava uma ação pedida em outro contexto.

Também ninguém era avisado. A aprovação e a conversa de canal passada para atendente (ADR-0044) dependiam de alguém abrir a página certa.

## Decisão

**Prazo por agente, na seção `run`.** Campo `approval_timeout_hours`, de 1 a 720 horas, padrão 72; `null` é sem prazo. Em time, vale o do líder, também para ferramenta de membro: quem pausa é o time.

- O prazo é calculado na pausa e gravado na própria pendência (`agent_run.pending_tools`). Mudar a configuração vale para as próximas pausas. Não há migration.
- O poller que vence a revisão de workflow vence a aprovação na mesma rodada: run `cancelled`, `stop_reason=approval_timeout` e uma entrada no registro de decisões com o nome da ferramenta.
- O Agno não conhece esse prazo. Entre o vencimento e a rodada do poller, quem recusa a decisão atrasada é o guard do `continue`, com 409.

**O padrão vale também para versão já publicada.** É a exceção à regra do ADR-0027, em que a seção `run` nasce toda desligada para não mudar agente publicado. Aprovação eterna é o defeito que este ADR corrige, e exigir versão nova o manteria em todos os agentes atuais. Pendência criada antes da atualização não tem prazo gravado e continua sem vencer.

**Aviso de espera, nos destinos da instância** (ADR-0021). Dois eventos, porque quem aprova e quem atende costumam ser equipes diferentes:

- `approval.waiting`: ferramenta ou etapa esperando decisão.
- `conversation.waiting`: conversa com atendente em que a última resposta que saiu é anterior à mensagem do cliente ou ao aviso de passagem.

O aviso sai quando a espera passa de `PENDING_ALERT_MINUTES` (padrão 15; 0 desliga), uma vez por pendência, travado em `alert_sent` como os outros. A janela é o hash da pendência (run e chamadas, ou conversa e início da espera): o mesmo run que pausa de novo, ou o cliente que volta a esperar, é outra pendência. O corpo leva o nome do agente ou do canal e o tempo, nunca quem pediu, os argumentos ou a mensagem.

## Alternativas descartadas

- **Coluna de prazo em `agent_run`.** Daria para indexar, mas só há poucos runs pausados por vez e a revisão de etapa já guarda o prazo na pendência.
- **Vencer como recusa, retomando o agente.** O modelo responderia sozinho dias depois, com custo e sem ninguém esperando.
- **Prazo só em agente novo**, pelo `with_safe_defaults` do ADR-0045. Deixaria o defeito nos agentes que já existem.
- **Um evento só para as duas esperas.** Obrigaria quem atende conversa a receber aviso de aprovação de ferramenta.
- **Minutos por destino ou por agente.** Mais uma tela por um número que raramente muda.
- **Repetir o aviso até alguém decidir.** Vira ruído; a pendência continua visível no painel.

## Consequências

- Agente publicado passa a cancelar aprovação parada há 72 horas sem nova publicação. Quem depende de prazo maior ajusta o campo antes de atualizar.
- O prazo e os avisos dependem do poller (`EVAL_SCHEDULER_ENABLED`). Sem ele, a decisão atrasada ainda é recusada, mas o run fica pausado.
- Na primeira rodada depois de assinar o evento, as pendências antigas geram um aviso cada.
- A conversa que teve só falha de envio conta como não respondida.
