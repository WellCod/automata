import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { useForm } from "react-hook-form";
import { beforeEach, describe, expect, it, vi } from "vitest";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/lib/api/users", () => ({ useCan: () => true }));
vi.mock("@/lib/api/client", () => ({
  default: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), DELETE: vi.fn() },
}));

import { ArchivedConfigs } from "@/components/archived-configs";
import { ConfigLifecycle } from "@/components/config-lifecycle";
import { ImportConfig } from "@/components/import-config";
import client from "@/lib/api/client";
import { useConfigEditor, type ConfigDetail } from "@/lib/use-config-editor";

function wrapper({ children }: { children: ReactNode }) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}

const detail = (over: Record<string, unknown> = {}) =>
  ({
    id: "c1",
    name: "Atendimento",
    description: "x",
    kind: "agent",
    payload: null,
    current_version: null,
    draft_version: { id: "v1", version_number: 1 },
    archived_at: null,
    ...over,
  }) as unknown as ConfigDetail;

beforeEach(() => vi.clearAllMocks());

describe("ações do config", () => {
  it("mostra quem ainda usa quando arquivar é recusado", async () => {
    vi.mocked(client.POST).mockResolvedValue({
      error: { detail: "Ainda em uso por: time 'Vendas'." },
      response: { status: 409 },
    } as never);
    render(<ConfigLifecycle config={detail()} basePath="/agents" canWrite />, { wrapper });
    await userEvent.click(screen.getByRole("button", { name: "Arquivar" }));
    const dialog = await screen.findByRole("dialog", { name: "Arquivar Atendimento?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Arquivar" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("time 'Vendas'");
  });

  it("duplicar abre a cópia", async () => {
    vi.mocked(client.POST).mockResolvedValue({ data: { id: "c2" } } as never);
    render(<ConfigLifecycle config={detail()} basePath="/agents" canWrite />, { wrapper });
    await userEvent.click(screen.getByRole("button", { name: "Duplicar" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/agents/c2"));
  });

  it("arquivado avisa e só oferece desarquivar", () => {
    const archived = detail({ archived_at: "2026-12-22T12:00:00Z" });
    render(<ConfigLifecycle config={archived} basePath="/agents" canWrite />, { wrapper });
    expect(screen.getByRole("status")).toHaveTextContent("Arquivado em 22/12/2026");
    expect(screen.getByRole("button", { name: "Desarquivar" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Arquivar" })).not.toBeInTheDocument();
  });

  it("a lista de arquivados some quando não há nenhum", async () => {
    vi.mocked(client.GET).mockResolvedValue({ data: { items: [] } } as never);
    render(<ArchivedConfigs kind="team" />, { wrapper });
    await waitFor(() => expect(client.GET).toHaveBeenCalled());
    expect(screen.queryByText(/Arquivados/)).not.toBeInTheDocument();
  });
});

describe("importar", () => {
  const file = (text: string) => new File([text], "time.json", { type: "application/json" });
  const openDialog = async () => {
    render(<ImportConfig />, { wrapper });
    await userEvent.click(screen.getByRole("button", { name: "Importar" }));
    return screen.findByRole("dialog", { name: "Importar configuração" });
  };

  it("mostra a prévia com os avisos e abre o time importado", async () => {
    const configs = [
      { kind: "agent", name: "Trocas", created: false, id: "a1" },
      { kind: "team", name: "Vendas", created: true, id: null },
    ];
    vi.mocked(client.POST).mockImplementation((async (path: string) => ({
      data: path.endsWith("preview")
        ? { configs, warnings: ["base 'x' não existe aqui"], errors: [] }
        : { configs: [configs[0], { ...configs[1], id: "t1" }], warnings: [] },
    })) as never);
    const dialog = await openDialog();
    await userEvent.upload(within(dialog).getByLabelText("Arquivo"), file("{}"));
    const entries = await within(dialog).findByRole("list", { name: "O que entra" });
    expect(entries).toHaveTextContent("Trocas · agente, já existe aqui e será usado");
    expect(entries).toHaveTextContent("Vendas · time, entra como rascunho");
    expect(within(dialog).getByText("base 'x' não existe aqui")).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Importar como rascunho" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/times/t1"));
  });

  it("não deixa importar com erro nem com arquivo que não é JSON", async () => {
    vi.mocked(client.POST).mockResolvedValue({
      data: { configs: [], warnings: [], errors: ["o arquivo cita quem não veio nele"] },
    } as never);
    const dialog = await openDialog();
    const input = within(dialog).getByLabelText("Arquivo");
    const confirm = within(dialog).getByRole("button", { name: "Importar como rascunho" });
    await userEvent.upload(input, file("{}"));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("quem não veio");
    expect(confirm).toBeDisabled();
    await userEvent.upload(input, file("não é json"));
    expect(await within(dialog).findByText(/não é um JSON/)).toBeInTheDocument();
    expect(confirm).toBeDisabled();
  });
});

it("rascunho salvo por outra pessoa: mantém o texto e só troca quando pedem", async () => {
  type Values = { name: string; description: string };
  const toFormValues = (config: ConfigDetail): Values => ({
    name: config.name,
    description: config.description,
  });
  let saved = detail();
  vi.mocked(client.GET).mockImplementation((async () => ({ data: saved })) as never);
  vi.mocked(client.PUT).mockResolvedValue({
    error: { detail: "salvo por outra pessoa" },
    response: { status: 409 },
  } as never);
  const { result } = renderHook(
    () => {
      const form = useForm<Values>({ defaultValues: { name: "", description: "" } });
      // o editor de verdade lê o isDirty na renderização
      void form.formState.isDirty;
      const editor = useConfigEditor({
        configId: "c1",
        form,
        toFormValues,
        toPayload: () => ({}) as never,
      });
      return { form, editor };
    },
    { wrapper },
  );
  await waitFor(() => expect(result.current.form.getValues("name")).toBe("Atendimento"));
  act(() => result.current.form.setValue("name", "Meu texto", { shouldDirty: true }));

  // a outra pessoa salva, e a tela recarrega por baixo do formulário em edição
  saved = detail({ name: "Da Ana", draft_version: { id: "v2", version_number: 2 } });
  await act(async () => void (await result.current.editor.refetch()));
  act(() => result.current.editor.save.mutate(result.current.form.getValues()));
  await waitFor(() => expect(result.current.editor.conflict).toBe(true));
  expect(vi.mocked(client.PUT).mock.calls[0]?.[1]).toMatchObject({
    body: { base_version_id: "v1" },
  });
  expect(result.current.form.getValues("name")).toBe("Meu texto");

  // a recarga falhou: o texto não pode dar lugar à cópia antiga do cache
  vi.mocked(client.GET).mockResolvedValueOnce({ error: { detail: "fora do ar" } } as never);
  await act(async () => result.current.editor.discardAndReload());
  expect(result.current.form.getValues("name")).toBe("Meu texto");
  expect(result.current.editor.conflict).toBe(true);

  await act(async () => result.current.editor.discardAndReload());
  expect(result.current.form.getValues("name")).toBe("Da Ana");
  await waitFor(() => expect(result.current.editor.conflict).toBe(false));
});
