import { expect, test } from "@playwright/test";

test.use({ storageState: { cookies: [], origins: [] } });

test("envia o login no corpo de um POST antes de o JavaScript do painel carregar", async ({
  page,
}) => {
  const email = "login-teste@example.com";
  const password = "valor-ficticio-de-regressao";
  await page.route(
    (url) => url.pathname.startsWith("/_next/static/") && url.pathname.endsWith(".js"),
    (route) => route.abort(),
  );
  await page.route("**/api/auth/login", (route) =>
    route.fulfill({ status: 303, headers: { location: "/login?login_erro=credenciais" } }),
  );

  await page.goto("/login", { waitUntil: "domcontentloaded" });
  const form = page.locator("form");
  await expect(form).toHaveAttribute("method", "post");
  await expect(form).toHaveAttribute("action", "/api/auth/login");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Senha", { exact: true }).fill(password);
  const [submission] = await Promise.all([
    page.waitForRequest((request) => new URL(request.url()).pathname === "/api/auth/login"),
    page.getByRole("button", { name: "Entrar", exact: true }).click(),
  ]);

  expect(submission.isNavigationRequest()).toBe(true);
  expect(submission.method()).toBe("POST");
  expect(new URL(submission.url()).search).toBe("");
  expect(Object.fromEntries(new URLSearchParams(submission.postData() ?? ""))).toEqual({
    email,
    password,
  });
  await expect(page).toHaveURL(/\/login\?login_erro=credenciais$/);
});
