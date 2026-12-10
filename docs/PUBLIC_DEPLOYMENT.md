# Secure hosted deployment

ContextRelay is a **single-user workspace**. Use an authenticated reverse proxy for one operator or a trusted team sharing the same data. Separate users require separate installations or an explicit tenant and authorization design.

Run the existing Compose services on their loopback-only bindings. Run Caddy 2.10 or newer on the host with the supplied Caddyfile. Configure `RELAY_PUBLIC_HOST` to a hostname you own and point it at the host. Set `RELAY_PUBLIC_USER` and `RELAY_PUBLIC_PASSWORD_HASH` in Caddy's private service environment. Generate a password hash interactively with `caddy hash-password`. Restrict public firewall ingress to TCP 80 and 443. Keep FastAPI's port 8000 and Next.js's port 3000 off the public interface.

Validate the configuration with `caddy validate --config deploy/Caddyfile --adapter caddyfile`. Before granting access, use an incognito session to verify that the landing page and `/api/v1/conversations` both require credentials, that TLS succeeds, and that ports 3000 and 8000 cannot be reached remotely. Use encrypted backups and restrict access to the database volume. It stores conversation text, successful extraction caches and benchmark checkpoints.

Keep provider keys in the backend's private environment. Keep browser import disabled unless needed and use restricted outbound access for the provider and share-fetch endpoints. For shared public hosting, use upstream rate limits and a provider-specific quota or dedicated API project. Limit operator concurrency because benchmark execution is synchronous. Prefer the resumable CLI for long live runs.

This repository supplies the proxy configuration and setup instructions. Public DNS, certificates, network exposure, and the host deployment are verified by the operator on the actual host.

See the Caddy documentation for the authentication and body-size directives. [Basic authentication](https://caddyserver.com/docs/caddyfile/directives/basic_auth) · [Request body limits](https://caddyserver.com/docs/caddyfile/directives/request_body)

## Release freeze

Use the reviewed release commit and the verified browser-import configuration. Leave optional LLM synthesis disabled by default and keep benchmark execution behind the operator boundary. Confirm the authentication and TLS checks above on the actual host before exposing the service.
