export class ApiError extends Error {
  readonly detail: unknown;

  constructor(message: string, detail: unknown) {
    super(message);
    this.detail = detail;
  }
}

let openingSession: Promise<boolean> | undefined;

async function request(path: string, init?: RequestInit): Promise<Response> {
  const headers = new Headers(init?.headers);
  if (init?.body) headers.set("Content-Type", "application/json");
  if (init?.method && init.method !== "GET") headers.set("X-Relay-Request", "1");
  const send = () => fetch("/api/v1" + path, { ...init, headers, cache: "no-store" });
  const response = await send();
  if (response.status !== 401 || response.headers.get("X-Relay-Session") !== "required") return response;
  openingSession ??= fetch("/api/v1/session", {
    method: "POST", body: "{}", headers: { "Content-Type": "application/json", "X-Relay-Request": "1" }, cache: "no-store",
  })
    .then(async (session) => {
      const result = await session.json().catch(() => null);
      if (!session.ok) throw new ApiError(result?.detail ?? "Could not start a demo session.", null);
      return result?.reset === true;
    })
    .finally(() => { openingSession = undefined; });
  const reset = await openingSession;
  if (reset && init?.method && init.method !== "GET") {
    throw new ApiError("The temporary session expired or the backend restarted. Reload the workspace before retrying.", null);
  }
  const retried = await send();
  if (reset && retried.status === 404) {
    throw new ApiError("The temporary session expired or the backend restarted. Reload the workspace to start again.", null);
  }
  return retried;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    const message = typeof detail === "string" ? detail : Array.isArray(detail) ?
      detail.map((item) => item.msg).join(". ") : typeof detail?.message === "string" ? detail.message :
      "Request failed (" + response.status + "). Check that the backend is running.";
    throw new ApiError(message, detail);
  }
  return response.status === 204 ? undefined as T : response.json();
}

export const body = (value: unknown, method = "POST"): RequestInit => ({ method, body: JSON.stringify(value) });

export async function download(path: string, name: string) {
  const response = await request(path);
  if (!response.ok) throw new Error((await response.json().catch(() => null))?.detail ?? "Download failed");
  const url = URL.createObjectURL(await response.blob());
  const anchor = Object.assign(document.createElement("a"), { href: url, download: name });
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
