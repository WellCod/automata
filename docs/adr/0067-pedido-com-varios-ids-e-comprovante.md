# ADR-0067 — Pedido do titular com vários ids, refeito a partir de outro e com comprovante

**Status:** Proposto
**Data:** 2026-12-23

## Contexto

Os ADRs [0032](0032-direitos-do-titular.md) e [0036](0036-pedido-do-titular-e-prazo.md) deixaram três lacunas no trabalho do encarregado:

- **Refazer é começar de novo.** O pedido guarda só o hash do id. Um pedido que falhou ou um arquivo vencido exigia digitar o id outra vez, e o pedido novo nascia com prazo novo, sem ligação com o primeiro.
- **Uma pessoa, vários ids.** Quem usa o painel, o WhatsApp, o Slack e um sistema integrado tem um id em cada lugar. Eram quatro pedidos, quatro arquivos, e nada dizia que os quatro eram da mesma pessoa.
- **Sem documento.** A exclusão terminava numa linha da lista. Não havia o que entregar ao titular nem o que guardar.

## Decisão

**Um item por id.** O pedido ganha a tabela `data_subject_request_item` (migration 0089), com hash, situação, contagens e fim de cada id, até 10 por pedido. `subject`, `subject_hash` e `integration_hash` saem do pedido e vão para o item, para não haver duas cópias da mesma informação. Pedidos antigos viram pedidos de um item.

- A exportação sai num arquivo só, e um id que falha derruba o arquivo inteiro: cópia incompleta não pode passar por completa. Com um id, o arquivo mantém o formato de antes; com vários, `subjects` traz um bloco por id.
- A exclusão trata um id por transação. O pedido só fica `done` quando todos terminaram; se um falha, o pedido fica `failed` e cada item diz a própria situação.
- Os ids vão no corpo (`POST /data-subject-requests`), nunca em URL. As rotas com o id no path continuam iguais.
- Cada id da lista passa pela mesma conferência do pedido de um id. O token só junta ids do próprio namespace, e uma chamada com `X-Automata-End-User` só vê pedido em que todos os ids são daquela pessoa.

**Refazer sem guardar o id.** `POST /data-subject-requests/{id}/retry` acha o id em claro fora do pedido, nesta ordem: quem está pedindo, e o dado que ainda existe na instância, comparado pelo sha256 inteiro. Exclusão que falhou deixa dado, e o dado traz o id. Quando não há mais nada com aquele id, a rota responde 422 e aceita o id no corpo, conferido com o hash.

- O pedido novo aponta para o anterior (`retry_of_id`, único: dois cliques devolvem o mesmo pedido) e mantém o dono, a origem e o prazo do original. `retried_by` guarda quem clicou.
- O id que já saiu entra pronto no pedido novo, com a data de quando saiu, e não é apagado de novo.

**Comprovante.** A exclusão concluída emite um HTML sem script, que abre e imprime em qualquer navegador: número, datas, quem executou, contagens por categoria, o que ficou e por quê, e a versão da instância. O titular aparece pelo pseudônimo. O documento é guardado como foi emitido, com o SHA-256 no pedido, e o painel confere um arquivo recebido. O texto não afirma conformidade com a lei.

Quem executou aparece como um código da conta, e não pelo e-mail. O documento pode ir para o titular, e a exclusão dessa conta mais tarde (ADR-0056) não pode mudar o que já foi emitido. O nome está na lista de pedidos e na trilha, pelo número do pedido.

## Alternativas descartadas

- **Guardar o id cifrado até o pedido terminar bem.** Resolve o refazer em todos os casos, mas cria um lugar novo com o id de quem pediu para sumir.
- **Um pedido por id, com um código de grupo.** O arquivo e o comprovante continuariam sendo vários, e o prazo também.
- **Todos os ids numa transação.** Uma falha no último desfaria o que já tinha saído, e o refazer apagaria tudo de novo.
- **PDF.** Pede dependência nova, e o navegador já imprime em PDF.
- **Assinatura digital.** Pede chave e certificado por instância. O hash cobre a dúvida comum, que é se o arquivo recebido é o emitido.
- **Montar o comprovante a cada download.** Uma versão nova do texto mudaria o hash de um documento já entregue.

## Consequências

- O hash mostra que o arquivo é igual ao emitido. Não protege contra quem administra o banco, que pode trocar os dois.
- A busca do id pelo hash varre as tabelas com o id em claro. É rara e custa alguns segundos numa instância grande.
- Usuário final de integração sem memória gravada não tem o id em claro em lugar nenhum: refazer pelo painel pede o id. Pelo token, o cabeçalho `X-Automata-End-User` resolve.
- Refazer uma exportação vencida com o prazo original já passado mostra o pedido novo com prazo vencido até ele terminar.
- Voltar a migration mantém só o primeiro id de cada pedido e apaga os comprovantes.
