import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "@/lib/api/schema.d.ts";

type Conversation = components["schemas"]["WidgetConversation"];
type Message = components["schemas"]["WidgetMessage"];

const source = readFileSync(join(process.cwd(), "public/widget-chat.js"), "utf8");
const CHANNEL = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const SITE = "https://www.exemplo.com";
const STORAGE = `automata-widget:${CHANNEL}`;
const ANONYMOUS = `web:${CHANNEL}:v:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb`;
const IDENTIFIED = `web:${CHANNEL}:u:pessoa-1`;
const TOKEN = `v1.1900000000.${"n".repeat(16)}.${btoa("pessoa-1").replace(/=+$/, "")}.${"a".repeat(64)}`;

function message(author: Message["author"], text: string, changes: Partial<Message> = {}): Message {
  return {
    id: crypto.randomUUID(),
    author,
    text,
    created_at: "2026-12-22T10:00:00Z",
    can_rate: false,
    rating: null,
    ...changes,
  };
}

function conversation(changes: Partial<Conversation> = {}): Conversation {
  return {
    code: ANONYMOUS,
    identified: false,
    greeting: "",
    status: "bot",
    waiting: false,
    messages: [],
    ...changes,
  };
}

type Reply = Response | Error;
type Api = (method: string, path: string, init: RequestInit) => Reply;
let calls: { method: string; path: string; init: RequestInit }[];
let listeners: [EventTarget, string, EventListenerOrEventListenerObject][];

/** Abre a página com o HTML da rota e a API dada. */
function open(api: Api) {
  document.body.innerHTML = `
    <button id="close"></button>
    <main id="log"><ol id="messages"></ol><p id="typing" hidden></p><div id="problem"></div></main>
    <form id="form"><textarea id="text" disabled></textarea><button id="send" disabled></button></form>
    <code id="code"></code>`;
  Object.assign(document.body.dataset, {
    channel: CHANNEL,
    site: SITE,
    ticket: "prova",
    color: "#1d4ed8",
    textColor: "#ffffff",
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      const path = url.replace(`/api/widget/${CHANNEL}/`, "");
      calls.push({ method: init.method!, path, init });
      const reply = api(init.method!, path, init);
      if (reply instanceof Error) throw reply;
      return reply;
    }),
  );
  new Function(source)();
}

/** Mensagem do site para a página; por padrão, da janela que a abriu. */
function fromSite(data: unknown, origin = SITE, from: MessageEventSource | null = window.parent) {
  window.dispatchEvent(new MessageEvent("message", { data, origin, source: from }));
}
const identify = (token: string | null) => fromSite({ type: "automata:identify", token });
const credentialOf = (init: RequestInit) =>
  (init.headers as Record<string, string>)["X-Widget-Visitor"];
const refused = (status: number, code: string, text = "Recusado.") =>
  Response.json({ detail: { code, message: text } }, { status });
const text = () => document.getElementById("messages")!.textContent!;
const problem = () => document.getElementById("problem")!.textContent!;
const input = () => document.getElementById("text") as HTMLTextAreaElement;
const settled = () => vi.waitFor(() => expect(input().disabled).toBe(false));

beforeEach(() => {
  calls = [];
  listeners = [];
  sessionStorage.clear();
  // cada teste recarrega a página: os ouvintes da anterior precisam sair da janela
  for (const target of [window, document] as EventTarget[]) {
    const add = target.addEventListener.bind(target);
    vi.spyOn(target, "addEventListener").mockImplementation((type, listener, options) => {
      if (listener) listeners.push([target, type, listener]);
      add(type, listener, options);
    });
  }
});

afterEach(() => {
  for (const [target, type, listener] of listeners) target.removeEventListener(type, listener);
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

const opening =
  (view: Conversation, credential = "id.token"): Api =>
  (method, path) =>
    path === "session"
      ? Response.json({ ...view, credential })
      : method === "POST"
        ? Response.json({ ended: false }, { status: 202 })
        : Response.json(view);

describe("página do chat do site", () => {
  it("não usa eval nem escreve HTML a partir de texto", () => {
    expect(source).not.toMatch(
      /\beval\(|new Function|innerHTML|insertAdjacentHTML|document\.write/,
    );
    // a credencial fica na aba: no localStorage ela sobraria no aparelho dividido
    expect(source).not.toMatch(/localStorage|\.cookie/);
  });

  it("pede a identificação só ao site que a abriu e entra como anônima", async () => {
    const tell = vi.spyOn(window.parent, "postMessage").mockImplementation(() => {});
    open(opening(conversation({ greeting: "Como posso ajudar?" })));
    expect(tell).toHaveBeenCalledWith({ type: "automata:identify" }, SITE);
    identify(null);
    await settled();
    expect(text()).toContain("Como posso ajudar?");
    expect(document.getElementById("code")!.textContent).toBe(ANONYMOUS);
    const [entered] = calls;
    expect(JSON.parse(String(entered.init.body))).toEqual({ ticket: "prova", identity: null });
    expect(entered.init.credentials).toBe("omit");
    expect(JSON.parse(sessionStorage.getItem(STORAGE)!)).toEqual({
      credential: "id.token",
      code: ANONYMOUS,
    });
  });

  it("ignora mensagem de outra origem ou de outra janela", async () => {
    open(opening(conversation()));
    fromSite({ type: "automata:identify", token: TOKEN }, "https://mal.exemplo.net");
    fromSite({ type: "automata:identify", token: TOKEN }, SITE, null);
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(calls).toEqual([]);
  });

  it("HTML e link perigoso do modelo ficam como texto", async () => {
    const answer = [
      '<img src=x onerror="alert(1)"><script>alert(2)</script>',
      "[clique](javascript:alert(3)) data:text/html,x",
      "Veja https://www.exemplo.com/prazo?a=1&b=2. E (http://exemplo.com/x)",
    ].join("\n");
    open(opening(conversation({ messages: [message("assistant", answer)] })));
    identify(null);
    await settled();
    const list = document.getElementById("messages")!;
    expect(list.querySelectorAll("img, script")).toHaveLength(0);
    expect(list.textContent).toContain('<img src=x onerror="alert(1)">');
    const links = [...list.querySelectorAll("a")];
    expect(links.map((link) => link.href)).toEqual([
      "https://www.exemplo.com/prazo?a=1&b=2",
      "http://exemplo.com/x",
    ]);
    for (const link of links) {
      expect(link.rel).toBe("noopener noreferrer nofollow");
      expect(link.target).toBe("_blank");
    }
  });

  it("aplica o negrito da resposta sem aceitar HTML dentro dele", async () => {
    const text = "Fonte: **Troca <img src=x>**, 2 * 3 * 4";
    open(opening(conversation({ messages: [message("assistant", text)] })));
    identify(null);
    await settled();
    expect(document.querySelector("#messages strong")!.textContent).toBe("Troca <img src=x>");
    expect(document.querySelector("#messages p")!.textContent).toBe(
      "Fonte: Troca <img src=x>, 2 * 3 * 4",
    );
    expect(document.querySelector("#messages img")).toBeNull();
  });

  it("recarregada, a página volta à mesma conversa anônima sem abrir outra", async () => {
    sessionStorage.setItem(STORAGE, JSON.stringify({ credential: "a.b", code: ANONYMOUS }));
    open(opening(conversation({ messages: [message("visitor", "já perguntei")] })));
    identify(null);
    await settled();
    expect(calls.map((call) => call.path)).toEqual(["conversation"]);
    expect(credentialOf(calls[0].init)).toBe("a.b");
    expect(text()).toContain("já perguntei");
  });

  it("quem saiu do site não deixa a conversa para o próximo do aparelho", async () => {
    sessionStorage.setItem(STORAGE, JSON.stringify({ credential: "a.b", code: IDENTIFIED }));
    open(opening(conversation()));
    identify(null);
    await settled();
    expect(calls.map((call) => call.path)).toEqual(["session"]);
    // a sessão anterior vai junto para a API a encerrar
    expect(credentialOf(calls[0].init)).toBe("a.b");
    expect(JSON.parse(sessionStorage.getItem(STORAGE)!).code).toBe(ANONYMOUS);
  });

  it("a pessoa certa retoma a própria sessão; outra pessoa abre a dela", async () => {
    sessionStorage.setItem(STORAGE, JSON.stringify({ credential: "a.b", code: IDENTIFIED }));
    const view = conversation({ code: IDENTIFIED, identified: true });
    open(opening(view));
    identify(TOKEN);
    await settled();
    expect(calls.map((call) => call.path)).toEqual(["conversation"]);
    calls = [];
    const other = TOKEN.replace(btoa("pessoa-1").replace(/=+$/, ""), "cGVzc29hLTI");
    identify(other);
    await vi.waitFor(() => expect(calls.map((call) => call.path)).toContain("session"));
    expect(JSON.parse(String(calls[0].init.body)).identity).toBe(other);
  });

  it("entrar no meio da conversa anônima limpa a tela", async () => {
    let view = conversation({ messages: [message("visitor", "pergunta anônima")] });
    open((method, path) => opening(view)(method, path, {}));
    identify(null);
    await settled();
    view = conversation({ code: IDENTIFIED, identified: true });
    identify(TOKEN);
    await vi.waitFor(() => expect(document.getElementById("code")!.textContent).toBe(IDENTIFIED));
    expect(text()).not.toContain("pergunta anônima");
  });

  it("assinatura recusada segue anônima e avisa", async () => {
    open((method, path, init) =>
      path === "session" && JSON.parse(String(init.body)).identity
        ? refused(403, "identity_refused")
        : opening(conversation())(method, path, init),
    );
    identify(TOKEN);
    await settled();
    await vi.waitFor(() => expect(problem()).toContain("sem identificação"));
  });

  it("o reenvio depois da falha leva o mesmo id", async () => {
    let offline = true;
    open((method, path, init) => {
      if (path === "messages" && offline) return new Error("sem rede");
      return opening(conversation())(method, path, init);
    });
    identify(null);
    await settled();
    input().value = "Qual o prazo?";
    const submit = () =>
      document.getElementById("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    submit();
    await vi.waitFor(() => expect(problem()).toContain("Sem conexão"));
    expect(input().value).toBe("Qual o prazo?");
    offline = false;
    submit();
    await vi.waitFor(() => expect(input().value).toBe(""));
    const ids = calls
      .filter((call) => call.path === "messages")
      .map((call) => JSON.parse(String(call.init.body)).client_id);
    expect(ids).toHaveLength(2);
    expect(ids[0]).toBe(ids[1]);
  });

  it("a palavra de saída apaga a credencial e a conversa da tela", async () => {
    open((method, path, init) =>
      path === "messages"
        ? Response.json({ ended: true }, { status: 202 })
        : opening(conversation({ messages: [message("visitor", "assunto privado")] }))(
            method,
            path,
            init,
          ),
    );
    identify(null);
    await settled();
    input().value = "sair";
    input().dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    await vi.waitFor(() => expect(problem()).toContain("Conversa encerrada"));
    expect(sessionStorage.getItem(STORAGE)).toBeNull();
    expect(text()).toBe("");
    expect(input().disabled).toBe(true);
    // recarregada por dentro, a página perderia a prova de origem: quem a recria é o site
    const tell = vi.spyOn(window.parent, "postMessage").mockImplementation(() => {});
    [...document.querySelectorAll("button")]
      .find((button) => button.textContent === "Começar outra conversa")!
      .click();
    expect(tell.mock.calls).toEqual([[{ type: "automata:open" }, SITE]]);
  });

  it("avalia a resposta e mostra a nota escolhida", async () => {
    const answer = message("assistant", "30 dias.", { can_rate: true });
    open((method, path) => {
      if (method === "PUT") {
        answer.rating = "good";
        return new Response(null, { status: 204 });
      }
      return opening(conversation({ messages: [answer] }))(method, path, {});
    });
    identify(null);
    await settled();
    const pressed = () =>
      [...document.querySelectorAll('[aria-pressed="true"]')].map((button) => button.textContent);
    expect(pressed()).toEqual([]);
    [...document.querySelectorAll("button")].find((b) => b.textContent === "Ajudou")!.click();
    await vi.waitFor(() => expect(pressed()).toEqual(["Ajudou"]));
    const rated = calls.find((call) => call.method === "PUT")!;
    expect(rated.path).toBe(`messages/${answer.id}/feedback`);
  });

  it("Esc e o botão pedem ao site para fechar", async () => {
    open(opening(conversation()));
    const tell = vi.spyOn(window.parent, "postMessage").mockImplementation(() => {});
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    document.getElementById("close")!.click();
    expect(tell.mock.calls).toEqual([
      [{ type: "automata:close" }, SITE],
      [{ type: "automata:close" }, SITE],
    ]);
  });
});
