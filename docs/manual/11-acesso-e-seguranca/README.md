---
tags: [módulo, acesso, segurança]
adrs: [0005, 0026, 0041, 0042, 0045, 0058, 0059]
---

# 11 · Acesso e segurança

[← Mapa](../00-mapa.md) · vale para todos os módulos

## 1. O que é

Quem entra no painel usa e-mail e senha ou o login da empresa (**SSO**). A API devolve um **token** (JWT) que vale 1 hora e fica num cookie que o JavaScript da página não consegue ler. Enquanto a pessoa usa o painel, o token é trocado sozinho, até 12 horas depois do login.

O token diz o que a pessoa pode fazer. Há três **papéis**:

| Papel | Pode |
|---|---|
| **Owner** | Tudo, inclusive usuários, chaves, servidores MCP, piso de guardrails, orçamentos, trilha e titulares |
| **Editor** | Editar, publicar, testar, rodar a suíte e atender conversas |
| **Leitor** (viewer) | Consultar configurações, métricas e suíte, sem ver o conteúdo das conversas |

Desativar alguém, trocar o papel ou trocar a senha derruba na hora as sessões abertas dessa pessoa. O logout também invalida o token.

O navegador nunca fala direto com a API: um intermediário no servidor do painel (**BFF**) confere o token, barra requisição vinda de outro site e repassa o pedido. Toda alteração fica numa **trilha de auditoria**, e as chaves podem ser trocadas sem derrubar ninguém.

## 2. Que problema resolve

- **Cada um vê e muda só o que deve.** O analista consulta métricas sem poder publicar; o atendente responde conversas sem mexer em chaves.
- **Saída de alguém da equipe.** Desativar a conta precisa valer agora, não daqui a uma hora.
- **Login da empresa.** A empresa já tem Google, Microsoft ou Okta e quer controlar o acesso por lá, com MFA.
- **"Quem mudou isso?"** A trilha responde quem publicou, quando, de onde e o que estava antes.
- **Chave vazada.** Dá para trocar a chave de assinatura e a de cifra sem perder os segredos guardados.

## 3. Como usar

### Convite (owner)

1. Em **Usuários**, clique em **Convidar**, informe o e-mail e o papel.
2. Com SMTP e `PUBLIC_URL` configurados, o link chega por e-mail. Sem isso, a tela mostra o link uma vez, para copiar e repassar.
3. A pessoa abre o link, escolhe a senha e já entra. O link vale 72 horas e uma vez só.
4. O convite pendente aparece na página e conta como assento do plano. **Reenviar** gera outro link e derruba o anterior; **Cancelar convite** derruba o link e devolve o assento.

Com `PASSWORD_LOGIN=false`, só dá para convidar owner: as outras contas nascem no login por SSO.

### Usuários (owner)

1. Para criar a conta já com senha, clique em **Novo usuário** e informe o e-mail e o papel. A senha inicial é provisória.
2. No primeiro acesso, a pessoa é levada a **Trocar senha** antes de qualquer outra tela.
3. Para mudar o papel ou desativar, edite a linha. A sessão aberta cai na hora. Desativar, ou passar a leitor, também revoga os links de teste que a pessoa criou.
4. Só dá para remover uma conta já desativada, e nunca a própria. O último owner ativo não pode ser rebaixado nem desativado.

### Sessões

- **Minhas sessões**, em Minha conta, lista onde a conta está aberta: navegador, rede do IP, início e último uso. Dá para encerrar uma ou todas as outras.
- **Usuários → Sessões** mostra ao owner as de qualquer conta. **Encerrar todas** derruba também uma sessão que não esteja na lista.
- A sessão acaba com 20 minutos a uma hora sem uso, conforme o momento da última troca do token, ou 12 horas depois do login. Tela aberta sem ninguém mexendo não conta como uso.

### Senha

- **Trocar a própria:** menu do usuário → trocar senha (pede a atual). Encerra as outras sessões e mantém a atual.
- **Esqueci a senha:** na tela de login. Chega um link por e-mail que vale 30 minutos e uma vez só. Exige SMTP e `PUBLIC_URL` configurados.
- **Política:** no mínimo 12 caracteres, com uma maiúscula e um dígito.

### SSO

Configurado por variável de ambiente (`OIDC_*`). Aparece um botão com o nome do provedor na tela de login. O papel vem de um grupo do provedor (`OIDC_ROLE_MAP`, por exemplo `ti-admins=owner`) e é sincronizado a cada login. Com `PASSWORD_LOGIN=false`, só um owner com conta local entra por senha. Ao ligar uma conta ao SSO, a senha local é removida. A partir desse vínculo, a entrada e a recuperação da conta dependem do provedor.

### Chaves e trilha (owner)

- **Chaves** mostra o estado de uma troca de chaves: o que ainda está na chave anterior. O passo a passo está em [`docs/rotacao-de-chaves.md`](../../rotacao-de-chaves.md).
- **Auditoria** lista as ações com filtro por pessoa, ação e período, e exporta em CSV. A aba **Versões** de cada agente mostra o histórico de ações dele.
- **Auditoria → Envio contínuo** manda a trilha ao SIEM da empresa. Informe a URL, escolha se começa de agora ou do início da trilha guardada e guarde o segredo, que aparece uma vez. A tela mostra o último envio, o que falta e o motivo da última falha. Dá para testar, pausar, trocar a URL (continua de onde parou) e remover. Para ser avisado quando o envio parar, assine **Envio da trilha de auditoria parou** em Alertas.

## 4. Como funciona por dentro

```mermaid
flowchart LR
    N[Navegador] -->|cookie httpOnly| P["proxy.ts do painel<br/>CSRF por Origin, confere o JWT"]
    P --> B["BFF /api/...<br/>troca cookie por Bearer"]
    B --> E["App externo da API<br/>auth, health, webhooks, trilha"]
    E --> R["RevocationMiddleware<br/>jti, corte, usuário removido"]
    R --> A["AgentOS (Agno)<br/>confere a assinatura"]
    A --> Rt["Rotas próprias /api/v1<br/>require_scopes"]
```

### O token

- RS256, audiência `automata`, validade de 3600 s, um `jti` único e um `kid` (os 16 primeiros caracteres do sha256 da chave pública).
- A API assina com a chave privada. O AgentOS e o painel só verificam, com a chave pública atual e, durante uma troca, a anterior (`JWT_PREVIOUS_PUBLIC_KEY`).
- Os scopes vêm de `ROLE_SCOPES` (`api/app/schemas/user.py`). O owner recebe `agent_os:admin`, que libera tudo. O leitor não tem `sessions:read` nem `traces:read` desde o #353.

### Permissão nas rotas

- **Rotas do AgentOS:** o Agno exige o escopo pelo mapa de rotas. A compactação nativa de sessão exige `sessions:write` para agentes e times. O Automata usa o provedor de escopos do JWT, mantendo a gestão de papéis no painel e o `/authz` do Agno fora da API.
- **Rotas próprias** (`/api/v1`): cada router declara `require_scopes(...)` (`api/app/authz.py`). `require_resource_scope` aceita o scope global ou um por recurso, como `evals:<id>:run` dos tokens de integração.
- **Painel:** `useCan(scope)` esconde botões que o papel não permite. É só conforto; quem garante é a API.

### Sessão e renovação

Cada login (senha, SSO, link de senha ou convite) cria uma linha em `user_session`. O token leva o id dela na claim `sid`. A claim não se chama `session_id` porque o middleware do Agno usa esse nome para a conversa.

1. O painel avisa `/api/auth/renew` quando há clique, tecla ou rolagem, no máximo a cada 5 minutos. As consultas periódicas não passam por ali.
2. O BFF chama `POST /api/v1/auth/session/renew`. A API trava a conta e a sessão e confere no banco: conta ativa, senha não provisória, corte, sessão aberta.
3. Com 20 minutos ou mais pela frente, só anota o último uso (no máximo uma gravação por minuto). Com menos, emite o token novo, com os scopes do papel atual e sem passar de 12 horas da hora do login guardada na linha.
4. O token novo vai só para o cookie. A resposta ao navegador não o leva.

- **Folga de 60 segundos.** O `jti` trocado entra em `revoked_token` com `revoked_at` no futuro. Toda réplica relê a tabela em até 30 s, então conhece o prazo antes de ele acabar e recusa o token na hora certa.
- **Várias abas.** Quem chega com o token anterior dentro da folga recebe o mesmo token novo, refeito a partir do `jti` e das horas guardados na linha. Nunca nasce um token por aba.
- **Não renovam:** token de integração, de senha provisória e o emitido antes da migration 0085, que vale até vencer.
- **Navegador e IP** são gravados só no login: o rótulo ("Chrome no Windows") e a rede (/24 no IPv4, /48 no IPv6). O IP completo não é guardado ali.
- **Limpeza diária:** sessão acabada há mais de um dia, `jti` vencido e convite vencido há mais de 30 dias.

### Convite

`user_invite` só tem convite pendente: aceitar e cancelar apagam a linha. O banco guarda o sha256 do segredo, que vai no fragmento do link (`/convite#token=...`). O navegador não manda o fragmento ao servidor, então ele não aparece em log nem no `Referer`.

O aceite é público, com limite de 20 por minuto por IP. Link vencido, usado, cancelado, inventado ou de e-mail que já tem conta dá a mesma resposta. A criação da conta passa pela trava das criações: de dois aceites ao mesmo tempo, um vira conta e o outro é recusado, e a conta de assentos é refeita ali. Sem assento, o link continua valendo. Os convites enviados ou reenviados por um owner caem quando ele é rebaixado ou desativado; quem reenvia passa a responder pelo convite.

Toda escrita em contas e convites confere no banco, com a linha travada até o commit, que quem pede ainda é owner ativo e que o token é posterior ao corte de sessão. O cache de revogação das outras réplicas demora até 30 segundos, e nesse intervalo só o token não basta.

### Invalidação de sessão

- **Logout e encerrar sessão:** gravam em `revoked_token` o `jti` vigente e o que ainda estiver na folga, e fecham a linha da sessão. Token sem `sid` tem só o próprio `jti` revogado.
- **Corte:** `user_account.tokens_valid_after`. Token com `iat` igual ou anterior ao corte é recusado. Mudar papel, desativar, trocar ou redefinir senha e o "Encerrar todas" do owner movem o corte.
- **Usuário removido:** recusado mesmo sem linha no banco.
- `RevokedTokens` guarda tudo isso em cache e relê do banco a cada 30 s. Na réplica que fez a ação vale na hora; nas outras, em até 30 s.

### O BFF do painel

- `web/src/proxy.ts` roda antes de toda página e rota. Mutação com `Origin` de outro host recebe 403. Token inválido manda para `/login`; senha provisória manda para `/trocar-senha`.
- `web/src/app/api/[...proxy]/route.ts` tira `cookie` e os cabeçalhos de IP vindos do cliente, põe o `Authorization: Bearer` e repassa. Recusa `api/v1/auth/*`, que só as rotas próprias do BFF usam.
- O cookie `automata_token` é httpOnly, `sameSite=lax` e `secure` em produção.

### Login por senha

1. O formulário faz POST nativo para `/api/auth/login`, mesmo antes de a página carregar o JavaScript.
2. O BFF repassa o IP do cliente. A API aplica limites por IP, por e-mail mais IP e por e-mail.
3. O argon2 roda mesmo quando o e-mail não existe, para o tempo de resposta não denunciar a conta.
4. A tentativa entra na trilha; a recusada leva um hash curto do e-mail, não o e-mail.

### SSO (OIDC com PKCE)

1. O BFF gera um **segredo do navegador** e guarda só no cookie. A API gera `state`, `nonce` e o verificador PKCE e guarda com o hash desse segredo em `oidc_login`.
2. O provedor volta para o BFF, que entrega o código à API.
3. A API apaga o `state` antes de conferir (uso único), compara o segredo do navegador, troca o código e confere o `id_token`: algoritmo, audiência, emissor, validade, `nonce` e `azp`.
4. A conta é achada pelo sujeito do provedor ou, com e-mail verificado, pelo e-mail. Conta nova também exige e-mail verificado.
5. Discovery, troca e chaves do provedor saem pelo cliente que só conecta em endereço público ([módulo 06](../06-ferramentas-mcp-e-aprovacoes/README.md#cadastro)).

### Limites de taxa

Login, esqueci a senha, redefinição, convite e SSO têm limite por IP; o login também por e-mail. No IPv6 conta a rede `/64`, inclusive no link de teste e nos webhooks de canal e de conector, porque quem tem um endereço tem todos os da rede.

A partir de 30 erros seguidos, a conta entra numa espera crescente que vale para todas as redes juntas. A rede de onde a pessoa entrou nos últimos 90 dias fica fora dela e tem espera própria. Quem diz isso é a trilha, então `AUDIT_RETENTION_DAYS` menor encurta o prazo. Num ataque em curso, uma rede nova ainda espera: liberar toda rede nova daria tentativas sem fim a quem troca de rede.

 Runs têm 60 por minuto por pessoa (`RUN_RATE_LIMIT_PER_MINUTE`). Com Redis o limite vale para todas as réplicas; sem Redis, ou com o Redis fora, cai para um limite em memória por processo.

O IP do cliente só é lido de proxy confiável (`TRUSTED_PROXIES` na API, `CLIENT_IP_HEADER` no painel). Sem IP conhecido, o limite por IP é pulado para não virar um balde único para todos.

### Link de teste (rota sem conta)

`/share/{id}`, no app externo, é a única conversa sem JWT. O painel a repassa em `/api/share/{id}`, sem nunca mandar a sessão de quem estiver logado.

- O segredo vai depois do `#` do endereço e só viaja no corpo da abertura. O banco guarda o sha256, e a senha opcional, o argon2.
- A abertura devolve a credencial do visitante, que o painel guarda num cookie `httpOnly` e `SameSite=Strict`, com `Path` só daquele link. Ela não vale em nenhuma outra rota.
- Link inexistente, vencido, revogado ou com segredo errado responde igual.
- Por minuto: por IP, 20 aberturas, 5 senhas e 20 mensagens; por link, 30, 15 e 30, contados só depois de o segredo conferir.
- A página sai com `noindex` e `Referrer-Policy: no-referrer`. CSP e a conferência de `Origin` são as do painel.

Criar, revogar e ler as conversas exige `configs:write` e entra na trilha, sem o segredo ([módulo 07](../07-testes-e-evals/README.md#link-de-teste)).

### Chat do site (rota sem conta, em outro site)

`/widget/{canal}`, no app externo, atende o chat do site ([módulo 08](../08-conversas/README.md#chat-do-site)). O painel a repassa em `/api/widget/{canal}`.

- **Enquadramento:** só `/widget/<id>`, com o id exato, sai do `X-Frame-Options: DENY`, e a resposta traz `frame-ancestors` só com os sites do canal. Canal inexistente, desligado, site fora da lista, API fora do ar e caminho parecido respondem 404 com a proibição. A exceção está no `next.config.ts` e no `proxy.ts`, pelo mesmo padrão (`widget-frame.ts`).
- **Sessão do painel:** a página não lê cookie, e o BFF do chat não repassa nenhum. O CSP dela só deixa chamar as rotas daquele canal, sem script inline, dentro de um `sandbox`.
- **CSRF:** a credencial vai num cabeçalho que outro site não consegue mandar, e toda escrita exige `Origin` igual ao do painel.
- **Prova de origem** e o que ela não garante: [ADR-0060](../../adr/0060-widget-de-chat.md#detalhes-da-implementação).
- Por minuto: por IP, 240 páginas, 20 sessões, 60 mensagens e 600 leituras; por visitante, 20 mensagens e 60 leituras; por canal, 300 sessões e 120 mensagens.
- Por dia: o limite por visitante e o do canal, definidos pelo owner. Os anônimos de uma mesma rede usam até um quarto do limite do canal, ou o de um visitante quando ele é maior.
- No chat do site, IPv6 conta pela rede `/64`, e não pelo endereço.

O `/widget.js` é público, com cache de 5 minutos.

### Trilha de auditoria

O `AuditMiddleware` (`api/app/audit.py`) grava depois da resposta, sem o corpo da requisição:

- toda escrita, inclusive as nativas do AgentOS, e o continue das aprovações;
- leituras sensíveis (titulares, memórias, conversas, traces), no máximo uma linha por pessoa e rota a cada 10 minutos. O download da exportação e do comprovante de um titular entra sempre. A lista de conversas dos canais também entra, porque mostra o telefone e o começo da última mensagem;
- login, SSO e renovação, pela própria rota. Da renovação entram a troca de token e a recusa, com o motivo, e não cada aviso de uso.

Nas ações de produção (publicar, rollback, canário, usuários, piso), a rota acrescenta o antes e o depois. A retenção é de 365 dias (`AUDIT_RETENTION_DAYS`; zero guarda sem limite), e só o owner lê.

O IP é o da pessoa, repassado pelo painel. Quando a API só conhece o endereço do proxy, a coluna fica vazia. O login por SSO recusado entra com o motivo em código (`provider`, `role`, `domain` ou `account`). Quem tem conta no painel continua como autor mesmo depois de apagar os próprios dados; o pseudônimo entra quando a conta é removida ([ADR-0056](../../adr/0056-trilha-do-proprio-titular.md)).

### Envio contínuo da trilha

Um destino por instância ([ADR-0062](../../adr/0062-envio-da-trilha.md)). O poller acorda `audit_export.send_round` a cada minuto, em thread própria:

1. **Reserva:** trava a linha de `audit_export`, lê até 500 eventos depois do cursor (`sent_seq`), grava a reserva de 3 minutos e confirma. Se não há evento numerado, numera os próximos já confirmados.
2. **Envia** o lote assinado, sem transação aberta.
3. **Grava o resultado**, se a reserva ainda for dele: 2xx avança o cursor; o resto conta falha e marca a próxima tentativa.

- O número (`seq`) é dado depois do commit do evento, por quem envia. Dar na inserção perderia o evento de uma transação lenta.
- `audit.exported` é o único lugar que escolhe os campos, para o CSV e para o envio. Campo novo ou remoção nova vai ali.
- `audit_export.unsent_filter` segura a retenção para o que não saiu, por até 30 dias; o que passa disso conta em `lost_events`.
- A linha de `audit_export` não é apagada ao remover o destino: `last_seq` não pode voltar.
- O formato para quem recebe está em [`docs/api-integracao.md`](../../api-integracao.md#trilha-de-auditoria-no-siem).

### Troca de chaves

- **JWT:** nova chave privada, a pública antiga em `JWT_PREVIOUS_PUBLIC_KEY` até os tokens velhos vencerem.
- **Segredos cifrados:** nova `MCP_SECRETS_KEY`, a antiga em `MCP_SECRETS_PREVIOUS_KEY`, e `python -m app.rotate_secrets` recifra numa transação só as oito colunas cifradas (webhook de saída das integrações, destino da trilha, headers MCP, webhooks da suíte e de alertas, credencial e segredo de webhook dos conectores, credencial dos canais).
- **Chave privada vazada:** troca **sem** `JWT_PREVIOUS_PUBLIC_KEY`, porque quem tem a privada velha assina tokens que a anterior aceitaria.

### Ordem dos middlewares

Do mais externo para o mais interno: bloqueio de WebSocket → request-id → headers de segurança → trilha → revogação → filtro do stream → guarda do continue → limite de runs → sessão → sincronização de agentes publicados → rotas. A trilha registra a resposta final, inclusive o autor da criação de usuário em `/api/v1/auth/users`. A revogação verifica o JWT antes de atribuir a identidade ao limitador de runs. O inventário de rotas do AgentOS verifica os escopos das operações de retomada, sessões e fila.

## 5. Onde está o código

| O quê | Arquivo |
|---|---|
| Scopes e dependências | `api/app/authz.py`, `api/app/schemas/user.py` (`ROLE_SCOPES`, política de senha) |
| Token, kid e verificação | `api/app/auth.py` |
| Contas, argon2, reset e SSO | `api/app/services/user.py`, `api/app/oidc.py` |
| Sessões: abertura, renovação, encerramento e limpeza | `api/app/user_sessions.py` |
| Rotas | `api/app/routers/auth.py`, `users.py`, `audit.py`, `key_rotation.py` |
| Revogação e ator | `api/app/integrations.py` (`RevokedTokens`, `RevocationMiddleware`) |
| Trilha | `api/app/audit.py` |
| Envio da trilha | `api/app/audit_export.py`, `api/app/routers/audit_destination.py`, `web/src/components/audit-destination.tsx` |
| Link de teste | `api/app/routers/share_public.py`, `api/app/share/links.py`, `web/src/lib/bff/share.ts` |
| Chat do site | `api/app/public_route.py`, `api/app/routers/widget_public.py`, `web/src/lib/bff/widget.ts`, `widget-frame.ts` |
| IP, limites e WebSocket | `api/app/proxy.py`, `rate_limit.py`, `run_limit.py`, `websocket_guard.py` |
| Segredos e rotação | `api/app/secrets.py`, `rotate_secrets.py` |
| Headers e ordem dos middlewares | `api/app/main.py` |
| Migrations | `0004` (usuários), `0012` (revogação), `0016` (corte), `0035` (kid), `0055` (trilha), `0056`/`0057` (SSO), `0059` (senha provisória e reset), `0085` (convite e sessões), `0092` (envio da trilha) |
| Painel | `web/src/proxy.ts`, `web/src/app/api/[...proxy]/`, `web/src/app/api/auth/`, `web/src/lib/bff/`, `web/src/lib/api/users.ts` (`useCan`), `web/src/lib/session-renewal.ts`, páginas `login`, `convite`, `trocar-senha`, `minhas-sessoes`, `usuarios`, `chaves`, `auditoria`, `web/next.config.ts` (CSP) |

## 6. Decisões

| ADR | Decisão | Alternativa descartada |
|---|---|---|
| [0005](../../adr/0005-auth-jwt-proprio.md) | JWT RS256 emitido pela API; navegador só pelo BFF | JWT do Control Plane da Agno; HS256; token no cliente |
| [0026](../../adr/0026-rotacao-de-chaves.md) | Uma chave anterior só para verificar ou decifrar, `kid` no token, comando que recifra | JWKS publicado; Vault ou KMS; trocar e pedir login de novo; recifrar só na leitura |
| [0041](../../adr/0041-trilha-de-auditoria.md) | Trilha por middleware, sem corpo, antes e depois só em produção, 365 dias | Gravar em cada rota; gravar o corpo; hash encadeado |
| [0042](../../adr/0042-login-por-oidc.md) | OIDC genérico com PKCE feito pela API, um provedor, papel pelo grupo | SDK do Clerk; SAML; fluxo no Node; SCIM |
| [0045](../../adr/0045-prontidao-para-o-primeiro-cliente.md) | Senha própria, troca obrigatória, recuperação por e-mail; MFA pelo SSO | — |
| [0058](../../adr/0058-convite-e-sessoes.md) | Convite por link de uso único, renovação com uso até 12 horas e sessões que se encerram uma a uma | Token longo; sessão opaca no lugar do JWT |
| [0059](../../adr/0059-link-de-teste.md) | Link de teste com segredo no fragmento e credencial própria do visitante | Conta provisória |
| [0060](../../adr/0060-widget-de-chat.md) | Chat do site com credencial em cabeçalho e `frame-ancestors` por canal | Cookie `SameSite=None; Partitioned` |
| [0062](../../adr/0062-envio-da-trilha.md) | Trilha enviada em ordem a um destino, com cursor no banco e número dado depois do commit | Syslog; conector por SIEM; sequência na inserção |

## 7. Problemas e bugs que resolvemos

### Limites do login, da recuperação e do painel

- O limite por IP continua quando o IP é conhecido. A partir de 30 falhas consecutivas, o login aplica espera crescente por e-mail. Após um login bem-sucedido ou um minuto sem falhas, a espera volta ao início.
- A recuperação limita pedidos por conta e e-mail a três a cada 30 minutos, a validade do link. O link anterior continua válido se o novo e-mail não foi enviado.
- O Compose confia por padrão na sua própria sub-rede para receber o IP do proxy. O painel limita os corpos do BFF a 1 MB, com até 25 MB nos uploads de arquivo. O webhook de canais limita a leitura a 256 KB.

### Dona da conta presa fora por erros de outra pessoa

- **Sintoma:** quem soubesse o e-mail mantinha a conta na espera do login errando a senha de vários IPs, e gastava os três pedidos de recuperação da hora.
- **Causa:** a espera e o limite eram só por e-mail, e a janela da recuperação (1 hora) era maior que a validade do link (30 minutos).
- **Solução:** a rede de onde a pessoa já entrou tem espera própria, e a janela da recuperação é a validade do link: quando o limite zera, o último link enviado ainda valia até pouco antes.
- **Onde:** Fase 67.

### Caminhos de volta depois de perder o acesso

- **Sintoma:** um link de recuperação pedido antes continuava valendo depois da troca de senha; o convite reenviado por um owner sobrevivia à saída dele; e um owner recém-removido ainda criava contas por outra réplica por até 30 segundos.
- **Causa:** o corte de sessão não olhava os links, o reenvio não trocava o autor do convite, e as rotas de contas confiavam só nos scopes do token.
- **Solução:** o corte de sessão anula os links de senha, o convite passa a ser de quem reenviou, e as escritas em contas conferem o owner no banco com a linha travada.
- **Onde:** Fase 67.

### Trilha com o IP do contêiner do painel

- **Sintoma:** todas as ações feitas pelo painel tinham o mesmo IP, da rede interna.
- **Causa:** o proxy do painel apagava os cabeçalhos de IP e não punha no lugar o que a borda apurou, como o login já fazia.
- **Solução:** toda chamada do painel leva o IP apurado, e a trilha não grava mais o endereço do proxy.

### "Esqueci a senha" revelava a conta pela demora

- **Causa:** a resposta era igual, mas o envio pelo SMTP acontecia antes dela, só para conta existente.
- **Solução:** a consulta e o envio rodam depois da resposta, sem transação aberta enquanto o SMTP responde.

### `AUDIT_RETENTION_DAYS=0` apagava a trilha

- **Causa:** zero virava "apagar o que é mais velho que agora", o contrário das outras retenções.
- **Solução:** zero guarda sem limite.

### Leitura de execuções e recuperação de senha

A trilha registra as leituras de traces, revisões e aprovações pendentes. A recuperação de senha registra a conta quando o link é aceito.

### Rotas próprias aceitavam qualquer token

- **Sintoma:** o leitor salvava, publicava e fazia rollback.
- **Causa:** o Agno só exige scope nas rotas do mapa dele, e os scopes dos papéis não existiam no RBAC do Agno.
- **Solução:** `require_scopes` em todos os routers e `ROLE_SCOPES` remapeado. Depois, a varredura automática de scope por rota e o padrão invertido para conferir sempre.
- **Onde:** #66 (Fase 11) e #351 (Fase 53).

### IP do limite de login forjável

- **Sintoma:** trocar o `X-Forwarded-For` contornava o limite; e, sem o IP repassado pelo BFF, cinco erros de qualquer pessoa travavam o login de todos.
- **Causa:** o código lia o primeiro IP do cabeçalho, que vem do cliente; o `EXPIRE` do Redis era renovado a cada tentativa, então a janela nunca vencia.
- **Solução:** IP lido da direita para a esquerda só a partir de proxy confiável, `EXPIRE NX`, `CLIENT_IP_HEADER` no painel e limite por IP pulado quando o IP é desconhecido.
- **Onde:** #66, #202 (Fase 28) e #336 (Fase 51).

### Token de usuário removido voltava a valer

- **Causa:** remover apagava a linha que guardava o corte de sessão.
- **Solução:** o cache guarda os ids existentes e confere no banco o que não conhece; remover exige a conta desativada antes.
- **Onde:** #200, Fase 28.

### Corte de sessão e segundos inteiros

- **Sintoma:** token emitido no mesmo segundo do corte escapava ou era recusado de forma inconsistente.
- **Causa:** o `iat` do JWT é em segundos inteiros; o corte, em microssegundos.
- **Solução atual:** o JWT conserva a precisão do instante de emissão. A API recusa `iat` igual ou anterior ao corte. Login e emissão de sessão leem a conta sob lock na mesma transação que valida seu estado e papel.
- **Onde:** Fase 47.

### Sessão do SSO roubável pelo `state`

- **Sintoma:** quem interceptasse o `code` e o `state` montava o cookie e levava a sessão.
- **Causa:** o cookie guardava o próprio `state`, que também ia na URL.
- **Solução:** um segredo do navegador independente, com o hash guardado na API.
- **Onde:** #323, Fase 49.

### E-mail não verificado no SSO

- **Sintoma:** num provedor com cadastro aberto, alguém entrava como `ceo@empresa.com` e ocupava a conta do dono real. E-mail com maiúscula gerava uma segunda conta.
- **Solução:** conta nova, ligação por e-mail e filtro de domínio exigem `email_verified` (há provedor que manda `"true"` como texto); e-mail comparado sem diferença de caixa.
- **Onde:** #323, Fase 49.

### Conta ligada ao SSO mantém um único método de login

- **Solução:** a ligação por e-mail remove a senha local e corta sessões anteriores. O painel e a API reservam a redefinição para contas locais. A troca pela própria pessoa só vale enquanto a conta estiver ativa.
- **Onde:** Fase 59.

### Service accounts do AgentOS

- **Sintoma:** o AgentOS monta `/service-accounts`, que cria token admin sem validade, fora da revogação, da rotação e da trilha.
- **Solução:** a rota responde 404.
- **Onde:** #324, Fase 49.

### Lacunas da trilha

- **Sintoma:** escritas nativas do AgentOS e a criação de usuário pela rota antiga não entravam; rota sem casar gravava o caminho cru, com o id do titular; escrita com erro 500 sumia.
- **Pegadinha do FastAPI:** router incluído vira `_IncludedRouter`, com as rotas em `original_router` e o prefixo em `include_context`.
- **Onde:** #324, Fase 49.

### WebSocket e token sem `Bearer` fora da revogação

- **Causa:** o middleware HTTP do Starlette não roda em WebSocket, e o Agno aceita token sem o prefixo `Bearer`, que o middleware de revogação não lia.
- **Solução:** WebSocket fechado com 1008; revogação lê o token com e sem prefixo.
- **Onde:** #334, Fase 51.

### Redis fora derrubava o login

- **Solução:** timeouts de 2 s e limite em memória como reserva.
- **Onde:** #345, Fase 53.

### Leitor lia conversas

- **Solução:** leitor sem `sessions:read` e `traces:read`, e `useCan` no painel (#353). Depois, `GET /sessions/{id}/compactions` passou a exigir `sessions:read` (#393): rota fora do mapa do AgentOS fica aberta a qualquer token válido.
- **Onde:** Fase 54 e #393.

### Senha na URL antes da hidratação

- **Sintoma:** sem o JavaScript carregado, o formulário fazia GET e mandava e-mail e senha na query.
- **Solução:** `method="post"` para o BFF, que aceita o formulário nativo e responde 303.
- **Onde:** #428.

### Redirect do SSO para `0.0.0.0:3000`

- **Causa:** no Next standalone, o `req.url` traz o endereço em que o servidor escuta.
- **Solução:** a URL pública vem de `PUBLIC_URL` ou do `host`/`x-forwarded-host`.
- **Onde:** #313 (Fase 47) e #323.

## 8. Limitações conhecidas

- **Quem é removido no provedor de SSO** perde o acesso no próximo login. A renovação não consulta o provedor: com uso, a sessão aberta dura até 12 horas do login. Para cortar antes, desative a conta ou encerre as sessões dela.
- **Token roubado renova** como o verdadeiro, até as 12 horas. Aparece na trilha, mas não como outra sessão na lista.
- **Sessão aberta antes da migration 0085** não está na lista. "Encerrar todas as outras" não a alcança; ela vence em até 1 hora, e o owner a derruba com "Encerrar todas".
- **Até 30 s** para outras réplicas enxergarem uma revogação. Se a API não conseguir carregar ou renovar a lista de revogações, uma sessão cuja validade não puder ser confirmada recebe `503`.
- **Um provedor de SSO** por instância; sem SAML, sem SCIM. MFA só pelo provedor.
- **CSRF só pela `Origin`:** requisição sem `Origin` passa (o cookie é `sameSite=lax`).
- **CSP** com `'unsafe-inline'` em `script-src`.
- **A trilha não é imutável** e o pseudônimo do titular é sha256 sem chave (riscos aceitos).
- **Envio da trilha:** um destino por instância, até um minuto de atraso, e nada sai com o poller desligado. O destino que recusa um evento segura os seguintes até ser corrigido. O que já saiu não é alcançado pela exclusão de um titular. Uma cópia restaurada do banco envia para o mesmo destino: pause antes.
- **Durante uma troca de chave**, um token roubado assinado com a chave velha vale até vencer.
- **`useCan` libera tudo** enquanto o `/me` carrega; quem garante a permissão é a API.
- **Rotas do AgentOS fora do mapa de scopes** do Agno aceitam qualquer token válido.
- **A varredura de scope** cobre só as escritas das rotas próprias; um GET novo sem scope não é pego.
- **A política de senha mora nos schemas:** o `seed_owner.py` a confere antes de criar o owner, mas o seed da demo (`app/seed.py`) não.

## 9. Como testar

| Arquivo | O que prova |
|---|---|
| `api/tests/test_auth.py`, `test_users.py`, `test_users_admin.py` | Emissão, 401/403, papéis, corte de sessão, último owner, usuário removido |
| `api/tests/test_logout.py` | Revogação só da sessão, token sem prefixo, WebSocket fechado |
| `api/tests/test_senha_do_usuario.py` | Senha provisória, link de uso único e vencido, sem SMTP |
| `api/tests/test_conta_e_limites.py` | Espera do login por rede conhecida, IPv6 por `/64`, recuperação gasta por terceiros, link de senha e convite que caem com o acesso, owner removido em outra réplica |
| `api/tests/test_convite.py` | Uso único com dois aceites ao mesmo tempo, vencido, cancelado, reenviado, assentos, SSO, limite por IP, trilha sem segredo |
| `api/tests/test_link_de_teste.py` | Segredo e senha fora de banco, log e trilha; credencial que não vale em outra rota; tentativas de senha e limite por IP |
| `api/tests/test_sessoes.py` | Prazo de 12 horas, folga, abas ao mesmo tempo, recusas, encerrar uma, as outras e pelo owner, retenção, titular |
| `api/tests/test_oidc.py`, `test_evals_sso.py` | Provedor falso, ES256, troca de chave do provedor, `azp`, provedor na rede interna barrado |
| `api/tests/test_key_rotation*.py`, `test_secrets_rotation.py`, `test_evals_rotacao.py` | Troca com e sem a chave anterior; toda coluna cifrada está na lista do comando |
| `api/tests/test_audit.py`, `test_evals_auditoria.py` | O que entra, antes e depois, pseudônimo, retenção, service accounts, 500, export |
| `api/tests/test_envio_da_trilha.py` | Transação lenta sem perda, ordem com gravação concorrente, réplicas, queda e retomada, tetos, titular apagado antes do envio, retenção, segredo fora da trilha, aviso e saúde |
| `api/tests/test_client_ip.py`, `test_rate_limit.py`, `test_limite_de_runs.py` | IP confiável e limites |
| `api/tests/test_varredura_de_scope.py`, `test_viewer_sem_conteudo.py` | Toda escrita própria exige scope; leitor sem conteúdo de conversa |
| `api/tests/test_security_headers.py` | HSTS atrás de proxy, docs só em desenvolvimento |
| `web/src/test/bundle-secrets.test.ts` | Nenhum segredo no bundle do navegador |
| `web/src/test/proxy-keys.test.ts`, `oidc-routes.test.ts`, `bff-proxy-route.test.ts` | Chave anterior no painel, SSO e proxy |
| `web/src/test/session-routes.test.ts`, `session-renewal.test.tsx`, `sessions-and-invites.test.tsx` | Token novo só no cookie, tela parada não renova, páginas de convite e sessões |
| `web/e2e/login.spec.ts` | POST nativo antes da hidratação |
