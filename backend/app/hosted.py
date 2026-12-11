"""Controls specific to the ephemeral Render demo."""
import os
import re
from hmac import compare_digest
from ipaddress import ip_address

PROXY_KEY = re.compile(r"[0-9a-f]{64}")
MAX_TRANSCRIPT_BYTES = 24_000
MAX_BODY_BYTES = 128 * 1024


def hosted():
    return os.getenv("RELAY_PROFILE") == "render"


def proxy_configured():
    return bool(PROXY_KEY.fullmatch(os.getenv("RELAY_PROXY_KEY", "")))


def authenticated_proxy(headers):
    expected = os.getenv("RELAY_PROXY_KEY", "")
    supplied = headers.getlist("x-relay-proxy-key")
    clients = headers.getlist("x-relay-client-ip")
    if (not PROXY_KEY.fullmatch(expected) or len(supplied) != 1 or not PROXY_KEY.fullmatch(supplied[0])
            or not compare_digest(expected, supplied[0]) or len(clients) != 1):
        return False
    try:
        ip_address(clients[0])
    except ValueError:
        return False
    return "%" not in clients[0]


def onnx_enabled():
    return hosted() and os.getenv("RELAY_RENDER_EMBEDDINGS", "bm25") == "onnx"
