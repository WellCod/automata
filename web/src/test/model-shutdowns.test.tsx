import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DEFAULT_RUN, RunControlsEditor } from "@/components/run-controls-editor";
import { ModelSelector } from "@/components/model-selector";

vi.mock("@/lib/api/client", () => ({ default: { GET: vi.fn() } }));

import client from "@/lib/api/client";

const CAPS = { extended_thinking: false, structured_output: true, vision: true };
const RESPONSES: Record<string, unknown> = {
  "/api/v1/models/capabilities": { "gpt-6-luna": CAPS, "gpt-4o": CAPS, o3: CAPS },
  "/api/v1/models/availability": { "gpt-6-luna": true, "gpt-4o": true, o3: true },
  "/api/v1/models/shutdowns": {
    o3: { shutdown_on: "2026-12-11", successor: "gpt-6.2-sol", retired: true },
    "gpt-4o": { shutdown_on: "2027-01-14", successor: "gpt-6-luna", retired: false },
  },
};

function wrapper({ children }: { children: React.ReactNode }) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  vi.mocked(client.GET).mockImplementation(((path: string) =>
    Promise.resolve({ data: RESPONSES[path] })) as never);
});

describe("modelo com data para sair", () => {
  it("não oferece o desligado e mostra a data de quem vai sair", async () => {
    render(<ModelSelector value="gpt-6-luna" onChange={vi.fn()} />, { wrapper });
    expect(await screen.findByRole("option", { name: "o3 (desligado)" })).toBeDisabled();
    expect(screen.getByRole("option", { name: "gpt-4o (sai em 14/01/2027)" })).toBeEnabled();
    expect(screen.getByRole("option", { name: "gpt-6-luna" })).toBeEnabled();
    expect(screen.queryByText(/troque por/i)).not.toBeInTheDocument();
  });

  it("avisa quem ainda usa o desligado, com o substituto", async () => {
    render(<ModelSelector value="o3" onChange={vi.fn()} />, { wrapper });
    expect(
      await screen.findByText(/desligou este modelo em 11\/12\/2026.*gpt-6\.2-sol/i),
    ).toBeVisible();
    expect(screen.getByRole("option", { name: "o3 (desligado)" })).toBeEnabled();
  });

  it("não oferece o desligado como reserva", async () => {
    render(
      <RunControlsEditor
        value={DEFAULT_RUN}
        onChange={vi.fn()}
        modelId="gpt-6-luna"
        capabilities={CAPS}
      />,
      { wrapper },
    );
    expect(await screen.findByRole("option", { name: "o3 (desligado)" })).toBeDisabled();
  });
});
