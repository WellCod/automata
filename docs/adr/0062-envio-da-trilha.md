# ADR-0062 — Envio contínuo da trilha de auditoria

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Cliente corporativo junta as trilhas dos sistemas dele num SIEM. Hoje a saída é um CSV exportado à mão.

## Decisão

**Um destino por instância**, com URL HTTPS e segredo cifrado, assinatura HMAC e conferência de endereço iguais às dos outros webhooks. Lotes em JSON por linha, com o id sequencial do evento.

**Pelo menos uma vez, em ordem.** Um cursor gravado no banco marca o último evento confirmado, e a rodada do poller manda o que falta. Sem fila nova: a trilha já é a fila. Falha repetida avisa nos destinos da instância e aparece na saúde (ADR-0053). A retenção não apaga evento ainda não enviado por até 30 dias.

**Mesmo conteúdo da exportação em CSV**, com as mesmas remoções de segredo.

## Detalhes da implementação

**Número do evento**

- **O número é dado por quem envia, depois do commit.** `audit_event` tem id UUID, sem ordem. Uma sequência na inserção daria ordem, mas o número sai antes do commit: uma transação lenta confirmaria o 7 depois de o cursor passar pelo 8, e o 7 nunca sairia. Aqui o evento nasce com `seq` vazio. Quem envia, com a linha de `audit_export` travada, numera o que já está confirmado. O evento atrasado continua sem número e entra na vez assim que aparece.
- **Custo:** um `UPDATE` por evento enviado, feito pelo envio. Quem grava a trilha não espera nada além de um índice parcial a mais.
- **`SKIP LOCKED` na numeração:** linha que a exclusão de um titular está mudando fica para a próxima rodada, sem um esperar o outro.
- **O destino descarta pelo `id`, não pelo `seq`.** Restaurar um backup volta o contador, e números já usados iriam para eventos diferentes. O `id` é o UUID do evento e não se repete.

**Envio**

- **Reserva com prazo no lugar de trava.** A rodada lê o lote, grava `lease_token` e `lease_until` (3 minutos), confirma e só então faz o HTTP. Não há transação nem conexão presa durante a espera. Outra réplica só assume depois do prazo, e o resultado de quem perdeu a reserva não mexe no cursor. A requisição inteira tem prazo de 30 segundos, com o mesmo pino de IP dos outros webhooks: o prazo do httpx é por operação e um destino que respondesse um byte de cada vez passaria da reserva.
- **O lote não é guardado.** Cada tentativa lê a trilha de novo. É por isso que a exclusão de um titular vale também para o lote que falhou.
- **Toda falha espera e repete, inclusive 4xx.** Nos webhooks de aviso um 4xx encerra a entrega; aqui encerrar seria perder evento. O `413` é a exceção: o lote cai pela metade e sai na hora.
- **Evento maior que o teto** (1 MB) sai sem `detail` e com `detail_omitted`. Segurar a fila por ele perderia todos os seguintes.
- **Em thread própria**, com rodada de até 45 segundos. O poller só acorda a thread; fila grande continua no minuto seguinte.
- **A resposta não é lida.** Vale para todos os webhooks da instância, que só usam a situação.

**Conteúdo.** `audit.exported` escolhe os campos do CSV e do envio. A neutralização de fórmula é só do CSV. O alvo do path (`params`) já não saía no CSV e também não sai aqui.

**Destino**

- **Por onde começar é pergunta obrigatória, sem opção marcada:** de agora em diante, ou desde o início da trilha guardada. "Agora" é a hora do banco, a mesma que carimba os eventos.
- **Trocar a URL continua do cursor e sempre gera outro segredo.** O endereço novo nunca recebe algo assinado com o segredo do antigo. Se a troca acontece durante um envio, a confirmação do antigo não vale para o novo. Para escolher outro começo, remove e cadastra de novo; os números já dados não mudam.
- **Scope próprio, `audit:admin`**, separado da leitura. A trilha guarda host, pausa e começo; URL e segredo não.

**Retenção.** Sem destino, nada muda. Com destino, ainda que pausado, o evento não enviado ganha 30 dias. Depois sai, e `lost_events` guarda quantos. Evento anterior ao começo escolhido nunca sairia e não ganha prazo.

**Aviso e saúde.** Eventos `audit_export.failing`, na quinta falha seguida (cerca de 25 minutos), e `audit_export.recovered`, no primeiro lote aceito depois. A página de saúde acusa falha também quando há evento esperando há mais de uma hora sem nenhum lote aceito nesse tempo.

## Alternativas descartadas

- **Sequência na inserção com margem de segurança** (só mandar o que tem mais de N segundos): perde o evento da transação que demorar N+1.
- **`pg_snapshot_xmin` e id da transação:** resolve a ordem sem `UPDATE`, mas qualquer transação longa no banco seguraria o envio, e o id da transação recomeça ao restaurar um dump em outro servidor.
- **Trava na gravação da trilha:** cada escrita do painel esperaria a anterior.

- **Syslog:** sem confirmação de entrega na forma mais comum.
- **Conector por produto de SIEM:** todos aceitam HTTP.

## Consequências

- O destino pode receber o mesmo evento duas vezes e deve descartar pelo id.
- O que já foi enviado está fora do alcance da exclusão de um titular e da retenção: o destino é uma cópia do cliente.
- Banco restaurado numa segunda instância começa a enviar para o mesmo destino. Pause antes de subir a cópia, ou suba sem o poller (`EVAL_SCHEDULER_ENABLED=false`).
