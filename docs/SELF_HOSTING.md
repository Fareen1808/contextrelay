# Production deployment

The Compose stack serves two HTTPS hostnames through Caddy. The public demo uses temporary browser sessions with synthetic conversations. The private hostname retains the single-operator workspace behind Caddy Basic authentication, including benchmarking and optional browser importing. Each API has its own network and volume. The shared Next.js service has no backend rewrites in the production build, receives no provider keys, and serves the same UI on both hosts. Only Caddy publishes a host port.

## Hosting and capacity

| Setup | Planning allowance | Use |
|---|---|---|
| Small Linux VM, BM25 only | 2 vCPU, 2–4 GB RAM, 15 GB SSD | Lowest cost. Set `INSTALL_NEURAL=false`, keep Chromium off, and use BM25 in the demo. |
| Linux VM with neural retrieval | 2–4 vCPU, 6–8 GB RAM, 25 GB SSD | Recommended for a portfolio demo showing hybrid retrieval. CPU inference with MiniLM and FAISS requires no GPU. |
| Neural retrieval and optional Chromium | 4 vCPU, 8 GB RAM, 30 GB SSD | Enable Chromium in the private API if you need rendered shared links. Test it on the chosen container host. |

These are planning allowances, including image builds, model caches, SQLite, indexes and container logs. Size up for simultaneous public and private neural activity or build on a larger Linux machine. A managed container platform can also host this stack if it provides separate persistent single-writer volumes, a private service network, outbound HTTPS and sufficient CPU and RAM. A single VM uses fewer paid services. An existing Linux machine is suitable for a local review behind a VPN or private network. Keep any public TLS termination and authentication at the edge. [Docker single-server deployment guide](https://docs.docker.com/compose/how-tos/production/)

Point both DNS names to the host. Allow inbound TCP 80 and 443 for Caddy and restrict SSH to trusted addresses. Leave 3000, 8000 and the Caddy admin port 2019 unpublished. The host needs outbound DNS and HTTPS for ACME, image pulls, package installation and configured provider/model hosts. The APIs use outbound HTTPS for the tokenizer asset, Hugging Face model weights, Groq or Gemini (if configured), and public ChatGPT shares. Restrict access to private networks and instance metadata in the host's egress controls. The supplied IP limit trusts the direct peer seen by Caddy. With a CDN or load balancer, configure Caddy's trusted proxies and test which source address is used before enabling demo traffic. [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https) · [Caddy reverse proxy headers](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy)

## Start the stack

Run from the repository root on a Linux host with Docker Engine and the Compose v2 plugin. Use distinct hostnames. Generate the private password hash interactively and paste it into the single quotes in the environment file. Keep the environment file outside the checkout. Production FastAPI ignores the development `.env` file.

```sh
umask 077
mkdir -p "$HOME/.config/contextrelay"
cp deploy/production.env.example "$HOME/.config/contextrelay/production.env"
chmod 600 "$HOME/.config/contextrelay/production.env"
docker run --rm -it caddy:2.10-alpine caddy hash-password
${EDITOR:-vi} "$HOME/.config/contextrelay/production.env"

relay_compose() {
  docker compose --env-file "$HOME/.config/contextrelay/production.env" -f deploy/compose.production.yml "$@"
}
relay_compose config --quiet
relay_compose run --rm --no-deps caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
relay_compose up --build -d
relay_compose ps
```

Use `relay_compose logs --tail=80 caddy demo-api private-api web` to check service startup. Avoid printing a resolved Compose configuration with secrets. Keeping a Groq key blank yields local extraction. When enabling live Groq, use a separate, quota-limited key for the public demo and configure the model on its backend. Synthesis defaults off in the private workspace and is unavailable in the public demo. Enable private Playwright with `RELAY_PRIVATE_SHARE_BROWSER=true` and rebuild. Public Playwright defaults off and requires `RELAY_DEMO_SHARE_BROWSER=true` plus a rebuild to enable. Keep its existing destination and browser resource restrictions in place. [Caddy Basic authentication](https://caddyserver.com/docs/caddyfile/directives/basic_auth)

Warm the tokenizer and neural assets by opening each workspace and generating from a synthetic conversation with Hybrid selected. First-use download latency depends on network and host capacity. If running without neural packages, leave BM25 selected. Named volumes keep model downloads across restarts. APIs run as UID/GID 10001. To migrate an existing private workspace, stop its writer, make an encrypted backup, and restore its database and any private indexes or benchmark checkpoints into the **private-data** volume with ownership 10001:10001. Keep private backups out of the demo volume. Demo data is disposable and should be excluded from backups and disk snapshots where practical.

## Demo limits and data handling

- Temporary sessions expire one hour after creation. An expired cookie cannot read or modify its data. Cleanup checks every 30 seconds and removes the session database, extraction cache, exports and FAISS indexes after any in-flight request releases its lease. A restart sweeps expired sessions. A browser with a valid cookie can resume its session after restart if the volume survives.
- Default hourly limits are eight generation/index/records requests per session, 20 per IP and 120 globally. Imports and new session allocation have separate limits. Each demo conversation is limited to 150 messages and 60,000 characters, with an 8,000-token export ceiling. Demo processing permits one expensive request at a time and returns HTTP 429 when busy. Store and launch exactly one demo API worker for a given volume.
- The deployment sets default UTC-day ceilings of 60 Groq attempts and 120,000 conservatively reserved tokens. Retries count, cache hits do not, and exhausted quotas produce a disclosed offline fallback. Token reservations use serialized request bytes with framing headroom plus the enforced maximum completion size. Actual provider-reported use appears in generation diagnostics when available. Keep a provider-side quota as the authoritative billing boundary.
- Public visitors can view and download measured synthetic benchmark reports. New evaluations, private reports and private conversations are unavailable from the demo. External extraction requires explicit consent, and the demo prompts users to avoid uploading sensitive content. A shared conversation may be visible to anyone with its link. Service access logging is disabled for conversation routes. Provider keys stay in backend environment variables, and the demo registry stores hashed session tokens and rate-limit buckets without transcript text.

## Production smoke test

1. Visit each hostname externally and check its valid certificate and HTTP-to-HTTPS redirect. Verify externally that ports 3000, 8000 and 2019 are inaccessible.
2. On the private hostname, verify both the landing page and `/api/v1/conversations` return 401 without valid credentials. Sign in, generate from a private synthetic upload and confirm existing private capabilities work.
3. Open the demo in two independent browser profiles. Confirm both start with two synthetic conversations. In the first browser, import a unique harmless transcript and generate a package. Confirm the second browser cannot retrieve its IDs through conversation detail, records, package sources or export.
4. Check that the demo cookie is host-only, Secure, HttpOnly and SameSite=Strict. Submit a demo POST without its same-origin headers and expect 403. Confirm the demo benchmark page can load measured reports and that generating a new evaluation through the API returns 403.
5. Generate in Offline mode and verify the export. If Groq is configured, make one consented live request with synthetic text and inspect the executed provider and token usage. In a test configuration with a zero provider quota, verify that the same flow discloses offline fallback. Try Hybrid after warming the model.
6. Verify that a metadata-only share cannot launch a browser on the demo by default. If private browser import is enabled, import an accessible synthetic public share in the private workspace. Confirm the provider key and transcript text are absent from service logs and frontend assets.
7. On a test instance, set a shorter `RELAY_DEMO_TTL_SECONDS`, verify that expired IDs become inaccessible, and inspect the demo volume after the cleanup interval. Verify HTTP 429 by lowering `RELAY_DEMO_GENERATION_PER_SESSION` and exceeding it. Restore normal limits before launch.

The production configuration is a single-host deployment. Keep private backups encrypted and test recovery, monitor volume capacity and provider quotas, and rebuild with reviewed dependency updates. Public launch is complete after the external checks pass on the actual host.
