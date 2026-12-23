import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const source = readFileSync(join(process.cwd(), "public/widget.js"), "utf8");
const PANEL = "https://painel.exemplo.com";
const CHANNEL = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const CONFIG = {
  title: "Fale com a gente",
  color: "#1d4ed8",
  text_color: "#fff",
  position: "right",
};

let root: ShadowRoot | null;

/** Cola o trecho na página, como o cliente faz, e espera o botão. */
async function install(config: Response = Response.json(CONFIG)) {
  const script = document.createElement("script");
  script.dataset.channel = CHANNEL;
  Object.defineProperty(script, "src", { value: `${PANEL}/widget.js` });
  Object.defineProperty(document, "currentScript", { value: script, configurable: true });
  const fetchMock = vi.fn().mockResolvedValue(config);
  vi.stubGlobal("fetch", fetchMock);
  new Function(source)();
  await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled());
  await new Promise((resolve) => setTimeout(resolve, 0));
  return fetchMock;
}

const button = () => root!.querySelector("button")!;
const frame = () => root!.querySelector("iframe");
const conversation = () => root!.querySelector<HTMLElement>("#conversation")!;

/** Mensagem recebida pela página do cliente, da origem e da janela dadas. */
function receive(type: string, origin = PANEL, from: MessageEventSource | null = null) {
  window.dispatchEvent(
    new MessageEvent("message", {
      data: { type },
      origin,
      source: from ?? frame()!.contentWindow,
    }),
  );
}

beforeEach(() => {
  root = null;
  const attach = Element.prototype.attachShadow;
  vi.spyOn(Element.prototype, "attachShadow").mockImplementation(function (this: Element, init) {
    expect(init.mode).toBe("closed");
    root = attach.call(this, init);
    return root;
  });
});

afterEach(() => {
  delete window.AutomataWidget;
  document.body.replaceChildren();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("script do site", () => {
  it("não usa eval, HTML de texto, dependência nem armazenamento do site do cliente", () => {
    expect(source).not.toMatch(
      /\beval\(|new Function|innerHTML|insertAdjacentHTML|document\.write|import\s|require\(|localStorage|sessionStorage|\.cookie/,
    );
    expect(source.length).toBeLessThan(12_000);
  });

  it("mostra um botão acessível e só cria o iframe ao abrir", async () => {
    const fetchMock = await install();
    expect(fetchMock).toHaveBeenCalledWith(`${PANEL}/api/widget/${CHANNEL}/config`, {
      credentials: "omit",
    });
    expect(button().getAttribute("aria-label")).toBe("Abrir conversa: Fale com a gente");
    expect(button().getAttribute("aria-expanded")).toBe("false");
    expect(frame()).toBeNull();
    button().click();
    expect(button().getAttribute("aria-expanded")).toBe("true");
    expect(conversation().hidden).toBe(false);
    expect(frame()!.title).toBe("Fale com a gente");
    expect(frame()!.src).toBe(`${PANEL}/widget/${CHANNEL}`);
    // sem isto a API não saberia em que site a página abriu
    expect(frame()!.referrerPolicy).toBe("origin");
  });

  it("Esc e o pedido da página fecham e devolvem o foco ao botão", async () => {
    await install();
    const focus = vi.spyOn(button(), "focus");
    button().click();
    button().dispatchEvent(
      new KeyboardEvent("keydown", { key: "Escape", bubbles: true, composed: true }),
    );
    expect(conversation().hidden).toBe(true);
    button().click();
    receive("automata:close");
    expect(conversation().hidden).toBe(true);
    expect(focus).toHaveBeenCalledTimes(2);
  });

  it("recomeçar troca o iframe por um novo e segue aberto", async () => {
    await install();
    button().click();
    const old = frame()!;
    receive("automata:open");
    expect(frame()).not.toBe(old);
    expect(root!.querySelectorAll("iframe")).toHaveLength(1);
    expect(conversation().hidden).toBe(false);
  });

  it("ignora mensagem de outra origem ou de outra janela", async () => {
    await install();
    button().click();
    const post = vi.spyOn(frame()!.contentWindow!, "postMessage");
    receive("automata:close", "https://mal.exemplo.net");
    receive("automata:close", PANEL, window);
    receive("automata:identify", "https://mal.exemplo.net");
    receive("automata:identify", PANEL, window);
    receive("automata:navegar");
    expect(conversation().hidden).toBe(false);
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(post).not.toHaveBeenCalled();
  });

  it("entrega a identidade só quando a página pede, e só à origem do painel", async () => {
    await install();
    window.AutomataWidget!.identify(async () => "v1.assinado");
    button().click();
    const post = vi.spyOn(frame()!.contentWindow!, "postMessage");
    receive("automata:identify");
    await vi.waitFor(() =>
      expect(post).toHaveBeenCalledWith({ type: "automata:identify", token: "v1.assinado" }, PANEL),
    );
    window.AutomataWidget!.identify(null);
    await vi.waitFor(() =>
      expect(post).toHaveBeenLastCalledWith({ type: "automata:identify", token: null }, PANEL),
    );
    expect(post.mock.calls.every(([, target]) => (target as unknown) === PANEL)).toBe(true);
  });

  it("identificação que falha segue anônima", async () => {
    await install();
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    window.AutomataWidget!.identify(() => Promise.reject(new Error("fora")));
    button().click();
    const post = vi.spyOn(frame()!.contentWindow!, "postMessage");
    receive("automata:identify");
    await vi.waitFor(() =>
      expect(post).toHaveBeenCalledWith({ type: "automata:identify", token: null }, PANEL),
    );
    expect(warn).toHaveBeenCalled();
  });

  it("canal desligado ou site fora da lista: sem botão, com aviso no console", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    await install(new Response(null, { status: 404 }));
    await vi.waitFor(() => expect(warn).toHaveBeenCalled());
    expect(root).toBeNull();
    expect(document.body.childElementCount).toBe(0);
  });
});
