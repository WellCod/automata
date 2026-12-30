# ADR-0060 — Widget de chat para o site do cliente

**Status:** Proposto
**Data:** 2026-12-22

## Contexto

Quem compra atendimento quer o agente no próprio site, sem construir a interface.

## Decisão

**Um canal do tipo `web`.** Usa o que o canal já tem (ADR-0044): fila por conversa, passagem para atendente, aviso de que é IA, retenção e titular. O site inclui um script pequeno que abre um `iframe` servido pelo painel. O conteúdo do chat nunca roda dentro da página do cliente.

**Sem segredo no navegador.** O script leva só o id público do canal. A API confere a origem numa lista do canal e emite uma sessão curta de visitante, presa ao canal, com limite por IP e por visitante. Só esse `iframe` sai da regra que proíbe o painel dentro de outra página, e só para as origens da lista.

**Identificar quem já fez login no site** é opcional: o servidor do cliente assina o id do usuário com HMAC, e só então o visitante ganha memória e histórico entre aparelhos.

## Alternativas descartadas

- **Script que desenha o chat na própria página:** conflito de estilo e conteúdo do modelo dentro do site do cliente.
- **Token de integração no navegador:** qualquer visitante o copiaria.

## Consequências

- A lista de origens protege contra uso em outro site por navegador, não contra um cliente HTTP forjado: por isso os limites e o teto de custo do canal são obrigatórios.

## Detalhes da implementação

**Canal**

- **`kind = "web"` em `channel`,** com as opções em `web_settings` (migration 0093). Fila, aviso, passagem, palavra de saída, avaliação, revisão de workflow, retenção e titular são os dos outros canais. O envio ao provedor não faz nada: a mensagem gravada já é a entrega, e a página a busca.
- **Obrigatórios no cadastro:** origens, teto mensal e mensagens por dia, por visitante e do canal. A API recusa sem eles.
- **Origem:** esquema e host exatos, com porta opcional, sem caminho, curinga, usuário nem IP disfarçado. Só HTTPS. `localhost` pode ser cadastrado, com aviso, mas só vale na instância de desenvolvimento.

**Credencial do visitante: cabeçalho, e não cookie**

| | Cookie `SameSite=None; Secure; Partitioned` | `sessionStorage` do `iframe` e cabeçalho |
|---|---|---|
| Navegador que bloqueia terceiros | Depende do suporte a `Partitioned`; sem ele, não funciona | Funciona; sem armazenamento, vale em memória até recarregar |
| CSRF | O navegador manda sozinho: precisa de defesa em toda rota | Não vai sozinha. Outro site não consegue mandar o cabeçalho |
| XSS na página do chat | `httpOnly` esconde o token, mas o script ainda conversa como a pessoa | O token pode ser lido |
| Sessão do painel | Dois cookies no mesmo domínio, com regras diferentes | Nenhum cookie na conversa |

Ficou o cabeçalho. O risco que sobra é o XSS, e a página é feita para ele não existir: HTML próprio sem React, nenhum script inline, `default-src 'none'`, chamadas só às rotas do canal, texto por `textContent` e `sandbox`. O armazenamento é separado por site que enquadra e some com a aba. Toda escrita ainda exige `Origin` igual ao do painel.

**A sessão do painel** não entra na conversa. A página não lê cookie, as chamadas saem com `credentials: "omit"`, e o BFF monta os cabeçalhos do zero.

**Prova da origem**

As chamadas do `iframe` chegam com a origem do painel. O site é provado assim:

1. O script pede o `iframe` com `referrerPolicy="origin"`. O painel lê o site no `Referer` e pergunta à API se ele está na lista.
2. A resposta leva `frame-ancestors` só com os sites daquele canal e uma prova cifrada de 1 hora, presa ao canal e ao site.
3. Abrir a sessão exige a prova, e a lista é conferida de novo. Tirar um site da lista vale para sessões novas na hora.

- **Garante,** num navegador comum: outro site não mostra a janela, não lê a resposta e não abre sessão em nome do visitante.
- **Não garante:** um programa forja o `Referer` e conversa com o agente. Quem segura isso são os limites e o teto.
- **Sessão já aberta** continua até 12 horas depois de o site sair da lista. Desligar o canal corta todas na hora. As mensagens que esperavam vaga são canceladas (revisão de 2026-12-30); a resposta que o modelo já começou ainda termina.

**Enquadramento**

A regra global de cabeçalhos do painel deixa de fora só `/widget/<uuid>`, porque dois CSP se somam e o global negaria sempre. O `proxy.ts` usa o mesmo padrão e responde 404, com a proibição, a qualquer outro caminho que comece por `/widget`. Canal inexistente, desligado, de outro tipo ou site fora da lista respondem igual.

**Identidade assinada**

- **Formato próprio e pequeno,** com HMAC-SHA256: `v1.<vence>.<nonce>.<pessoa>.<assinatura>`. O id do canal entra no texto assinado, então o token não serve em outro canal. Validade de até 10 minutos, com 30 segundos de folga de relógio.
- **Uso único:** o hash do token fica na sessão, com índice único. A segunda abertura é recusada, também em corrida.
- **O que sobra:** quem rouba o token antes do primeiro uso, dentro da validade, entra como a pessoa por até 12 horas. Se a pessoa apaga os dados logo depois de entrar, o hash some junto, e o mesmo token volta a valer pelos minutos que faltam.
- **Chave** gerada pela API, cifrada, mostrada uma vez, incluída na rotação. Trocar ou desligar encerra as sessões identificadas.
- **Ids que não se misturam:** `web:<canal>:v:<uuid sorteado na API>` e `web:<canal>:u:<id do site>`. O id do site não aceita `:`.
- **A conversa anônima não é juntada** quando a pessoa entra. Num aparelho dividido ela pode ser de outra pessoa, e juntar levaria o texto de um para o histórico do outro. A sessão anônima é encerrada, e a conversa segue a retenção.

**Limites e teto**

- **Teto mensal do canal:** cada resposta reserva 1/8 do saldo livre com a linha do canal travada, e o reservado vira o teto do run. As reservas simultâneas somam no máximo o saldo.
- **O que ainda passa:** o custo só é conhecido depois da resposta do provedor, e o teto do run é conferido antes de cada ferramenta. O excesso é de uma chamada ao modelo por resposta em andamento, até `CHANNEL_MAX_CONCURRENT` (8) em cada processo. Em workflow o teto do run vale para cada etapa, com a soma do banco refeita antes de cada uma. Em time, o líder e os membros dividem o teto (revisão de 2026-12-30): antes, cada um podia gastar a reserva inteira.
- **Resposta à espera de revisão** solta a reserva, e a continuação passa pela soma do banco.
- **O visitante anônimo troca de sessão à vontade,** e com ela de limite por pessoa. Sobram os por IP, os do canal e o teto.
- **O anônimo não gasta o dia de todos** (revisão de 2026-12-29). Os anônimos de uma mesma rede (IPv4, ou `/64` no IPv6) usam até um quarto do limite diário do canal, sem ficar abaixo do limite de um visitante. O identificado fica fora dessa conta. Quem tem várias redes ainda soma os quartos, e sem `CLIENT_IP_HEADER` não há como contar.

**Script e página**

- **`widget.js`** tem um atributo, `data-channel`. O botão fica num shadow DOM fechado, com folha de estilo criada por script, que o CSP do cliente não barra. O `iframe` só nasce ao abrir.
- **`postMessage`:** só `automata:open`, `automata:close` e `automata:identify`, com destino exato e com origem e janela conferidas nos dois lados.
- **Recomeçar recria o `iframe`.** Recarregada por dentro, a página não manda o `Referer` do site e seria negada. Ela pede ao script para abrir de novo.
- **Cache de 5 minutos** sem hash no nome, para uma correção chegar sem mudar o trecho colado.
- **Link no texto** só `http(s)`, com `rel="noopener noreferrer nofollow"`. Markdown aparece como veio.
