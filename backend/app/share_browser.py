"""Optional Chromium document fetch pinned to the validated public destination."""

import base64
import os
import shutil

import anyio


async def browser_page(url, host, address, max_bytes):
    try:
        from playwright.async_api import Error, async_playwright
    except ImportError:
        raise RuntimeError("Install the optional browser requirements to read rendered shares.") from None

    executable = os.getenv("RELAY_CHROMIUM_PATH") or shutil.which("chromium")
    system_chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    if not executable and os.path.isfile(system_chrome):
        executable = system_chrome
    ip = f"[{address}]" if address.version == 6 else str(address)
    with anyio.fail_after(20):
        async with async_playwright() as playwright:
            try:
                browser = await playwright.chromium.launch(
                    executable_path=executable, timeout=8000,
                    args=[f"--host-resolver-rules=MAP {host} {ip}, MAP * ~NOTFOUND",
                          "--no-proxy-server", "--disable-background-networking"],
                )
            except Error:
                raise RuntimeError("Could not launch Chromium for shared-link import.") from None
            try:
                context = await browser.new_context(java_script_enabled=False, service_workers="block",
                                                    accept_downloads=False)
                page = await context.new_page()
                session = await context.new_cdp_session(page)
                errors = []
                body_received = False

                async def intercept(event):
                    nonlocal body_received
                    request_id = event["requestId"]
                    try:
                        if (event["request"]["url"] != url or event["request"]["method"] != "GET"
                            or event.get("redirectedRequestId") or event.get("resourceType") != "Document"):
                            await session.send("Fetch.failRequest", {"requestId": request_id, "errorReason": "BlockedByClient"})
                            return
                        if "responseStatusCode" not in event:
                            await session.send("Fetch.continueRequest", {"requestId": request_id})
                            return
                        status = event["responseStatusCode"]
                        if status != 200:
                            raise RuntimeError("The public share did not return an accessible transcript page.")
                        headers = {item["name"].lower(): item["value"] for item in event.get("responseHeaders", [])}
                        if headers.get("content-type", "").split(";", 1)[0].strip() not in {"text/html", "application/xhtml+xml"}:
                            raise RuntimeError("The browser received an unsupported share format.")
                        stream = (await session.send("Fetch.takeResponseBodyAsStream", {"requestId": request_id}))["stream"]
                        data = bytearray()
                        try:
                            while True:
                                part = await session.send("IO.read", {"handle": stream, "size": 65536})
                                text = part.get("data", "")
                                chunk = base64.b64decode(text) if part.get("base64Encoded") else text.encode()
                                if len(data) + len(chunk) > max_bytes:
                                    raise RuntimeError("The rendered conversation page is too large.")
                                data.extend(chunk)
                                if part["eof"]:
                                    break
                        finally:
                            await session.send("IO.close", {"handle": stream})
                        body_received = True
                        await session.send("Fetch.fulfillRequest", {
                            "requestId": request_id, "responseCode": 200,
                            "responseHeaders": [{"name": "Content-Type", "value": "text/html; charset=utf-8"},
                                                {"name": "Content-Security-Policy", "value": "default-src 'none'"}],
                            "body": base64.b64encode(data).decode("ascii"),
                        })
                    except (RuntimeError, Error) as error:
                        errors.append(str(error) if type(error) is RuntimeError else "The browser could not read the share response.")
                        try:
                            await session.send("Fetch.failRequest", {"requestId": request_id, "errorReason": "BlockedByClient"})
                        except Error:
                            pass

                session.on("Fetch.requestPaused", intercept)
                await session.send("Fetch.enable", {"patterns": [
                    {"urlPattern": "*", "requestStage": "Request"},
                    {"urlPattern": "*", "requestStage": "Response"},
                ]})
                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=12000)
                except Error:
                    raise RuntimeError(errors[0] if errors else "The browser could not open the public share.") from None
                if not body_received:
                    raise RuntimeError("The browser did not receive a share document.")
                # Wait for a transcript marker within the document deadline. Incomplete
                # or streaming markup is subsequently flagged by reconciliation.
                try:
                    await page.locator(
                        "ol[data-conversation-transcript] li[data-message-role]:not([data-conversation-recovery]), "
                        "script#octane-conversation-transcript"
                    ).first.wait_for(state="attached", timeout=1200)
                except Error:
                    pass
                html = await page.content()
                if len(html.encode()) > max_bytes:
                    raise RuntimeError("The rendered conversation page is too large.")
                return html
            finally:
                with anyio.CancelScope(shield=True):
                    await browser.close()
