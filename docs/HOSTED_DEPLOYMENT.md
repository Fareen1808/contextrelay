# Free portfolio hosting on Render and Vercel

Use one **Render Free** web service for FastAPI and one **Vercel Hobby** project for Next.js. Use their included `onrender.com` and `vercel.app` names and managed HTTPS. This profile serves the temporary public demo. For the authenticated private workspace, persistent data, or full benchmarking, use the existing [Docker Compose deployment](PUBLIC_DEPLOYMENT.md). Render documents Free Docker hosting without a card. Vercel Hobby is for personal, non-commercial use. Skip payment, upgrades, storage add-ons and domain purchases. No paid embedding API is used. [Render Free Docker hosting](https://render.com/hosting/docker) · [Vercel Hobby](https://vercel.com/docs/plans/hobby)

## 1. Create the Vercel project

1. Sign in at [vercel.com](https://vercel.com/) with GitHub. Use a **Hobby** personal account.
2. Select **Add New → Project**, import the ContextRelay GitHub repository, and select **Next.js** as the framework. Set **Root Directory** to `frontend` and leave the install command and output directory at their defaults. Use the repository's `main` branch for Production.
3. Click **Deploy** to reserve the free project hostname. The site can build before the API is connected. In **Project → Settings → Domains**, copy the main `*.vercel.app` production domain. Use this alias everywhere below. Git-branch preview URLs cannot proxy backend requests.
4. In **Project → Settings → Environment Variables**, enable **Automatically expose System Environment Variables** so the proxy can distinguish production deployments from previews. The checked-in `frontend/vercel.json` enables Fluid compute for the cold-start window. [Vercel system variables](https://vercel.com/docs/environment-variables/system-environment-variables) · [Fluid compute](https://vercel.com/docs/fluid-compute)

Generate a proxy key locally and store it in a password manager. Use the same 64-character lower-case hex value on Render and Vercel. This key authenticates the server-to-server proxy. It is separate from your Groq key.

```sh
openssl rand -hex 32
```

## 2. Create the Render backend

1. Sign in at [dashboard.render.com](https://dashboard.render.com/) with GitHub. Select **New → Blueprint** and connect the same repository and the `main` branch. Use the root `render.yaml`. The Blueprint creates one service, `contextrelay-demo`, with **Docker** runtime, root build context, `backend/Dockerfile.render` the Virginia region, and the **Free** instance type. If you create a Web Service manually instead, use the same values, set **Health Check Path** to `/health`, and copy the non-secret defaults from `render.yaml`.
2. For `RELAY_WEB_ORIGIN`, enter `https://YOUR-PROJECT.vercel.app` with no trailing slash. For `RELAY_PROXY_KEY`, enter the generated key.
3. For live extraction, create an API key in [Groq Console](https://console.groq.com/keys) while your organization is on **Free**. Set `RELAY_GROQ_KEY` and `RELAY_GROQ_MODEL` **only in Render → Environment**. The profile was verified with `openai/gpt-oss-120b`. Check the Console's Limits page for models available on your account. For an offline-only launch, leave both settings unset. Do not use a `NEXT_PUBLIC_` variable for secrets. [Groq free-tier limits](https://console.groq.com/docs/rate-limits)
4. Apply the Blueprint and wait for the service to become **Live**. Copy its assigned `https://YOUR-SERVICE.onrender.com` address. Check the instance still says **Free**. Do not add a disk, database, worker, or paid plan. [Render Blueprints](https://render.com/docs/blueprint-spec) · [Render Docker deployment](https://render.com/docs/docker)

## 3. Connect and redeploy Vercel

In **Vercel → ContextRelay → Settings → Environment Variables**, add these values to **Production** only. Mark the proxy key sensitive.

| Variable | Value |
|---|---|
| `RELAY_WEB_ORIGIN` | `https://YOUR-PROJECT.vercel.app` |
| `RELAY_RENDER_ORIGIN` | `https://YOUR-SERVICE.onrender.com` |
| `RELAY_PROXY_KEY` | Same proxy key as Render |

In **Deployments**, open the production deployment menu and select **Redeploy**. Open the canonical `vercel.app` address. There is no browser call to Render. The Node.js route proxies only API paths, requires matching origins on writes, and forwards a minimal header allowlist. Render checks the proxy key and the Vercel-supplied visitor address before executing the API. `/health` is a public status-only probe. Both sides use HTTPS; credentials and session responses avoid caching. [Vercel ingress headers](https://vercel.com/docs/headers/request-headers)

## What the free profile changes

- Render can sleep after 15 idle minutes and may take about a minute to wake. The proxy waits on safe reads when Render displays its startup page. It never blindly retries a write. For a timeout, reload and check whether the request completed before retrying. Download packages you want to keep.
- Free storage is ephemeral. Sleeps, restarts and redeploys delete session SQLite files, extraction caches, packages and indexes. Signed-in private workspaces should use the Compose deployment. Temporary demo sessions are isolated, expire after one hour during an instance lifetime, and are automatically cleaned up. A stale cookie starts a new session with the synthetic conversations.
- The existing session, IP and global rate limits apply while the instance is alive. The Blueprint reserves at most 30 Groq requests and 100,000 estimated tokens per UTC day **per instance lifetime**. A Render reset clears the local counters, so Groq Free's provider-side limits remain the ceiling across restarts. Live requests require explicit consent and may fall back offline when quota, timeout, or model errors occur. Diagnostics show the executed provider and retrieval strategy.
- The hosted profile keeps live Groq and offline extraction, temporal conflict resolution, source evidence and verification, context compression and downloads. It serves the original measured benchmark reports but disables benchmark execution, Playwright, optional LLM synthesis, cross-encoder reranking and Gemini. HTTPX can still import a supported public share if its initial response includes transcript data. For metadata-only shares use paste or file import.
- The service accepts up to 24,000 UTF-8 bytes per conversation, up to 150 messages and up to 8,000 output tokens. It runs one expensive operation at a time and limits sliding windows to half-chunk overlap. Provider requests have a 25-second per-generation attempt window. These limits keep workloads small on the free instance. Vercel also has payload, compute and usage limits. The profile uses no external embedding or database service. [Render free limitations](https://render.com/docs/free) · [Vercel Function limits](https://vercel.com/docs/functions/limitations)

## Optional quantized hybrid retrieval

The default backend image uses BM25. To enable the tested neural option, in **Render → ContextRelay service → Environment**, add `INSTALL_ONNX=true` and `RELAY_RENDER_EMBEDDINGS=onnx`. Choose **Save, rebuild, and deploy** so the Docker build includes the ONNX Runtime CPU wheel, Rust tokenizer, FAISS CPU wheel and checksummed MiniLM assets. Then select **Hybrid** or **Vector** in generation settings. Quantization and small batches keep working memory down. The runtime reads the baked-in model and tokenizer without installing PyTorch or calling an embedding API. The original benchmark reports still describe the original evaluation configurations. [Upstream MiniLM assets](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/e9a7bebe3474e74e8193da1a05abb5b5291dcb6a)

If neural generation is too slow or its runtime is unavailable, use **BM25**. Generation diagnostics report automatic BM25 fallback when the neural runtime cannot load or run. To switch the service back, set `RELAY_RENDER_EMBEDDINGS=bm25` and `INSTALL_ONNX=false` and rebuild again. Redeploying clears temporary sessions under either setting.

## Verify your deployment

1. Open the Vercel production alias in two independent browser profiles. Both should see two synthetic examples. Import a harmless transcript in the first and confirm it does not appear in the second. Generate a package, inspect a source quote, and download Markdown.
2. Check that visiting the Render hostname under `/api/v1/conversations` returns HTTP 403 even with a forged client-IP header. The same path through Vercel without a session returns 401. Check `/health` directly on Render for a status-only response. If Render is asleep, wait for startup and retry the checks.
3. In **Benchmark Lab**, load the measured offline report. Check that benchmark execution is unavailable. Select **Groq API** under generation settings, approve external processing for a synthetic conversation, and inspect the executed provider and token usage. Confirm that quota fallback is labeled if it occurs.
4. Under **Generation settings**, compare BM25 with Hybrid if enabled. Check the retrieval diagnostics. On the Render service's **Metrics** tab, inspect memory after multiple near-limit generations. Switch back to BM25 if the service approaches the limit or runs too slowly on the Free CPU.
5. Return after a Render sleep or redeploy and confirm stale session IDs are unavailable and the two examples can be loaded in a fresh session. Check that the app's two service dashboards still show their free plans.

## Reproduce the memory gate

The local Linux amd64 images ran under Docker cgroup v2 with 512 MiB hard memory, zero swap and one CPU. The host used Rosetta on an ARM Mac. CPU timings describe that test host.

| Retrieval | Cgroup peak | Cold + cached generation | OOM kills |
|---|---:|---:|---:|
| BM25 | 159.0 MiB | 3.43 s | 0 |
| Quantized MiniLM ONNX + FAISS hybrid | 255.8 MiB | 11.73 s | 0 |

The peak includes file cache during the test. Both passed with a near-limit conversation, concurrent API reads and three generations, including a quota-fallback run. Render latency and memory remain to be checked after deployment.

From the repository root on Docker with cgroup v2, run the harness against each image. It verifies the enforced 512 MiB limit, zero swap, cold and cached generation on a near-limit transcript, concurrent reads, export, session isolation and Groq quota fallback using disposable synthetic data. It reads the cgroup peak and fails above 85% of the memory limit. Use a native Linux amd64 host if available. [Docker resource limits](https://docs.docker.com/engine/containers/resource_constraints/)

```sh
bash deploy/render/check-memory.sh bm25 linux/amd64
bash deploy/render/check-memory.sh hybrid linux/amd64
```
