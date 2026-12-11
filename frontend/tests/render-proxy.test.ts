import { test } from "node:test";
import assert from "node:assert/strict";
import { GET, POST } from "../app/api/v1/[...segments]/route.ts";

const front = "https://demo.vercel.app";
const backend = "https://test.onrender.com";
const key = "a".repeat(64);
const token = "c".repeat(43);

test("hosted proxy uses only trusted IP, restricted headers, and a fixed upstream", async (t) => {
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
