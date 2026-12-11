import { isIP } from "node:net";

export const runtime = "nodejs";
export const maxDuration = 150;

const REQUEST_LIMIT = 128 * 1024;
const RESPONSE_LIMIT = 4 * 1024 * 1024;
const SESSION_COOKIE = "__Host-contextrelay";
const RETRYABLE = new Set([502, 503, 504]);
const NO_STORE = { "Cache-Control": "private, no-store" };

class SizeLimitError extends Error {}

async function readBounded(stream: ReadableStream<Uint8Array> | null, limit: number) {
  if (!stream) return new Uint8Array(0);
  const reader = stream.getReader();
  const chunks: Uint8Array[] = [];
  let length = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      length += value.length;
      if (length > limit) {
        await reader.cancel();
        throw new SizeLimitError();
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }
  const result = new Uint8Array(length);
  let position = 0;
  for (const chunk of chunks) {
    result.set(chunk, position);
    position += chunk.length;
  }
  return result;
}

function failure(status: number, detail: string, extra?: Record<string, string>) {
  return Response.json({ detail }, { status, headers: { ...NO_STORE, ...extra } });
}

async function proxy(request: Request, route: { params: Promise<{ segments: string[] }> }) {
  if (process.env.VERCEL !== "1" || process.env.VERCEL_ENV !== "production") {
    return failure(404, "The hosted API is available on the production workspace.");
  }
  const frontend = process.env.RELAY_WEB_ORIGIN ?? "";
  const backend = process.env.RELAY_RENDER_ORIGIN ?? "";
  const key = process.env.RELAY_PROXY_KEY ?? "";
  if (!/^https:\/\/[a-z0-9-]+\.vercel\.app$/.test(frontend)
      || !/^https:\/\/[a-z0-9-]+\.onrender\.com$/.test(backend)
      || !/^[0-9a-f]{64}$/.test(key)) {
    return failure(503, "Hosted workspace configuration is incomplete.");
  }

  const url = new URL(request.url);
  if (request.headers.get("host") !== new URL(frontend).host) {
    return failure(403, "Use the canonical ContextRelay workspace.");
  }
  const ip = request.headers.get("x-forwarded-for") ?? "";
  // Vercel overwrites this header at its public ingress. Reject lists and scoped IPv6.
  if (!isIP(ip) || ip.includes("%")) return failure(403, "The visitor address could not be verified.");

  const { segments } = await route.params;
  if (segments.some((segment) => !/^[A-Za-z0-9_-]+$/.test(segment))) {
    return failure(404, "API endpoint not found.");
  }
  const write = request.method !== "GET";
  const headers = new Headers({ "X-Relay-Proxy-Key": key, "X-Relay-Client-IP": ip, Accept: "application/json" });
  const cookie = request.headers.get("cookie")?.match(/(?:^|;\s*)__Host-contextrelay=([A-Za-z0-9_-]{43})(?=;|$)/);
  if (cookie) headers.set("Cookie", SESSION_COOKIE + "=" + cookie[1]);
  let body: Uint8Array<ArrayBuffer> | undefined;
  if (write) {
    if (request.headers.get("origin") !== frontend || request.headers.get("x-relay-request") !== "1") {
      return failure(403, "Requests must originate from this workspace.");
    }
    headers.set("Origin", frontend);
    headers.set("X-Relay-Request", "1");
    try {
      body = await readBounded(request.body, REQUEST_LIMIT);
    } catch (error) {
      return error instanceof SizeLimitError
        ? failure(413, "The hosted request body is too large.")
        : failure(400, "The request body could not be read.");
    }
    if (body.length) {
      if (request.headers.get("content-type")?.split(";")[0].trim().toLowerCase() !== "application/json") {
        return failure(415, "Use a JSON request body.");
      }
      headers.set("Content-Type", "application/json");
    } else body = undefined;
  }

  const target = backend + "/api/v1/" + segments.join("/") + url.search;
  const deadline = AbortSignal.timeout(115_000);
  try {
    let result: Response;
    while (true) {
      result = await fetch(target, { method: request.method, headers, body, signal: deadline,
                                    cache: "no-store", redirect: "manual" });
      if (result.status >= 300 && result.status < 400) {
        await result.body?.cancel();
        return failure(502, "The backend returned an unexpected redirect.");
      }
      const type = result.headers.get("content-type") ?? "";
      if (result.status === 204 || /^(application\/json|text\/(markdown|plain|csv))(;|$)/.test(type)) {
        if (!RETRYABLE.has(result.status) || type.startsWith("application/json")) break;
      }
      await result.body?.cancel();
      // Render can present an HTML wake-up page. Poll only an idempotent request.
      if (write || (!RETRYABLE.has(result.status) && !type.startsWith("text/html"))) {
        return failure(503, "The free backend may be starting. Reload the workspace before retrying.", { "Retry-After": "5" });
      }
      await new Promise((resolve) => setTimeout(resolve, 3500));
    }

    const responseHeaders = new Headers(NO_STORE);
    for (const name of ["content-type", "content-disposition", "retry-after", "x-relay-session"]) {
      const value = result.headers.get(name);
      if (value) responseHeaders.set(name, value);
    }
    if (request.method === "POST" && segments.length === 1 && segments[0] === "session") {
      const session = result.headers.get("set-cookie");
      if (session?.startsWith(SESSION_COOKIE + "=")) responseHeaders.set("Set-Cookie", session);
    }
    const output = result.status === 204 ? null : await readBounded(result.body, RESPONSE_LIMIT);
    return new Response(output, { status: result.status, headers: responseHeaders });
  } catch (error) {
    return error instanceof SizeLimitError
      ? failure(413, "The hosted response is too large. Use a smaller conversation.")
      : failure(503, "The free backend is unavailable or still starting. Reload the workspace before retrying.",
                { "Retry-After": "5" });
  }
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as DELETE };
