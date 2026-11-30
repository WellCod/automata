export type DiffLine = { kind: "same" | "removed" | "added"; text: string };

export type DiffFragment = { text: string; changed: boolean };

// acima disso a tabela da LCS fica grande demais para o navegador
const MAX_CELLS = 250_000;

/** Diff por linha para a revisão de parágrafos e listas. */
export function diffLines(before: string, after: string): DiffLine[] | null {
  return diffParts(before.split("\n"), after.split("\n"));
}

function diffParts(before: string[], after: string[]): DiffLine[] | null {
  if (before.length * after.length > MAX_CELLS) return null;
  // lcs[i][j]: tamanho da maior subsequência comum depois dos índices i e j
  const lcs: number[][] = Array.from({ length: before.length + 1 }, () =>
    new Array<number>(after.length + 1).fill(0),
  );
  for (let i = before.length - 1; i >= 0; i--)
    for (let j = after.length - 1; j >= 0; j--)
      lcs[i][j] =
        before[i] === after[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
  // no empate, a remoção sai antes da inclusão
  const diff: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < before.length && j < after.length) {
    if (before[i] === after[j]) {
      diff.push({ kind: "same", text: before[i] });
      i++;
      j++;
    } else if (lcs[i + 1][j] >= lcs[i][j + 1]) {
      diff.push({ kind: "removed", text: before[i++] });
    } else {
      diff.push({ kind: "added", text: after[j++] });
    }
  }
  while (i < before.length) diff.push({ kind: "removed", text: before[i++] });
  while (j < after.length) diff.push({ kind: "added", text: after[j++] });
  return diff;
}

function appendFragment(fragments: DiffFragment[], text: string, changed: boolean) {
  if (!text) return;
  const previous = fragments.at(-1);
  if (previous?.changed === changed) previous.text += text;
  else fragments.push({ text, changed });
}

/** Destaca palavras e pontuação, preservando cada resposta e seus espaços. */
export function diffWords(before: string, after: string) {
  const tokens = /[\p{L}\p{M}\p{N}_]+|\s+|[^\s]/gu;
  const original = before.match(tokens) ?? [];
  const retry = after.match(tokens) ?? [];
  const commonLength = Math.min(original.length, retry.length);
  let prefix = 0;
  while (prefix < commonLength && original[prefix] === retry[prefix]) prefix++;
  let suffix = 0;
  while (
    suffix < commonLength - prefix &&
    original[original.length - suffix - 1] === retry[retry.length - suffix - 1]
  )
    suffix++;

  const originalChanges = original.slice(prefix, original.length - suffix);
  const retryChanges = retry.slice(prefix, retry.length - suffix);
  const prefixText = original.slice(0, prefix).join("");
  const suffixText = original.slice(original.length - suffix).join("");
  const beforeFragments: DiffFragment[] = [];
  const afterFragments: DiffFragment[] = [];
  appendFragment(beforeFragments, prefixText, false);
  appendFragment(afterFragments, prefixText, false);

  if (originalChanges.length && retryChanges.length) {
    const diff = diffParts(originalChanges, retryChanges);
    if (diff === null) return null;
    for (const { kind, text } of diff) {
      if (kind !== "added") appendFragment(beforeFragments, text, kind === "removed");
      if (kind !== "removed") appendFragment(afterFragments, text, kind === "added");
    }
  } else {
    appendFragment(beforeFragments, originalChanges.join(""), true);
    appendFragment(afterFragments, retryChanges.join(""), true);
  }

  appendFragment(beforeFragments, suffixText, false);
  appendFragment(afterFragments, suffixText, false);
  return { before: beforeFragments, after: afterFragments };
}

/** Agrupa alterações próximas e recorta o texto em comum ao redor delas. */
export function diffWithContext(fragments: DiffFragment[], wordCount = 5): DiffFragment[][] {
  if (!fragments.some(({ changed }) => changed)) return [];

  const excerpts: DiffFragment[][] = [[]];
  for (const [index, fragment] of fragments.entries()) {
    const excerpt = excerpts.at(-1)!;
    if (fragment.changed) {
      excerpt.push(fragment);
      continue;
    }

    const hasChangeBefore = index > 0;
    const hasChangeAfter = index < fragments.length - 1;
    const words = Array.from(fragment.text.matchAll(/\S+/g));
    const limit = wordCount * (hasChangeBefore && hasChangeAfter ? 2 : 1);
    if (words.length <= limit) {
      excerpt.push(fragment);
      continue;
    }

    if (hasChangeBefore) {
      const last = words[wordCount - 1];
      excerpt.push({
        text: fragment.text.slice(0, last.index + last[0].length) + " …",
        changed: false,
      });
    }

    if (hasChangeAfter) {
      const first = words[words.length - wordCount];
      const context = { text: "… " + fragment.text.slice(first.index), changed: false };
      if (hasChangeBefore) excerpts.push([context]);
      else excerpt.push(context);
    }
  }
  return excerpts;
}
