const API_LIMIT = 1024 * 1024;
export const WEBHOOK_BODY_LIMIT = 256 * 1024;

export function proxyPath(segments: string[]): string | null {
  if (
    segments.length === 0 ||
    segments.some((part) => part === "" || part === "." || part === ".." || /[\\\\/%?#]/.test(part))
  )
    return null;
  const normalized = segments[0] === "v1" ? ["api", ...segments] : segments;
  if (normalized.slice(0, 3).join("/").toLowerCase() === "api/v1/auth") return null;
  return normalized.map(encodeURIComponent).join("/");
}

export function bodyLimit(path: string, method: string): number {
  const upload =
    /^api\/v1\/(knowledge-bases\/[^/]+\/contents\/file|configs\/[^/]+\/eval-cases\/import)$/;
  return method === "POST" && upload.test(path) ? 25 * API_LIMIT : API_LIMIT;
}

export async function boundedBody(
  request: Pick<Request, "body" | "headers">,
  max: number,
): Promise<Uint8Array<ArrayBuffer> | null> {
  const declared = request.headers.get("content-length");
  if (declared !== null && Number(declared) > max) return null;
  if (!request.body) return new Uint8Array();
  const reader = request.body.getReader();
  const parts: Uint8Array[] = [];
  let size = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.length;
      if (size > max) {
        void reader.cancel().catch(() => {});
        return null;
      }
      parts.push(value);
    }
  } finally {
    reader.releaseLock();
  }
  const result = new Uint8Array(size);
  let offset = 0;
  for (const part of parts) {
    result.set(part, offset);
    offset += part.length;
  }
  return result;
}
