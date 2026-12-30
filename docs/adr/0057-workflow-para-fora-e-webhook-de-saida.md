# ADR-0057 — Workflow em integração e canal, e webhook de saída

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Token de integração e canal só aceitam agente e time. O integrador que dispara um run longo precisa ficar perguntando se terminou.

## Decisão

**Workflow entra nos dois.** A integração e o canal aceitam workflow publicado. No canal, workflow com revisão humana é aceito: a pessoa recebe um aviso de que a resposta depende de uma conferência, e a resposta sai quando a decisão chegar. Workflow com ferramenta sob confirmação segue recusado, como hoje.

**Webhook de saída por integração.** URL e segredo próprios, com a mesma assinatura HMAC, conferência de endereço e entrega com novas tentativas dos webhooks da suíte (ADR-0018). Eventos: run terminou, run pausou para aprovação, conversa passou para atendente. O corpo leva ids e situação, sem o conteúdo da conversa.

**Kit do integrador.** Exemplos em curl, Python e JavaScript montados com o endereço da instância e o config escolhido, e um "testar agora" que chama a API com uma credencial de 5 minutos.

## Detalhes da implementação

**Token.** `integration.workflow_ids` guarda os liberados e vira `workflows:<id>:read|run`. A emissão e a mudança de acesso recusam workflow sem versão publicada e o que tem etapa com ferramenta sob confirmação. A factory do workflow ganhou o vínculo entre sessão, integração e titular que já valia para agente e time; as etapas usam a sessão e o usuário do run do workflow, então entram na exportação e na exclusão do titular. A suíte de workflow também pode ser liberada no token.

**Canal.** O run usa o id da mensagem, como nos agentes. Quando ele para numa revisão, a mensagem do cliente fica em `review` e a pessoa recebe o aviso. A entrega da resposta parte do banco: quem retoma o run tenta na hora, e o poller procura a cada minuto as mensagens em `review` cujo run já saiu da pausa. Assim não importa em que réplica a decisão chegou. A trava da conversa e a troca de `review` por `processing` garantem uma entrega só. Recusa, prazo vencido, cancelamento e falha têm cada um a sua mensagem. Se uma pessoa da equipe já assumiu, a resposta fica registrada na conversa e não sai.

**No máximo uma vez no canal, ao menos uma vez no webhook.** Uma queda entre reservar e enviar a resposta do canal deixa a mensagem como falha, porque não dá para saber se saiu, e repetir para um cliente é pior. No webhook é o contrário: a entrega repete com o mesmo `delivery_id`, e o destino descarta.

**Fila própria no Postgres.** O evento entra em `integration_delivery` na mesma transação do run ou da passagem. Um executor de quatro threads entrega logo depois, uma por vez para cada integração, e o poller retoma o que sobrou. São seis tentativas em cerca de oito horas e meia; 4xx encerra, menos 408 e 429. O envio, a assinatura e a conferência de endereço são os de `app/evals/webhook.py`. A entrega encerrada sai em sete dias. Cada tentativa tem 30 segundos no total, além dos 10 por operação (revisão de 2026-12-30).

**O que gera evento.** Só o run pedido pela integração: etapa de workflow e caso da suíte não geram. A passagem para atendente avisa as integrações que têm liberado o config do canal.

**Testar agora.** A credencial nasce, chama a API dentro do processo, passando pelos mesmos middlewares da porta de entrada, e é revogada no fim. O token não vai na resposta. Ela leva a marca `scope_ceiling`: a troca dos scopes gravados pelos atuais, que vale para as outras credenciais, aqui só pode tirar acesso. Não conta nas duas credenciais ativas nem aparece na lista; fica na trilha. O teste não passa pelo endereço público, que é conferido à parte por `GET {base}/health`.

## Alternativas descartadas

- **Guardar quem espera na memória do processo que pausou:** a decisão chega em outra réplica ou depois de um deploy, e a resposta nunca sairia.
- **Devolver a credencial de teste ao navegador:** o teste ficaria mais fiel, mas o token passaria pela rede, pela tela e pela memória da página sem necessidade.
- **Mandar a resposta no webhook:** conteúdo de conversa num endereço de terceiro por padrão. Quem precisa busca pelo id com a própria credencial.
- **SDK publicado:** mais um pacote para manter; a API cabe em três chamadas.

## Consequências

- Depende da correção do comportamento de erro dentro dos contêineres de workflow (Fase 60).
- Revisa o ADR-0022 onde dizia que token não vale para workflow.
