import { expect, test, type Page } from "@playwright/test";

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

const AGENT_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
const DRAFT_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb";

const mockAgentPage = {
  items: [
    {
      id: AGENT_ID,
      name: "Agente Teste",
      description: "Um agente de demonstração",
      created_at: "2025-01-01T00:00:00Z",
      updated_at: "2025-06-01T00:00:00Z",
      current_version: null,
      draft_version: {
        id: DRAFT_ID,
        version_number: 1,
        label: null,
        status: "draft",
        author: "panel",
        created_at: "2025-06-01T00:00:00Z",
      },
    },
  ],
  total: 1,
  page: 1,
  page_size: 20,
};

const mockAgentDetail = {
  ...mockAgentPage.items[0],
  payload: {
    schema_version: 1,
    model_id: "claude-sonnet-4-6",
    instructions: {
      persona: "Sou um assistente prestativo",
      situation: "",
      tone: "",
      objective: "",
      guardrails: "",
    },
    tools: [],
    capabilities: { extended_thinking: false, structured_output: false, vision: false },
    metadata: {},
  },
};

const mockCapabilities = {
  "claude-sonnet-4-6": { extended_thinking: false, structured_output: true, vision: true },
  "claude-opus-4-7": { extended_thinking: true, structured_output: true, vision: true },
};

const mockVersionSummary = {
  id: DRAFT_ID,
  version_number: 1,
  label: null,
  status: "draft",
  author: "panel",
  created_at: "2025-06-01T00:00:00Z",
};

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

async function mockAllApiRoutes(page: Page) {
  await page.route("**/api/auth/instance", (route) =>
    route.fulfill({ json: { app_name: "automata", app_logo: null, brl_per_usd: null } }),
  );
  await page.route("**/api/health", (route) =>
    route.fulfill({ json: { panel: { version: "dev" } } }),
  );
  await page.route("**/api/v1/**", (route) => {
    const url = route.request().url();
    const method = route.request().method();

    if (url.endsWith("/api/v1/me")) {
      return route.fulfill({
        json: { email: "e2e@test.local", role: "owner", scopes: ["agent_os:admin"] },
      });
    }
    if (url.includes("/models/capabilities")) {
      return route.fulfill({ json: mockCapabilities });
    }
    if (url.includes("/models/availability")) {
      return route.fulfill({ json: { "claude-sonnet-4-6": true, "claude-opus-4-7": true } });
    }
    if (url.includes("/eval-status")) {
      return route.fulfill({ json: [] });
    }
    if (url.includes("/guardrails/effective")) {
      return route.fulfill({ json: { floor: null } });
    }
    if (url.includes("/versions")) {
      return route.fulfill({ json: [] });
    }
    if (url.includes("/usage/rollup")) {
      return route.fulfill({ json: [] });
    }
    if (url.match(/\/configs\/[^/?]+\/teams/)) {
      return route.fulfill({ json: [] });
    }
    if (
      url.includes("/mcp-servers") ||
      url.includes("/approvals") ||
      url.includes("/knowledge-bases")
    ) {
      return route.fulfill({ json: [] });
    }
    if (url.includes("/linter") && method === "POST") {
      return route.fulfill({ json: [] });
    }
    if (url.includes("/draft") && method === "PUT") {
      return route.fulfill({ status: 201, json: mockVersionSummary });
    }
    if (url.match(/\/configs\/[^/?]+$/) && method === "GET") {
      return route.fulfill({ json: mockAgentDetail });
    }
    // a lista pede os arquivados à parte: devolver o mesmo agente o mostraria duas vezes
    if (url.includes("/configs") && url.includes("archived=true") && method === "GET") {
      return route.fulfill({ json: { ...mockAgentPage, items: [], total: 0 } });
    }
    if (url.includes("/configs") && method === "GET") {
      return route.fulfill({ json: mockAgentPage });
    }
    return route.continue();
  });
}

// ---------------------------------------------------------------------------
// Testes
// ---------------------------------------------------------------------------

test.describe("Lista de agentes", () => {
  test.beforeEach(async ({ page }) => {
    await mockAllApiRoutes(page);
  });

  test("exibe agentes carregados da API", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByText("Agente Teste")).toBeVisible();
    await expect(page.getByText("Um agente de demonstração")).toBeVisible();
  });

  test("exibe badge de rascunho quando há draft_version", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByText("Rascunho", { exact: true })).toBeVisible();
  });

  test("fecha a criação com Esc e abre o editor depois de criar no celular", async ({ page }) => {
    test.setTimeout(60_000);
    await page.setViewportSize({ width: 375, height: 812 });
    await page.addInitScript(() => localStorage.setItem("automata-theme", "dark"));
    let body: unknown;
    await page.route("**/api/v1/configs", async (route) => {
      if (route.request().method() !== "POST") return route.fallback();
      body = route.request().postDataJSON();
      await route.fulfill({ status: 201, json: { id: AGENT_ID } });
    });
    // Compila o editor antes da navegação para evitar recarga do HMR durante o submit.
    await page.goto(`/agents/${AGENT_ID}`);
    await expect(page.getByRole("tablist", { name: "Campos do prompt" })).toBeVisible();
    await page.goto("/");
    const trigger = page.getByRole("button", { name: "Novo agente" });
    const dialog = page.getByRole("dialog", { name: "Novo agente" });
    const name = dialog.getByRole("textbox", { name: "Nome do agente" });
    await trigger.click();
    await expect(name).toBeFocused();
    await expect(page.locator("html")).toHaveClass(/\bdark\b/);
    await name.fill("Rascunho cancelado");
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(trigger).toBeFocused();
    expect(body).toBeUndefined();

    await trigger.click();
    await expect(name).toHaveValue("");
    await name.fill("Atendimento de pedidos");
    await dialog.getByRole("combobox", { name: "Modelo" }).selectOption("claude-sonnet-4-6");
    await dialog.getByRole("textbox", { name: /Persona/ }).fill("Atendente da loja");
    await dialog.getByRole("textbox", { name: /Objetivo/ }).fill("Informe o prazo");
    await dialog.getByRole("button", { name: "Salvar rascunho" }).click();
    await expect(page).toHaveURL(`/agents/${AGENT_ID}`, { timeout: 25_000 });
    await expect(page.getByRole("tablist", { name: "Campos do prompt" })).toBeVisible();
    expect(body).toMatchObject({
      name: "Atendimento de pedidos",
      description: "Atendimento de pedidos",
      kind: "agent",
      initial_draft: {
        model_id: "claude-sonnet-4-6",
        persona: "Atendente da loja",
        objective: "Informe o prazo",
      },
    });
  });

  test("o atalho de teste leva ao chat no celular após carregar o agente", async ({ page }) => {
    test.setTimeout(60_000);
    await page.setViewportSize({ width: 390, height: 844 });
    // Compila a rota de detalhe antes do clique para o HMR não recarregar a lista em dev.
    await page.goto(`/agents/${AGENT_ID}`);
    await expect(page.getByRole("heading", { name: "Agente Teste" })).toBeVisible();
    await page.goto("/");
    await page.getByRole("link", { name: "Testar Agente Teste" }).click();

    await expect(page).toHaveURL(`/agents/${AGENT_ID}#testar`, { timeout: 40_000 });
    const panel = page.getByRole("complementary", { name: "Testar", exact: true });
    await expect(panel.getByRole("heading", { name: "Testar agente" })).toBeInViewport();
    await expect(panel).toBeFocused();

    const menuButton = page.getByRole("button", { name: "Abrir menu" });
    await menuButton.focus();
    await menuButton.press("Enter");
    const navigation = page.getByRole("navigation", { name: "Navegação principal" });
    await expect(navigation.getByRole("link", { name: "Agentes" })).toHaveAttribute(
      "aria-current",
      "location",
    );
    await page.keyboard.press("Escape");
    await expect(menuButton).toBeFocused();
    await expect(navigation).toBeHidden();
  });

  test("exibe estado vazio quando não há agentes", async ({ page }) => {
    await page.route("**/api/v1/configs*", (route) => {
      if (!route.request().url().includes("/configs/")) {
        return route.fulfill({
          json: { items: [], total: 0, page: 1, page_size: 20 },
        });
      }
      return route.continue();
    });
    await page.goto("/");
    // instância vazia mostra os passos do primeiro agente (UX-02)
    await expect(page.getByText("Seu primeiro agente")).toBeVisible();
  });
});

test.describe("Formulário de edição", () => {
  test.beforeEach(async ({ page }) => {
    await mockAllApiRoutes(page);
  });

  test("navega para o formulário ao clicar no agente", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("link", { name: "Abrir Agente Teste" }).click();
    await expect(page).toHaveURL(`/agents/${AGENT_ID}`);
    await expect(page.locator('input[name="name"]')).toHaveValue("Agente Teste");
  });

  test("a aba do navegador mostra o agente, a página e o endereço que não existe", async ({
    page,
  }) => {
    await page.goto(`/agents/${AGENT_ID}`);
    await expect(page).toHaveTitle("Agente Teste · automata");
    await page.goto("/times");
    await expect(page).toHaveTitle("Times · automata");
    await page.goto("/nao-existe");
    await expect(page).toHaveTitle("Página não encontrada · automata");
    await expect(page.getByRole("heading", { name: "Página não encontrada" })).toBeVisible();
  });

  test("popula campos com dados do agente", async ({ page }) => {
    await page.goto(`/agents/${AGENT_ID}`);
    await expect(page.locator('input[name="name"]')).toHaveValue("Agente Teste");
    await expect(page.locator('textarea[name="instructions.persona"]')).toHaveValue(
      "Sou um assistente prestativo",
    );
  });

  test("exibe erro de validação quando nome é apagado", async ({ page }) => {
    await page.goto(`/agents/${AGENT_ID}`);
    await page.locator('input[name="name"]').fill("");
    await page.getByRole("button", { name: /salvar rascunho/i }).click();
    await expect(page.getByText("Nome obrigatório")).toBeVisible();
  });

  test("salva rascunho com sucesso", async ({ page }) => {
    await page.goto(`/agents/${AGENT_ID}`);
    await page.locator('input[name="name"]').fill("Agente Renomeado");
    await page.getByRole("button", { name: /salvar rascunho/i }).click();
    await expect(page.getByText("Rascunho salvo")).toBeVisible();
  });

  test("envia o payload correto ao salvar", async ({ page }) => {
    let capturedBody: unknown = null;

    await page.route("**/api/v1/configs/**/draft", async (route) => {
      try {
        capturedBody = route.request().postDataJSON();
      } catch {}
      return route.fulfill({ status: 201, json: mockVersionSummary });
    });

    await page.goto(`/agents/${AGENT_ID}`);
    await page.getByRole("button", { name: /salvar rascunho/i }).click();
    await expect(page.getByText("Rascunho salvo")).toBeVisible();

    expect(capturedBody).toMatchObject({
      name: "Agente Teste",
      payload: { model_id: "claude-sonnet-4-6" },
    });
  });

  test("exibe erro quando API de salvar falha", async ({ page }) => {
    await page.route("**/api/v1/configs/**/draft", (route) => {
      return route.fulfill({ status: 500, json: { detail: "erro interno" } });
    });

    await page.goto(`/agents/${AGENT_ID}`);
    await page.getByRole("button", { name: /salvar rascunho/i }).click();
    // a mensagem da API aparece no lugar do texto genérico (UX-04)
    await expect(page.getByText("erro interno")).toBeVisible();
  });
});
