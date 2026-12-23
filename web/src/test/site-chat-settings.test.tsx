import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  parseSiteChat,
  SiteChatFields,
  type SiteChatForm,
  siteChatForm,
  SiteChatInstall,
} from "@/components/site-chat-settings";
import type { Channel } from "@/lib/api/channels";

vi.mock("@/lib/api/client", () => ({ default: { POST: vi.fn(), DELETE: vi.fn() } }));

import client from "@/lib/api/client";

const CHANNEL = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const SETTINGS = {
  origins: ["https://www.exemplo.com"],
  title: "Fale com a gente",
  color: "#1d4ed8",
  position: "right" as const,
  greeting: "",
  monthly_usd: 20,
  daily_messages_per_visitor: 50,
  daily_messages: 1000,
};

function install(credentialFields: string[] = []) {
  const channel = {
    id: CHANNEL,
    kind: "web",
    credential_fields: credentialFields,
    web_settings: SETTINGS,
  } as Partial<Channel> as Channel;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SiteChatInstall channel={channel} />
    </QueryClientProvider>,
  );
}

function Fields({ onChange }: { onChange: (form: SiteChatForm) => void }) {
  const [form, setForm] = useState(() => siteChatForm(null));
  return (
    <SiteChatFields
      value={form}
      className=""
      onChange={(next) => {
        setForm(next);
        onChange(next);
      }}
    />
  );
}

beforeEach(() => {
  vi.mocked(client.POST).mockResolvedValue({ data: { identity_key: "chave-nova" } } as never);
  vi.mocked(client.DELETE).mockResolvedValue({ data: undefined } as never);
});
afterEach(() => vi.clearAllMocks());

describe("campos do chat do site", () => {
  it("monta o que a API espera a partir do que foi digitado", async () => {
    const onChange = vi.fn<(form: SiteChatForm) => void>();
    const user = userEvent.setup();
    render(<Fields onChange={onChange} />);
    await user.type(
      screen.getByLabelText(/Endereços do site/),
      "https://www.exemplo.com{Enter}https://loja.exemplo.com",
    );
    await user.type(screen.getByLabelText(/Teto do canal no mês/), "12,50");
    await user.selectOptions(screen.getByLabelText("Posição do botão"), "left");
    expect(parseSiteChat(onChange.mock.lastCall![0])).toEqual({
      ...SETTINGS,
      origins: ["https://www.exemplo.com", "https://loja.exemplo.com"],
      monthly_usd: 12.5,
      position: "left",
    });
  });

  it("sem endereço ou sem teto não salva", () => {
    const form = siteChatForm(SETTINGS);
    expect(() => parseSiteChat({ ...form, origins: " \n" })).toThrow(/endereço/);
    expect(() => parseSiteChat({ ...form, monthlyUsd: "" })).toThrow(/teto/);
    expect(parseSiteChat(form)).toEqual(SETTINGS);
  });
});

describe("instalação do chat do site", () => {
  it("mostra o trecho com o id do canal", () => {
    install();
    expect(
      screen.getByText(
        `<script src="${window.location.origin}/widget.js" data-channel="${CHANNEL}" defer></script>`,
      ),
    ).toBeInTheDocument();
  });

  it("a chave de identificação aparece uma vez", async () => {
    const user = userEvent.setup();
    install();
    await user.click(screen.getByRole("button", { name: "Criar chave de identificação" }));
    expect(await screen.findByText("chave-nova")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Já guardei" }));
    expect(screen.queryByText("chave-nova")).toBeNull();
  });

  it("trocar ou desligar a chave pede confirmação", async () => {
    const user = userEvent.setup();
    install(["identity_key"]);
    await user.click(screen.getByRole("button", { name: "Trocar chave" }));
    expect(client.POST).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Confirmar troca" }));
    expect(await screen.findByText("chave-nova")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Desligar identificação" }));
    expect(client.DELETE).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Confirmar" }));
    expect(client.DELETE).toHaveBeenCalledTimes(1);
  });
});
