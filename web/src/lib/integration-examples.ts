export type ExampleLanguage = "curl" | "python" | "javascript";
export type ResourceKind = "agent" | "team" | "workflow";

export const EXAMPLE_LABELS: Record<ExampleLanguage, string> = {
  curl: "curl",
  python: "Python",
  javascript: "JavaScript",
};

export const ADDRESS_PLACEHOLDER = "https://SUA-API";

/**
 * Chamada pronta para o recurso escolhido. O token vem sempre de variável de ambiente: o
 * exemplo é feito para ser copiado, e token colado em código acaba no repositório.
 */
export function integrationExample(
  language: ExampleLanguage,
  baseUrl: string | null,
  kind: ResourceKind,
  configId: string,
): string {
  const url = `${baseUrl ?? ADDRESS_PLACEHOLDER}/${kind}s/${configId}/runs`;
  if (language === "curl")
    return `# export AUTOMATA_TOKEN com o token da integração
curl -sS "${url}" \\
  -H "Authorization: Bearer $AUTOMATA_TOKEN" \\
  -F "message=Olá" \\
  -F "stream=false" \\
  -F 'factory_input={"end_user":"cliente-42"}'`;
  if (language === "python")
    return `# pip install httpx
import json
import os

import httpx

response = httpx.post(
    "${url}",
    headers={"Authorization": f"Bearer {os.environ['AUTOMATA_TOKEN']}"},
    data={
        "message": "Olá",
        "stream": "false",
        # quem está falando no seu sistema: separa conversa e memória
        "factory_input": json.dumps({"end_user": "cliente-42"}),
    },
    timeout=300,
)
response.raise_for_status()
run = response.json()
print(run["status"], run["session_id"], run["content"])`;
  return `// Node 18 ou mais novo, no servidor: o token não pode ir para o navegador
const body = new FormData();
body.set("message", "Olá");
body.set("stream", "false");
// quem está falando no seu sistema: separa conversa e memória
body.set("factory_input", JSON.stringify({ end_user: "cliente-42" }));

const response = await fetch("${url}", {
  method: "POST",
  headers: { Authorization: \`Bearer \${process.env.AUTOMATA_TOKEN}\` },
  body,
});
if (!response.ok) throw new Error(\`HTTP \${response.status}: \${await response.text()}\`);
const run = await response.json();
console.log(run.status, run.session_id, run.content);`;
}
