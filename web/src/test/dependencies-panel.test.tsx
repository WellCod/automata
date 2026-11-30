import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DependenciesPanel } from "@/components/dependencies-panel";
import client from "@/lib/api/client";

vi.mock("@/lib/api/client", () => ({ default: { GET: vi.fn() } }));

function open(resource: "agent" | "base") {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <DependenciesPanel id="target" resource={resource} />
    </QueryClientProvider>,
  );
}

describe("dependências", () => {
  beforeEach(() => vi.resetAllMocks());

  it("distingue o time e o workflow que usa o agente via time", async () => {
    vi.mocked(client.GET).mockResolvedValue({
      data: {
        teams: [{ id: "team", name: "Suporte", versions: ["current"] }],
        workflows: [
          {
            id: "flow",
            name: "Triagem",
            versions: ["draft"],
            direct: false,
            via_teams: ["Suporte"],
          },
        ],
      },
    } as never);

    open("agent");

    expect(await screen.findByRole("link", { name: /Suporte.*Versão ativa/ })).toHaveAttribute(
      "href",
      "/times/team",
    );
    expect(
      screen.getByRole("link", { name: /Triagem.*Via time Suporte.*Rascunho/ }),
    ).toHaveAttribute("href", "/workflows/flow");
  });

  it("permite tentar novamente quando as dependências da base falham", async () => {
    vi.mocked(client.GET)
      .mockResolvedValueOnce({ error: {} } as never)
      .mockResolvedValueOnce({
        data: [{ id: "agent", name: "Assistente", versions: ["canary"] }],
      } as never);
    open("base");

    expect(await screen.findByRole("alert")).toHaveTextContent("Não foi possível carregar");
    await userEvent.click(screen.getByRole("button", { name: "Tentar novamente" }));
    expect(await screen.findByRole("link", { name: /Assistente.*Canário/ })).toHaveAttribute(
      "href",
      "/agents/agent",
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
