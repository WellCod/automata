// @ts-check
// Chat do site (ADR-0060). Uso: <script src="https://painel/widget.js" data-channel="id" defer>
(() => {
  const script = document.currentScript;
  if (!(script instanceof HTMLScriptElement) || window.AutomataWidget) return;
  const channel = script.dataset.channel ?? "";
  const panel = new URL(script.src).origin;

  /** @type {AutomataIdentity} */
  let identity = null;
  /** @type {HTMLIFrameElement | null} */
  let frame = null;
  /** @type {HTMLButtonElement | null} */
  let button = null;
  /** @type {HTMLElement | null} */
  let holder = null;
  let title = "";
  // pedidos feitos antes de o botão existir
  let openWhenReady = false;
  // a página do iframe avisou que já ouve mensagens
  let listening = false;
  // só o pedido mais novo de identificação chega à página
  let identityTurn = 0;

  /** @param {{ type: "automata:open" | "automata:close" } | { type: "automata:identify", token: AutomataIdentityToken }} message */
  function post(message) {
    // com o destino exato, outra página que tomasse o iframe não receberia o token
    if (listening) frame?.contentWindow?.postMessage(message, panel);
  }

  async function sendIdentity() {
    const turn = ++identityTurn;
    /** @type {AutomataIdentityToken} */
    let token = null;
    try {
      token = typeof identity === "function" ? await identity() : identity;
    } catch {
      console.warn("Automata: a função de identificação falhou; a conversa segue anônima.");
    }
    if (turn === identityTurn)
      post({ type: "automata:identify", token: typeof token === "string" ? token : null });
  }

  /** @param {boolean} open */
  function show(open) {
    if (!button || !holder) return;
    if (open && !frame) {
      frame = document.createElement("iframe");
      frame.title = title;
      // a página confere por aqui em que site ela abriu; o caminho e a busca não vão
      frame.referrerPolicy = "origin";
      frame.src = `${panel}/widget/${channel}`;
      holder.append(frame);
    }
    holder.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
    button.setAttribute("aria-label", `${open ? "Fechar" : "Abrir"} conversa: ${title}`);
    post({ type: open ? "automata:open" : "automata:close" });
    if (open) frame?.focus();
    else button.focus();
  }

  window.addEventListener("message", (event) => {
    if (event.origin !== panel || !frame || event.source !== frame.contentWindow) return;
    if (event.data?.type === "automata:close") show(false);
    if (event.data?.type === "automata:open") {
      // conversa nova: recarregada por dentro, a página não diria mais em que site abriu
      frame.remove();
      frame = null;
      listening = false;
      show(true);
    }
    if (event.data?.type === "automata:identify") {
      listening = true;
      void sendIdentity();
      // fechado enquanto a página carregava: ela não precisa buscar respostas
      if (holder?.hidden) post({ type: "automata:close" });
    }
  });

  window.AutomataWidget = {
    open: () => {
      openWhenReady = true;
      show(true);
    },
    close: () => {
      openWhenReady = false;
      if (holder && !holder.hidden) show(false);
    },
    identify: (next) => {
      identity = next;
      if (listening) void sendIdentity();
    },
  };

  /** @param {{ title: string, color: string, text_color: string, position: string }} config */
  function mount(config) {
    title = config.title;
    const side = config.position === "left" ? "left" : "right";
    const host = document.createElement("div");
    // fechado: o CSS e os scripts do site não alcançam o que está dentro
    const root = host.attachShadow({ mode: "closed" });
    const style = new CSSStyleSheet();
    style.replaceSync(`
      :host { all: initial; }
      button {
        position: fixed; bottom: 20px; ${side}: 20px; z-index: 2147483646;
        width: 56px; height: 56px; padding: 0; border: 0; border-radius: 50%; cursor: pointer;
        background: ${config.color}; color: ${config.text_color};
        box-shadow: 0 2px 10px rgb(0 0 0 / 35%); transition: transform 0.15s;
      }
      button:hover { transform: scale(1.06); }
      button:focus-visible {
        outline: 3px solid ${config.text_color}; box-shadow: 0 0 0 6px ${config.color};
      }
      svg { display: block; width: 26px; height: 26px; margin: auto; }
      [hidden] { display: none; }
      #conversation {
        position: fixed; bottom: 88px; ${side}: 20px; z-index: 2147483647;
        width: 380px; height: min(600px, calc(100vh - 108px)); overflow: hidden;
        border-radius: 12px; background: #fff; box-shadow: 0 4px 24px rgb(0 0 0 / 30%);
        animation: enter 0.15s;
      }
      iframe { display: block; width: 100%; height: 100%; border: 0; }
      @keyframes enter { from { opacity: 0; transform: translateY(8px); } }
      @media (max-width: 480px) {
        #conversation { inset: 0; width: auto; height: auto; border-radius: 0; }
      }
      @media (prefers-reduced-motion: reduce) {
        button, #conversation { transition: none; animation: none; }
        button:hover { transform: none; }
      }
    `);
    // regra criada por script não passa pelo style-src do site
    root.adoptedStyleSheets = [style];

    button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-controls", "conversation");
    button.setAttribute("aria-expanded", "false");
    button.setAttribute("aria-label", `Abrir conversa: ${title}`);
    const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    icon.setAttribute("viewBox", "0 0 24 24");
    icon.setAttribute("aria-hidden", "true");
    const bubble = document.createElementNS("http://www.w3.org/2000/svg", "path");
    bubble.setAttribute("fill", "currentColor");
    bubble.setAttribute(
      "d",
      "M4 3h16a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H9l-5 4v-4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z",
    );
    icon.append(bubble);
    button.append(icon);
    button.addEventListener("click", () => show(holder?.hidden ?? false));

    holder = document.createElement("div");
    holder.id = "conversation";
    holder.hidden = true;
    // dentro do iframe quem trata o Esc é a própria página, que pede para fechar
    host.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !holder?.hidden) show(false);
    });
    root.append(button, holder);
    document.body.append(host);
    if (openWhenReady) show(true);
  }

  fetch(`${panel}/api/widget/${encodeURIComponent(channel)}/config`, { credentials: "omit" })
    .then((response) => (response.ok ? response.json() : Promise.reject(new Error())))
    // erro ao montar o botão não é falta de configuração: aparece como ele é
    .then(mount, () =>
      console.warn(
        "Automata: chat indisponível. Confira o data-channel, se o canal está ligado e se o" +
          " endereço deste site está na lista dele.",
      ),
    );
})();
