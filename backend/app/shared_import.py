"""Fetch and decode anonymous ChatGPT shares without executing page scripts."""

import ipaddress
import json
import re
import socket
from functools import lru_cache
from html.parser import HTMLParser
from time import perf_counter

import anyio
import httpx

from bs4 import BeautifulSoup

from .demo import browser_enabled
from .hosted import hosted
from .ingest import parse_conversation
from .share_browser import browser_page
from .share_transcript import Transcript, parse_octane

HOST = "chatgpt.com"
SHARE = re.compile(r"https://chatgpt\.com/share/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})/?", re.I | re.ASCII)
MAX_BYTES = 8_000_000
MAX_TEXT = 2_000_000
ENQUEUE = re.compile(r"(?:window\.)?__reactRouterContext\.streamController\.enqueue\(")
JSON = json.JSONDecoder()
BLOCKS = {"p", "div", "li", "blockquote", "section", "h1", "h2", "h3", "h4", "br"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


class ShareError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def share_id(url):
    match = SHARE.fullmatch(url.strip())
    if not match:
        raise ShareError(422, "Enter a public https://chatgpt.com/share/ link with its full share ID.")
    return match[1].lower()


def public_addresses(results):
    addresses = set()
    for _, _, _, _, address in results:
        ip = ipaddress.ip_address(address[0])
        if isinstance(ip, ipaddress.IPv6Address):
            ip = ip.ipv4_mapped or ip
        transition = isinstance(ip, ipaddress.IPv6Address) and (ip.sixtofour is not None or ip.teredo is not None)
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or transition:
            raise ShareError(502, "ChatGPT resolved to an unavailable network destination.")
        addresses.add(ip)
    if not addresses:
        raise ShareError(502, "Could not resolve the ChatGPT share host.")
    return sorted(addresses, key=lambda ip: (ip.version, ip))


async def fetch_page(key):
    # Pin the connection to a verified address and retain the original hostname for TLS and HTTP.
    try:
        with anyio.fail_after(15):
            records = await anyio.getaddrinfo(HOST, 443, type=socket.SOCK_STREAM)
            addresses = public_addresses(records)
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(5, connect=3)) as client:
                for ip in addresses[:4]:
                    address = f"[{ip}]" if ip.version == 6 else str(ip)
                    try:
                        async with client.stream(
                            "GET", f"https://{address}/share/{key}",
                            headers={"Host": HOST, "Accept": "text/html,application/json", "Accept-Encoding": "identity"},
                            extensions={"sni_hostname": HOST},
                        ) as response:
                            return await read_page(response)
                    except (httpx.ConnectError, httpx.ConnectTimeout):
                        continue
                raise ShareError(502, "Could not connect to the public ChatGPT share.")
    except (TimeoutError, httpx.TimeoutException):
        raise ShareError(504, "ChatGPT took too long to respond.") from None
    except (OSError, httpx.HTTPError):
        raise ShareError(502, "Could not fetch the public ChatGPT share.") from None


async def read_page(response):
    status = response.status_code
    if 300 <= status < 400 or status in {401, 403, 404, 410}:
        raise ShareError(404, "This share is unavailable. It may have expired, been deleted, or require sign-in.")
    if status == 429:
        raise ShareError(429, "ChatGPT is rate limiting requests. Try again later.")
    if status != 200:
        raise ShareError(502, "ChatGPT could not serve this share.")
    mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if mime not in {"text/html", "application/json", "application/xhtml+xml"}:
        raise ShareError(422, "ChatGPT returned an unsupported page format.")
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise ShareError(422, "ChatGPT returned an unsupported response encoding.")
    limit = 2_000_000 if hosted() else MAX_BYTES
    length = response.headers.get("content-length", "")
    if length.isdecimal() and (len(length) > 10 or int(length) > limit):
        raise ShareError(413, "The shared conversation page is too large.")
    data = bytearray()
    async for chunk in response.aiter_raw():
        if len(data) + len(chunk) > limit:
            raise ShareError(413, "The shared conversation page is too large.")
        data.extend(chunk)
    return data.decode("utf-8", errors="replace")


class ShareHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.title = ""
        self.scripts = []
        self.script = None
        self.message = None
        self.messages = []
        self.code_depth = 0

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if tag not in VOID:
            self.stack.append(tag)
        if tag == "meta" and attrs.get("property") == "og:title":
            self.title = attrs.get("content") or self.title
        if tag == "script":
            self.script = []
        role = attrs.get("data-message-author-role")
        if role in {"user", "assistant"} and self.message is None and tag not in VOID:
            self.message = (len(self.stack), role, [])
        if self.message:
            if tag == "pre":
                self.code_depth += 1
                self.message[2].append("\n```\n")
            elif tag in BLOCKS and not self.code_depth:
                self.message[2].append("\n")

    def handle_endtag(self, tag):
        if tag not in self.stack:
            return
        while self.stack:
            current = self.stack.pop()
            if current == "script" and self.script is not None:
                self.scripts.append("".join(self.script))
                self.script = None
            if self.message:
                depth, role, parts = self.message
                if current == "pre" and self.code_depth:
                    self.code_depth -= 1
                    parts.append("\n```\n")
                elif current in BLOCKS and not self.code_depth:
                    parts.append("\n")
                if len(self.stack) < depth:
                    content = "".join(parts).strip()
                    if content:
                        self.messages.append({"role": role, "content": content})
                    self.message = None
                    self.code_depth = 0
            if current == tag:
                break

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)
        elif self.message and not any(tag in {"style", "button", "svg"} for tag in self.stack):
            self.message[2].append(data)
        elif self.stack and self.stack[-1] == "title" and not self.title:
            self.title = data


def decode_table(table):
    """Decode React Router's flattened references as data. Ignore executable and tagged values."""
    active = set()
    remaining = len(table) * 3

    @lru_cache(maxsize=len(table))
    def ref(index):
        nonlocal remaining
        if type(index) is not int or not 0 <= index < len(table) or index in active or len(active) >= 100:
            return None
        remaining -= 1
        if remaining < 0:
            raise ValueError("Share data has too many references")
        active.add(index)
        try:
            value = table[index]
            if isinstance(value, dict):
                result = {}
                for key, child in value.items():
                    raw_key = ref(int(key[1:])) if re.fullmatch(r"_[0-9]{1,8}", key) else key
                    if isinstance(raw_key, str):
                        result[raw_key] = ref(child)
                return result
            if isinstance(value, list):
                return [ref(child) for child in value] if not value or type(value[0]) is int else None
            return value
        finally:
            active.remove(index)

    return ref(0)


def payloads(page, scripts):
    for raw in (page, *scripts):
        raw = raw.lstrip()
        if raw.startswith(("{", "[")):
            try:
                yield json.loads(raw)
            except (ValueError, RecursionError):
                pass
    fragments = []
    for script in scripts:
        for match in ENQUEUE.finditer(script):
            try:
                value, _ = JSON.raw_decode(script[match.end():].lstrip())
                if isinstance(value, str):
                    fragments.append(value)
            except (ValueError, RecursionError):
                continue
    if fragments:
        try:
            table, _ = JSON.raw_decode("".join(fragments).lstrip())
            if isinstance(table, list):
                yield decode_table(table)
        except (ValueError, RecursionError):
            pass


def conversation_objects(root):
    pending = [root]
    seen = set()
    while pending:
        item = pending.pop()
        if not isinstance(item, (dict, list)) or id(item) in seen:
            continue
        seen.add(id(item))
        if isinstance(item, dict):
            if any(key in item for key in ("linear_conversation", "mapping", "messages")):
                yield item
            pending.extend(reversed(list(item.values())))
        else:
            pending.extend(reversed(item))


def normalize(item):
    linear = item.get("linear_conversation")
    if isinstance(linear, list) and linear:
        rows = [node.get("message", node) for node in linear if isinstance(node, dict)]
        item = {"messages": [row for row in rows if isinstance(row, dict)]}
    elif isinstance(item.get("mapping"), dict):
        # A shared snapshot exposes only the visible path. Avoid selecting a different branch later.
        if not item.get("current_node"):
            raise ValueError("Share has no selected path")
    messages, _, _ = parse_conversation(item)
    messages = [message for message in messages if message.role in {"user", "assistant"}]
    if not messages:
        raise ValueError("Share contains no visible messages")
    if sum(len(message.content) for message in messages) > MAX_TEXT:
        raise ShareError(413, "The shared conversation contains too much text.")
    return [message.model_copy(update={"order": i, "platform": "chatgpt"}) for i, message in enumerate(messages)]


def extract_share_page(page):
    if "octane-conversation-transcript" in page or "data-conversation-transcript" in page:
        octane = parse_octane(BeautifulSoup(page, "html.parser"))
        if octane is not None:
            if not octane.messages:
                raise ShareError(422, "The transcript is present but has no readable messages yet.")
            if sum(len(message.content) for message in octane.messages) > MAX_TEXT:
                raise ShareError(413, "The shared conversation contains too much text.")
            return octane
    html = ShareHTML()
    html.feed(page)
    html.close()
    for payload in payloads(page, html.scripts):
        for item in conversation_objects(payload):
            try:
                messages = normalize(item)
            except ShareError:
                raise
            except (ValueError, TypeError, RecursionError, OverflowError):
                continue
            title = item.get("title")
            return Transcript((title if isinstance(title, str) and title.strip() else html.title or "Shared ChatGPT conversation")[:160], messages, "json")
    if html.messages:
        return Transcript((html.title or "Shared ChatGPT conversation")[:160], normalize({"messages": html.messages}), "dom")
    raise ShareError(422, "No conversation could be read from this share. Check that it opens without signing in, or paste the conversation instead.")


def parse_share_page(page):
    transcript = extract_share_page(page)
    return transcript.title, transcript.messages


async def fetch_rendered(key):
    try:
        with anyio.fail_after(20):
            records = await anyio.getaddrinfo(HOST, 443, type=socket.SOCK_STREAM)
            address = public_addresses(records)[0]
            return await browser_page(f"https://{HOST}/share/{key}", HOST, address, MAX_BYTES)
    except TimeoutError:
        raise ShareError(504, "The browser timed out while reading the public share.") from None
    except (OSError, RuntimeError) as error:
        message = str(error) if type(error) is RuntimeError else "The browser could not reach the public share."
        raise ShareError(422, message) from None


def fetch_share(key):
    start = perf_counter()
    method = "httpx"
    fallback_reason = None
    diagnostics = {"fetch_method": method, "parse_method": None, "message_count": 0,
                   "user_count": 0, "assistant_count": 0, "completeness": "unverified",
                   "warnings": [], "failure_reason": None}
    try:
        page = anyio.run(fetch_page, key)
        try:
            transcript = extract_share_page(page)
        except ShareError as error:
            if error.status != 422 or "<html" not in page.lower():
                raise
            if not browser_enabled():
                raise ShareError(422, "The HTTP response contained no readable transcript and browser import is disabled.") from None
            if re.search(r"""(?:id=["']challenge-form["']|cf-turnstile|g-recaptcha)""", page, re.I):
                raise ShareError(404, "The share requires a browser verification or sign-in.") from None
            method = "playwright"
            fallback_reason = (
                "HTTPX received a metadata-only share preview."
                if "og:" in page else "The HTTPX response contained no readable transcript."
            )
            transcript = extract_share_page(anyio.run(fetch_rendered, key))
    except ShareError as error:
        diagnostics.update(fetch_method=method, failure_reason=str(error), fallback_reason=fallback_reason,
                           latency_ms=round((perf_counter() - start) * 1000, 2))
        error.diagnostics = diagnostics
        raise
    messages = transcript.messages
    diagnostics.update(
        fetch_method=method, parse_method=transcript.parser, message_count=len(messages),
        user_count=sum(message.role == "user" for message in messages),
        assistant_count=sum(message.role == "assistant" for message in messages),
        completeness="warning" if transcript.warnings else "complete" if transcript.parser == "json+dom" else "unverified",
        warnings=transcript.warnings, fallback_reason=fallback_reason,
        latency_ms=round((perf_counter() - start) * 1000, 2),
    )
    if diagnostics["completeness"] == "unverified":
        diagnostics["warnings"] = ["The transcript could not be cross-checked against a second representation."]
    return transcript.title, messages, diagnostics
