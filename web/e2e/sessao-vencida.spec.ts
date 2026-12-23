import { expect, test } from "@playwright/test";

// diálogo de login aberto por cima de outro diálogo com texto: foco e clique fora são do navegador
test("login por cima da tela não perde o que estava em edição", async ({ page }) => {
  let sessionValid = true;
  await page.route("**/api/auth/instance", (route) =>
    route.fulfill({ json: { app_name: "automata", app_logo: null, brl_per_usd: null } }),
  );
  await page.route("**/api/health", (route) => route.fulfill({ json: {} }));
  await page.route("**/api/auth/oidc", (route) =>
    route.fulfill({ json: { enabled: false, label: "", password_login: true } }),
  );
  await page.route("**/api/auth/login", (route) => {
    sessionValid = true;
    return route.fulfill({ json: { ok: true, must_change_password: false } });
  });
  await page.route("**/api/api/v1/**", (route) => {
    if (!sessionValid) return route.fulfill({ status: 401, body: "Sessão expirada" });
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/me"))
      return route.fulfill({
        json: { id: "u1", email: "ana@exemplo.com", role: "owner", scopes: ["agent_os:admin"] },
      });
    if (path.endsWith("/configs"))
      return route.fulfill({
        json: {
          items: [
            {
              id: "a1",
              name: "Agente Teste",
              description: "",
              kind: "agent",
              current_version: null,
            },
          ],
          total: 1,
        },
      });
    if (path.includes("/models/")) return route.fulfill({ json: {} });
    return route.fulfill({ json: [] });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Novo agente" }).click();
  const newAgent = page.getByRole("dialog", { name: "Novo agente" });
  await newAgent.getByLabel(/^Nome/).fill("Cobrança");

  sessionValid = false;
  // a consulta periódica de aprovações encontra o 401
  const login = page.getByRole("dialog", { name: "Sua sessão terminou" });
  await expect(login).toBeVisible({ timeout: 20_000 });
  await page.keyboard.press("Escape");
  await login.getByLabel("Senha", { exact: true }).click();
  await page.keyboard.type("valor-ficticio");
  await login.getByRole("button", { name: "Entrar", exact: true }).click();

  await expect(login).toBeHidden();
  await expect(newAgent.getByLabel(/^Nome/)).toHaveValue("Cobrança");
  // o foco volta a funcionar no diálogo de baixo
  await newAgent.getByLabel(/^Nome/).fill("Cobrança 2");
  await expect(newAgent.getByLabel(/^Nome/)).toHaveValue("Cobrança 2");
});
