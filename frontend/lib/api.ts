export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch("/api/v1" + path, {
    ...init,
    headers: init?.body ? { "Content-Type": "application/json", ...init.headers } : init?.headers,
    cache: "no-store",
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    throw new Error(typeof detail === "string" ? detail : Array.isArray(detail) ?
      detail.map((item) => item.msg).join(". ") : "Request failed (" + response.status + "). Check that the backend is running.");
  }
  return response.status === 204 ? undefined as T : response.json();
}

export const body = (value: unknown, method = "POST"): RequestInit => ({ method, body: JSON.stringify(value) });

export async function download(path: string, name: string) {
  const response = await fetch("/api/v1" + path);
  if (!response.ok) throw new Error((await response.json().catch(() => null))?.detail ?? "Download failed");
  const url = URL.createObjectURL(await response.blob());
  const anchor = Object.assign(document.createElement("a"), { href: url, download: name });
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
