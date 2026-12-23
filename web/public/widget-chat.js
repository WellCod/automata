// @ts-check
// Página do iframe do chat do site (ADR-0060). O que vem do modelo só entra como texto.
(() => {
  /** @typedef {import("../src/lib/api/schema.d.ts").components["schemas"]} Schemas */
  /** @typedef {Schemas["WidgetConversation"]} Conversation */
  /** @typedef {Schemas["WidgetMessage"]} Message */
  /** @typedef {{ credential: string, code: string }} Saved */

  const {
    channel = "",
    site = "",
    ticket = "",
    color = "",
    textColor = "",
  } = document.body.dataset;
  const STORAGE = `automata-widget:${channel}`;
  const AUTHORS = {
    visitor: "Você",
    assistant: "Assistente automático",
    attendant: "Atendente",
    system: "Aviso",
  };
  const OFFLINE = "Sem conexão com o atendimento. Tente de novo em instantes.";
  // o site demorou a dizer quem é a pessoa: segue anônima, e a identificação ainda vale depois
  const IDENTITY_WAIT_MS = 8000;
  const FAST_POLL_MS = 2000;
  const HUMAN_POLL_MS = 3000;
  const IDLE_POLL_MS = 15000;

  /**
   * @template {HTMLElement} T
   * @param {string} id
   * @param {new () => T} type
   * @returns {T}
   */
  function element(id, type) {
    const found = document.getElementById(id);
    if (!(found instanceof type)) throw new Error(`falta #${id}`);
    return found;
  }
  const log = element("log", HTMLElement);
  const list = element("messages", HTMLOListElement);
  const typing = element("typing", HTMLElement);
  const problem = element("problem", HTMLElement);
  const form = element("form", HTMLFormElement);
  const input = element("text", HTMLTextAreaElement);
  const send = element("send", HTMLButtonElement);
  const code = element("code", HTMLElement);

  // pelo CSSOM, que o CSP deixa passar sem estilo inline no HTML
  document.documentElement.style.setProperty("--color", color);
  document.documentElement.style.setProperty("--text-color", textColor);

  // o armazenamento pode estar bloqueado dentro de iframe: a conversa vale até recarregar
  /** @type {Saved | null} */
  let session = null;
  /** @returns {Saved | null} */
  function stored() {
    try {
      const saved = JSON.parse(sessionStorage.getItem(STORAGE) ?? "null");
      return typeof saved?.credential === "string" && typeof saved?.code === "string"
        ? { credential: saved.credential, code: saved.code }
        : null;
    } catch {
      return null;
    }
  }
  /** @param {Saved | null} next */
  function keep(next) {
    session = next;
    try {
      if (next) sessionStorage.setItem(STORAGE, JSON.stringify(next));
      else sessionStorage.removeItem(STORAGE);
    } catch {
      // só em memória
    }
  }

  class Refused extends Error {
    /** @param {string} reason @param {string} message */
    constructor(reason, message) {
      super(message);
      this.reason = reason;
    }
  }

  /**
   * @param {string} method
   * @param {string} path
   * @param {unknown} [body]
   * @param {string | undefined} [credential]
   * @returns {Promise<unknown>}
   */
  async function call(method, path, body, credential = session?.credential) {
    /** @type {Response} */
    let response;
    try {
      response = await fetch(`/api/widget/${channel}/${path}`, {
        method,
        // o cookie de quem está logado no painel não vai junto
        credentials: "omit",
        headers: {
          "Content-Type": "application/json",
          ...(credential ? { "X-Widget-Visitor": credential } : {}),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new Refused("offline", OFFLINE);
    }
    if (response.status === 204) return null;
    const answer = await response.json().catch(() => null);
    if (!response.ok)
      throw new Refused(answer?.detail?.code ?? "offline", answer?.detail?.message ?? OFFLINE);
    return answer;
  }

  /** @param {string} message @param {{ label: string, run: () => void }} [action] */
  function complain(message, action) {
    problem.replaceChildren(message);
    if (action) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = action.label;
      button.addEventListener("click", action.run);
      problem.append(" ", button);
    }
    log.scrollTop = log.scrollHeight;
  }
  // o site recria o iframe: num location.reload() o Referer que prova a origem não vai
  const reopen = () => tellSite({ type: "automata:open" });
  const restart = { label: "Começar outra conversa", run: reopen };

  /** @param {boolean} enabled */
  function allowWriting(enabled) {
    input.disabled = !enabled;
    send.disabled = !enabled;
  }

  const retry = { label: "Tentar de novo", run: reopen };

  /** @param {unknown} error @param {typeof retry} [action] */
  function explain(error, action) {
    const refused = error instanceof Refused ? error : new Refused("offline", OFFLINE);
    if (refused.reason === "ended" || refused.reason === "reload") {
      if (refused.reason === "ended") keep(null);
      stopPolling();
      allowWriting(false);
      complain(refused.message, restart);
    } else if (refused.reason === "unavailable") {
      stopPolling();
      allowWriting(false);
      complain(refused.message);
    } else {
      complain(refused.message, action);
    }
  }

  // --- mensagens -------------------------------------------------------------------------

  /**
   * Resposta do modelo com o **negrito** aplicado; o resto da marcação fica como texto.
   * @param {HTMLElement} target
   * @param {string} text
   */
  function writeText(target, text) {
    // o grupo capturado cai nas posições ímpares do split
    text.split(/\*\*([^*\n]+)\*\*/).forEach((part, index) => {
      if (index % 2 === 0) return writeLinks(target, part);
      const strong = document.createElement("strong");
      writeLinks(strong, part);
      target.append(strong);
    });
  }

  /**
   * Texto com os endereços http(s) clicáveis; qualquer outra coisa fica como texto.
   * @param {HTMLElement} target
   * @param {string} text
   */
  function writeLinks(target, text) {
    let position = 0;
    for (const found of text.matchAll(/https?:\/\/[^\s<>"'`]+/gi)) {
      // a pontuação do fim é da frase, não do endereço
      const address = found[0].replace(/[.,;:!?)\]}*_]+$/, "");
      /** @type {URL} */
      let url;
      try {
        url = new URL(address);
      } catch {
        continue;
      }
      if (url.protocol !== "https:" && url.protocol !== "http:") continue;
      const link = document.createElement("a");
      link.href = url.href;
      link.textContent = address;
      link.target = "_blank";
      link.rel = "noopener noreferrer nofollow";
      target.append(text.slice(position, found.index), link);
      position = found.index + address.length;
    }
    target.append(text.slice(position));
  }

  /** @param {Message} message */
  function rating(message) {
    const group = document.createElement("div");
    group.className = "rating";
    group.setAttribute("role", "group");
    group.setAttribute("aria-label", "Avaliar esta resposta");
    /** @type {[Schemas["WidgetFeedbackInput"]["rating"], string][]} */
    const options = [
      ["good", "Ajudou"],
      ["bad", "Não ajudou"],
    ];
    for (const [value, label] of options) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.setAttribute("aria-pressed", String(message.rating === value));
      button.addEventListener("click", () => {
        call("PUT", `messages/${message.id}/feedback`, { rating: value }).then(refresh, explain);
      });
      group.append(button);
    }
    return group;
  }

  /** @type {Map<string, { row: HTMLLIElement, rating: string | null }>} */
  const shown = new Map();

  /** @param {keyof typeof AUTHORS} author @param {string} text */
  function line(author, text) {
    const row = document.createElement("li");
    row.className = author;
    const who = document.createElement("span");
    who.className = author === "visitor" ? "visually-hidden" : "who";
    who.textContent = AUTHORS[author];
    const body = document.createElement("p");
    writeText(body, text);
    row.append(who, body);
    return row;
  }

  /** @param {Conversation} conversation */
  function render(conversation) {
    const atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
    const before = shown.size;
    code.textContent = conversation.code;
    if (conversation.greeting && !shown.has("greeting")) {
      const row = line("assistant", conversation.greeting);
      shown.set("greeting", { row, rating: null });
      list.append(row);
    }
    for (const message of conversation.messages) {
      const known = shown.get(message.id);
      // o leitor de tela lê o que entra na lista: a linha que não mudou não é refeita
      if (known && known.rating === message.rating) continue;
      const row = line(message.author, message.text);
      if (message.can_rate) row.append(rating(message));
      if (known) known.row.replaceWith(row);
      else list.append(row);
      shown.set(message.id, { row, rating: message.rating });
    }
    typing.hidden = !conversation.waiting;
    if (atEnd || shown.size !== before) log.scrollTop = log.scrollHeight;
  }

  function clearMessages() {
    shown.clear();
    list.replaceChildren();
    problem.replaceChildren();
  }

  // --- busca das respostas ---------------------------------------------------------------

  let open = true;
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let timer;
  function stopPolling() {
    clearTimeout(timer);
    timer = undefined;
  }

  /** @param {Conversation | null} conversation */
  function schedule(conversation) {
    stopPolling();
    // fechado ou em outra aba, ninguém está lendo
    if (!open || document.hidden || !session) return;
    const delay = conversation?.waiting
      ? FAST_POLL_MS
      : conversation?.status === "human"
        ? HUMAN_POLL_MS
        : IDLE_POLL_MS;
    timer = setTimeout(refresh, delay);
  }

  async function refresh() {
    const asked = session;
    if (!asked) return;
    /** @type {Conversation | null} */
    let conversation = null;
    try {
      conversation = /** @type {Conversation} */ (await call("GET", "conversation"));
      // a pessoa trocou enquanto a resposta vinha: ela é de outra conversa
      if (session !== asked) return;
      render(conversation);
    } catch (error) {
      if (session !== asked) return;
      explain(error);
      // sem credencial ou sem canal não há o que repetir
      if (!session || (error instanceof Refused && error.reason === "unavailable")) return;
    }
    schedule(conversation);
  }

  // --- quem está falando -----------------------------------------------------------------

  /** @param {string} token @returns {string | null} */
  function personIn(token) {
    try {
      const part = token.split(".")[3].replaceAll("-", "+").replaceAll("_", "/");
      return atob(part);
    } catch {
      return null;
    }
  }

  let entering = 0;
  /** @param {string | null} token */
  async function enter(token) {
    const turn = ++entering;
    stopPolling();
    allowWriting(false);
    const previous = session ?? stored();
    const samePerson = token
      ? previous?.code === `web:${channel}:u:${personIn(token)}`
      : previous?.code.startsWith(`web:${channel}:v:`);
    if (previous && samePerson) {
      session = previous;
      try {
        const conversation = /** @type {Conversation} */ (await call("GET", "conversation"));
        if (turn !== entering) return;
        problem.replaceChildren();
        render(conversation);
        ready(conversation);
        return;
      } catch (error) {
        if (turn !== entering) return;
        if (!(error instanceof Refused && error.reason === "ended")) {
          explain(error, retry);
          return;
        }
        keep(null);
      }
    }
    // outra pessoa, ou ninguém, neste aparelho: a conversa anterior sai da tela
    clearMessages();
    try {
      await openSession(token, previous?.credential, turn);
    } catch (error) {
      if (turn !== entering) return;
      if (token && error instanceof Refused && error.reason === "identity_refused") {
        await enter(null);
        complain("Não foi possível confirmar quem você é. A conversa segue sem identificação.");
        return;
      }
      explain(error, retry);
    }
  }

  /** @param {string | null} token @param {string | undefined} previous @param {number} turn */
  async function openSession(token, previous, turn) {
    const opened = /** @type {Schemas["WidgetOpened"]} */ (
      await call("POST", "session", { ticket, identity: token }, previous)
    );
    if (turn !== entering) return;
    keep({ credential: opened.credential, code: opened.code });
    render(opened);
    ready(opened);
  }

  /** @param {Conversation} conversation */
  function ready(conversation) {
    allowWriting(true);
    if (open) input.focus();
    schedule(conversation);
  }

  // --- envio -----------------------------------------------------------------------------

  // o reenvio do mesmo texto depois de uma falha leva o mesmo id e não duplica
  /** @type {{ text: string, id: string } | null} */
  let unsent = null;

  async function say() {
    const text = input.value.trim();
    if (!text || send.disabled) return;
    if (unsent?.text !== text) unsent = { text, id: crypto.randomUUID() };
    send.disabled = true;
    const asked = session;
    try {
      const sent = /** @type {Schemas["WidgetSent"]} */ (
        await call("POST", "messages", { text, client_id: unsent.id })
      );
      if (session !== asked) return;
      unsent = null;
      input.value = "";
      problem.replaceChildren();
      if (sent.ended) {
        keep(null);
        stopPolling();
        clearMessages();
        code.textContent = "";
        allowWriting(false);
        complain("Conversa encerrada. Os seus dados estão sendo apagados.", restart);
        return;
      }
      send.disabled = false;
      typing.hidden = false;
      await refresh();
    } catch (error) {
      if (session !== asked) return;
      send.disabled = false;
      explain(error);
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    void say();
  });
  input.addEventListener("keydown", (event) => {
    // Enter no meio de um acento ou ideograma confirma a escrita, não a mensagem
    if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    void say();
  });

  // --- conversa com o site ---------------------------------------------------------------

  /** @param {{ type: "automata:open" | "automata:close" | "automata:identify" }} message */
  function tellSite(message) {
    window.parent.postMessage(message, site);
  }
  element("close", HTMLButtonElement).addEventListener("click", () =>
    tellSite({ type: "automata:close" }),
  );
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") tellSite({ type: "automata:close" });
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stopPolling();
    else if (open) void refresh();
  });

  const identityWait = setTimeout(() => void enter(null), IDENTITY_WAIT_MS);
  window.addEventListener("message", (event) => {
    // só o site que abriu esta página, e só a janela dele
    if (event.origin !== site || event.source !== window.parent) return;
    const message = event.data;
    if (message?.type === "automata:open") {
      open = true;
      if (!input.disabled) input.focus();
      void refresh();
    } else if (message?.type === "automata:close") {
      open = false;
      stopPolling();
    } else if (message?.type === "automata:identify") {
      clearTimeout(identityWait);
      void enter(typeof message.token === "string" ? message.token : null);
    }
  });
  tellSite({ type: "automata:identify" });
})();
