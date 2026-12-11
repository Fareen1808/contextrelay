import { test, type TestContext } from "node:test";
import assert from "node:assert/strict";
import { DELETE, GET, POST } from "../app/api/v1/[...segments]/route.ts";

import { api } from "../lib/api.ts";

const front = "https://demo.vercel.app";
const backend = "https://test.onrender.com";
const key = "a".repeat(64);
const token = "c".repeat(43);

function configureProxy(t: TestContext) {
  const settings = {
    VERCEL: "1", VERCEL_ENV: "production", RELAY_WEB_ORIGIN: front,
    RELAY_RENDER_ORIGIN: backend, RELAY_PROXY_KEY: key,
  };
  const original = Object.fromEntries(Object.keys(settings).map((name) => [name, process.env[name]]));
  Object.assign(process.env, settings);
  t.after(() => {
    for (const [name, value] of Object.entries(original)) {
      if (value === undefined) delete process.env[name];
      else process.env[name] = value;
    }
  });
}

test("hosted proxy uses only trusted IP, restricted headers, and a fixed upstream", async (t) => {
  configureProxy(t);
  const host = "demo.vercel.app";
  const request = new Request(front + "/api/v1/session", {
    method: "POST",
    headers: {
      host, origin: front, "x-forwarded-for": "192.0.2.10",
      "x-relay-client-ip": "192.0.2.99", "x-relay-proxy-key": "forged",
      authorization: "untrusted", "x-relay-request": "1",
      cookie: "other=private; __Host-contextrelay=" + token,
    },
  });
  const route = { params: Promise.resolve({ segments: ["session"] }) };
  const upstream = t.mock.method(globalThis, "fetch", async (target: string, init: RequestInit) => {
    assert.equal(target, backend + "/api/v1/session");
    assert.equal(init.redirect, "manual");
    const headers = new Headers(init.headers);
    assert.equal(headers.get("x-relay-proxy-key"), key);
    assert.equal(headers.get("x-relay-client-ip"), "192.0.2.10");
    assert.equal(headers.get("authorization"), null);
    assert.equal(headers.get("cookie"), "__Host-contextrelay=" + token);
    return Response.json({ mode: "demo" }, { headers: {
      "Set-Cookie": "__Host-contextrelay=" + token + "; Secure; HttpOnly; SameSite=Strict; Path=/",
      "x-relay-proxy-key": key,
    } });
  });
  const response = await POST(request, route);
  assert.equal(response.status, 200);
  assert.ok(response.headers.get("set-cookie")?.includes("HttpOnly"));
  assert.equal(response.headers.get("x-relay-proxy-key"), null);
  const crossOrigin = new Request(request, { headers: { ...Object.fromEntries(request.headers), origin: "https://other.example" } });
  assert.equal((await POST(crossOrigin, route)).status, 403);
  assert.equal((await GET(new Request(front, { headers: request.headers }),
    { params: Promise.resolve({ segments: ["..", "health"] }) })).status, 404);
  assert.equal(upstream.mock.callCount(), 1);

  upstream.mock.mockImplementation(async () => new Response(null, {
    status: 302, headers: { Location: "https://other.example" },
  }));
  assert.equal((await GET(new Request(front, { headers: request.headers }), route)).status, 502);

  upstream.mock.mockImplementation(async () => new Response("<h1>Starting service</h1>", {
    status: 503, headers: { "content-type": "text/html" },
  }));
  const sleeping = await POST(request, route);
  assert.equal(sleeping.status, 503);
  assert.match((await sleeping.json()).detail, /starting/);
  assert.equal(upstream.mock.callCount(), 3);  // No redirect or mutation retry.
});


test("session bootstrap sends JSON and retries the original request", async (t) => {
  const requests: string[] = [];
  t.mock.method(globalThis, "fetch", async (path: string, init: RequestInit) => {
    requests.push(path);
    if (path === "/api/v1/session") {
      assert.equal(init.method, "POST");
      assert.deepEqual(JSON.parse(String(init.body)), {});
      const headers = new Headers(init.headers);
      assert.equal(headers.get("content-type"), "application/json");
      assert.equal(headers.get("x-relay-request"), "1");
      return Response.json({ mode: "demo" });
    }
    assert.equal(path, "/api/v1/conversations");
    if (requests.length === 1) {
      return Response.json({}, { status: 401, headers: { "X-Relay-Session": "required" } });
    }
    return Response.json([{ title: "Atlas release dashboard" }, { title: "Trailhead reservation API" }]);
  });

  assert.equal((await api<unknown[]>("/conversations")).length, 2);
  assert.deepEqual(requests, ["/api/v1/conversations", "/api/v1/session", "/api/v1/conversations"]);
});

test("write validation checks actual stream bytes and preserves bodyless DELETE", async (t) => {
  configureProxy(t);
  const route = (segments: string[]) => ({ params: Promise.resolve({ segments }) });
  const headers = {
    host: "demo.vercel.app", origin: front, "x-forwarded-for": "192.0.2.10", "x-relay-request": "1",
  };
  const request = (method: string, body: BodyInit | null, contentType?: string) => new Request(front, {
    method, body, duplex: "half",
    headers: { ...headers, ...(contentType ? { "content-type": contentType } : {}) },
  } as RequestInit);
  const empty = new ReadableStream({ start(controller) { controller.close(); } });
  const session = request("POST", empty);
  assert.notEqual(session.body, null);
  const upstream = t.mock.method(globalThis, "fetch", async (_target: string, init: RequestInit) => {
    assert.equal(init.body, undefined);
    assert.equal(new Headers(init.headers).has("content-type"), false);
    return init.method === "DELETE" ? new Response(null, { status: 204 }) : Response.json({ mode: "demo" });
  });
  assert.equal((await POST(session, route(["session"]))).status, 200);
  assert.equal((await DELETE(request("DELETE", null), route(["conversations", "id"]))).status, 204);

  for (const contentType of [undefined, "text/plain", "application/jsonp"]) {
    const payload = new TextEncoder().encode("{}");
    assert.equal((await POST(request("POST", payload, contentType), route(["session"]))).status, 415);
  }
  const oversized = new Uint8Array(128 * 1024 + 1);
  assert.equal((await POST(request("POST", oversized, "application/json"), route(["session"]))).status, 413);
  assert.equal(upstream.mock.callCount(), 2);
});
