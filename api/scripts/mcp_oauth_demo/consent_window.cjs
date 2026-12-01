const path = require("node:path");
const { chromium } = require(require.resolve("@playwright/test", {
  paths: [path.resolve(__dirname, "../../../web")],
}));

const CALLBACK = process.env.DEMO_OAUTH_CALLBACK ?? 'http://127.0.0.1:9415/callback';
const ISSUER = process.env.DEMO_OAUTH_ISSUER_URL ?? 'http://127.0.0.1:9015';
const WINDOW_CLOSED = 20;
const WINDOW_EXPIRED = 21;
const CONSENT_TIMEOUT_MS = 180_000;

async function run() {
  const url = new URL(process.argv[2]);
  if (url.origin !== ISSUER || url.pathname !== '/authorize' ||
      url.searchParams.get('redirect_uri') !== CALLBACK) {
    throw new Error('Endereço de consentimento local inválido.');
  }

  const mode = process.argv[3];
  const headless = mode !== '--visible';
  const browser = await chromium.launch({ headless }).catch(() =>
    chromium.launch({ channel: 'chrome', headless }),
  );

  let timer;
  try {
    const page = await browser.newPage({ viewport: { width: 850, height: 650 } });
    let resolveOutcome;
    const result = new Promise((resolve) => { resolveOutcome = resolve; });
    const closed = () => resolveOutcome(WINDOW_CLOSED);
    page.once('close', closed);
    browser.once('disconnected', closed);
    page.on('response', (response) => {
      const address = new URL(response.url());
      const endpoint = address.origin + address.pathname;
      if (endpoint === CALLBACK && response.status() === 200) resolveOutcome(0);
    });

    const opened = page.goto(url.href, { waitUntil: 'domcontentloaded' });
    const earlyOutcome = await Promise.race([result, opened.then(() => null)]);
    if (earlyOutcome !== null) return earlyOutcome;
    timer = setTimeout(() => resolveOutcome(WINDOW_EXPIRED), CONSENT_TIMEOUT_MS);

    if (['--headless-close', '--headless-accept', '--headless-cancel'].includes(mode)) {
      const label = mode === '--headless-cancel' ? 'Cancelar' : 'Autorizar demo';
      const button = page.getByRole('button', { name: label, exact: true });
      await button.waitFor({ timeout: 8000 });
      if (mode === '--headless-close') {
        await page.close();
      } else {
        await button.click();
      }
    }

    const outcome = await result;
    if (mode === '--headless-expire' && outcome === WINDOW_EXPIRED) {
      // Confirma no emissor que a autorização abandonada já perdeu a validade.
      const expiredConsent = await page.request.post(url.origin + '/authorize', {
        headers: { Origin: url.origin },
        form: { decision: 'allow' },
        maxRedirects: 0,
        timeout: 5000,
      });
      const body = await expiredConsent.json();
      if (expiredConsent.status() !== 400 || body.detail !== 'Autorização local expirada.') {
        throw new Error('O emissor não recusou o formulário expirado.');
      }
    }
    return outcome;
  } finally {
    clearTimeout(timer);
    await browser.close();
  }
}

run().then(code => { process.exitCode = code; }, () => { process.exitCode = 22; });
