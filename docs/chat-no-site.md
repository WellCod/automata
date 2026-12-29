# Chat no site do cliente

Como colocar um agente, time ou workflow publicado do Automata numa página sua. A decisão está na [ADR-0060](adr/0060-widget-de-chat.md), e o funcionamento por dentro, no [módulo 08 do manual](manual/08-conversas/README.md#chat-do-site).

## 1. Criar o canal

O painel precisa estar em HTTPS num domínio que o navegador do visitante alcance.

1. Em **Canais** (owner), clique em **Novo canal** e escolha **Chat no site**.
2. Informe os **endereços do site**, um por linha: `https://www.exemplo.com`. É o endereço exato, sem caminho e sem barra no fim. Com e sem `www` são dois endereços. Curinga e `http` são recusados. `http://localhost:3000` pode ser cadastrado para testar, mas só funciona numa instância de desenvolvimento.
3. Defina o **teto do canal no mês** e as mensagens por dia. São obrigatórios.
4. Salve e copie o trecho.

## 2. Colar o trecho

Antes de `</body>`, em cada página que deve ter o chat:

```html
<script src="https://painel.exemplo.com/widget.js" data-channel="ID-DO-CANAL" defer></script>
```

O id do canal é público. O trecho não tem segredo.

O botão aparece no canto escolhido. Se não aparecer, abra o console do navegador: o script avisa quando o canal está desligado ou o endereço do site não está na lista. Uma mudança no canal leva até 5 minutos para chegar ao botão.

Dá para abrir e fechar por um botão seu:

```html
<button type="button" onclick="AutomataWidget.open()">Falar com a gente</button>
```

`AutomataWidget` existe depois que o script carrega e tem `open()`, `close()` e `identify()`.

## 3. Liberar no CSP do site

Só se o seu site manda `Content-Security-Policy`. Acrescente o endereço do painel em três diretivas:

```
script-src https://painel.exemplo.com;
connect-src https://painel.exemplo.com;
frame-src https://painel.exemplo.com;
```

- `script-src`: o `widget.js`.
- `connect-src`: a cor, o título e a posição do botão.
- `frame-src`: a janela da conversa.

Não precisa de `unsafe-inline` nem de `unsafe-eval`. Se o site usa `nonce`, ponha-o na tag do script.

Uma `Referrer-Policy` do site não atrapalha: o script define a do `iframe`.

## 4. Identificar quem fez login (opcional)

Sem isto, todo visitante é anônimo: a conversa vale na aba aberta e não há memória. Com isto, a pessoa vê o mesmo histórico em qualquer aparelho, e o agente pode usar a memória dela.

1. No canal, clique em **Criar chave de identificação** e guarde a chave **no servidor** do site. Ela aparece uma vez.
2. Crie no seu servidor uma rota que só responde a quem está logado e devolve o token assinado.
3. Na página, entregue ao chat uma função que busca o token.

```html
<script>
  addEventListener("load", () => {
    AutomataWidget?.identify(async () => {
      const response = await fetch("/chat-token");
      return response.ok ? response.text() : null;
    });
  });
</script>
```

Use a função, e não um token pronto: cada token vale poucos minutos e **abre uma sessão só**, e a função é chamada de novo quando a janela precisa de outro. `null` é "ninguém entrou". Quando a pessoa sair do site, chame `AutomataWidget.identify(null)`: a conversa dela some da tela e a sessão é encerrada.

### O token

```
v1.<vence>.<nonce>.<pessoa>.<assinatura>
```

| Parte | O que é |
|---|---|
| `vence` | Segundos desde 1970, no máximo 10 minutos à frente |
| `nonce` | 16 a 64 caracteres aleatórios (`A-Z a-z 0-9 _ -`), novos a cada token |
| `pessoa` | Id do usuário no seu sistema, em base64url sem `=`. O id tem até 128 caracteres: letras, números e `_ . @ + -` |
| `assinatura` | HMAC-SHA256 em hexadecimal, com a chave do canal, do texto `automata-widget.<id do canal>.v1.<vence>.<nonce>.<pessoa>` |

Prefira um id interno que não muda. E-mail funciona, mas vira o código do titular e aparece para a equipe.

### Python

```python
import base64
import hashlib
import hmac
import secrets
import time


def chat_token(key: str, channel_id: str, person: str) -> str:
    encoded = base64.urlsafe_b64encode(person.encode()).decode().rstrip("=")
    signed = f"v1.{int(time.time()) + 300}.{secrets.token_urlsafe(24)}.{encoded}"
    message = f"automata-widget.{channel_id}.{signed}"
    signature = hmac.new(key.encode(), message.encode(), hashlib.sha256).hexdigest()
    return f"{signed}.{signature}"
```

### Node

```js
import { createHmac, randomBytes } from "node:crypto";

export function chatToken(key, channelId, person) {
  const expires = Math.floor(Date.now() / 1000) + 300;
  const nonce = randomBytes(24).toString("base64url");
  const signed = `v1.${expires}.${nonce}.${Buffer.from(person).toString("base64url")}`;
  const signature = createHmac("sha256", key)
    .update(`automata-widget.${channelId}.${signed}`)
    .digest("hex");
  return `${signed}.${signature}`;
}
```

`person` vem da sessão do seu servidor, **nunca** de um parâmetro da requisição: quem escolhe o id lê a conversa daquela pessoa. A rota responde com `Cache-Control: no-store`.

Token recusado não quebra o chat: a janela avisa e a conversa segue anônima.

### Trocar a chave

**Trocar chave** e **Desligar identificação** valem na hora e encerram as sessões identificadas abertas. Troque se a chave vazar. O histórico fica, porque é da pessoa, e não da chave.

## 5. O que acontece com cada conversa

- **Anônimo que entra na conta:** começa uma conversa nova, a dele. A anônima não é juntada, porque num aparelho dividido ela pode ser de outra pessoa. Ela segue a retenção da instância.
- **Recarregar ou trocar de página** na mesma aba mantém a conversa. Fechar a aba encerra a anônima para o visitante.
- **Sessão:** 12 horas. Depois disso a anônima recomeça, e a identificada continua do mesmo histórico.
- **Atendente:** quem pede uma pessoa cai em **Conversas**, e a resposta aparece na janela. Se a sessão do visitante já terminou, a tela avisa o atendente.
- **Revisão humana do workflow:** a janela mostra que a resposta depende de uma conferência, e a resposta aparece depois da decisão.

## 6. Limites

| Limite | Valor |
|---|---|
| Teto de custo do canal no mês | Obrigatório, definido no canal |
| Mensagens por dia, por visitante e do canal inteiro | Obrigatórios, definidos no canal |
| Mensagens por dia dos anônimos de uma mesma rede | Um quarto do limite do canal, ou o limite por visitante quando ele é maior |
| Limite de gasto por pessoa no mês | Opcional, definido no canal |
| Mensagens por minuto | 20 por visitante, 60 por IP, 120 por canal |
| Conversas novas por minuto | 20 por IP, 300 por canal |
| Tamanho da mensagem | 4.000 caracteres |

- O visitante anônimo pode abrir outra conversa e voltar a ter o limite por visitante cheio. O limite por rede impede que um só gaste o dia de todos, e o teto do canal segura o gasto. Quem o site identifica não entra na conta da rede.
- **O teto pode passar um pouco.** O custo só é conhecido quando o provedor responde. O excesso é o de uma chamada ao modelo por resposta em andamento, até `CHANNEL_MAX_CONCURRENT` (8 por padrão) em cada processo da API.
- O limite por IP só existe com `CLIENT_IP_HEADER` no painel e `TRUSTED_PROXIES` na API. Configure os dois antes de publicar o chat.
- Escritório ou escola inteira atrás de um IP divide o limite por IP e o diário dos anônimos. No IPv6 vale a rede `/64`.

## 7. Segurança

- **A lista de endereços vale para navegadores.** Outro site não consegue mostrar a janela nem abrir conversa a partir dela. Um programa pode forjar o endereço e conversar com o agente: por isso os limites e o teto. Trate o agente do site como público, e não dê a ele ferramenta que você não daria a um desconhecido.
- **A conversa não roda na sua página.** Ela fica num `iframe` do painel. O seu site não lê as mensagens, e o que o modelo escreve não chega ao seu HTML. A resposta aparece como texto, só com links `http` e `https`.
- **O seu site e a janela só trocam três avisos:** abrir, fechar e identificar, com a origem conferida dos dois lados.
- **Sem cookie.** A credencial do visitante fica no `sessionStorage` do `iframe` e só abre a própria conversa.

## 8. Privacidade

- O painel não grava cookie no visitante. O que fica no navegador é necessário para a conversa e some com a aba. Confira com o seu jurídico se o aviso de cookies do site precisa citá-lo.
- A janela diz que é um assistente automático, sempre. O **aviso de primeiro contato** do canal vem antes da primeira resposta.
- O texto da conversa vai para o provedor do modelo. Cite isso na política de privacidade do site ([minutas](legal/README.md)).
- Em **Seus dados**, a janela mostra o código do visitante (`web:…`). Com ele, a pessoa pede a cópia ou a exclusão, e o owner atende em **Titulares**. Sem o código, não há como achar uma conversa anônima.
- Escrever "sair" encerra e apaga os dados, como nos outros canais.
- A retenção (`CONVERSATION_RETENTION_DAYS`) vale para o chat.
