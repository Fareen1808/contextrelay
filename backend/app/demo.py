"""Public demo storage and usage controls for a single API worker."""
import asyncio
import ipaddress
import json
import os
import secrets
import shutil
import sqlite3
from contextlib import closing
from hashlib import sha256
from threading import RLock
from time import time

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse

from .extract import QuotaStop
from .hosted import MAX_BODY_BYTES, authenticated_proxy, hosted
from .storage import Base, DATA, database

COOKIE = "__Host-contextrelay"
API = "/api/v1"
WRITE = {"POST", "PATCH", "DELETE"}
REPORTS = {"long-offline", "long-groq", "long-quality-offline", "long-quality-groq"}


def enabled():
    return hosted() or os.getenv("RELAY_MODE") == "demo"


def browser_enabled():
    return not hosted() and os.getenv("RELAY_SHARE_BROWSER", "0" if enabled() else "1").lower() in {"1", "true"}


def setting(name, default):
    return int(os.getenv("RELAY_DEMO_" + name, str(default)))


class Demo:
    def __init__(self, directory):
        self.directory = directory
        self.lock = RLock()
        self.active = {}
        self.ttl = setting("TTL_SECONDS", 3600)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, expires INTEGER NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS limits (
                       scope TEXT, window INTEGER, used INTEGER NOT NULL, PRIMARY KEY(scope, window))""")

    def connect(self):
        return sqlite3.connect(self.directory / "control.sqlite3", timeout=5)

    def acquire(self, token):
        if not token or len(token) != 43:
            return None
        key = sha256(token.encode()).hexdigest()
        with self.lock, closing(self.connect()) as db:
            if db.execute("SELECT 1 FROM sessions WHERE id = ? AND expires > ?", (key, time())).fetchone():
                directory = self.directory / key
                if directory.is_dir():
                    self.active[key] = self.active.get(key, 0) + 1
                    return directory
        return None

    def release(self, directory):
        with self.lock:
            key = directory.name
            self.active[key] -= 1
            if not self.active[key]:
                del self.active[key]

    def create(self, seed):
        token = secrets.token_urlsafe(32)
        key = sha256(token.encode()).hexdigest()
        directory = self.directory / key
        with self.lock, closing(self.connect()) as db, db:
            if db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] >= setting("MAX_SESSIONS", 200):
                return None
            directory.mkdir(mode=0o700)
            engine = database(directory)
            try:
                Base.metadata.create_all(engine)
                seed(engine)
                db.execute("INSERT INTO sessions VALUES (?, ?)", (key, int(time()) + self.ttl))
            except BaseException:
                engine.dispose()
                shutil.rmtree(directory)
                raise
            finally:
                engine.dispose()
        return token

    def sweep(self):
        with self.lock, closing(self.connect()) as db, db:
            rows = db.execute("SELECT id FROM sessions WHERE expires <= ?", (time(),)).fetchall()
            known = {key for (key,) in db.execute("SELECT id FROM sessions")}
            for (key,) in rows:
                if key not in self.active:
                    path = self.directory / key
                    if path.exists():
                        shutil.rmtree(path)
                    db.execute("DELETE FROM sessions WHERE id = ?", (key,))
            for path in self.directory.iterdir():
                if path.is_dir() and len(path.name) == 64 and path.name not in known:
                    shutil.rmtree(path)
            db.execute("DELETE FROM limits WHERE window < ?", (time() - 86400,))

    def charge(self, charges, seconds):
        window = int(time()) // seconds * seconds
        with self.lock, closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for scope, amount, limit in charges:
                row = db.execute("SELECT used FROM limits WHERE scope=? AND window=?", (scope, window)).fetchone()
                if (row[0] if row else 0) + amount > limit:
                    return False
            db.executemany("""INSERT INTO limits VALUES (?, ?, ?) ON CONFLICT(scope, window)
                              DO UPDATE SET used=used+excluded.used""",
                           [(scope, window, amount) for scope, amount, _ in charges])
        return True

    def allow(self, action, ip, directory=None):
        limits = {"session": (0, 10, 80), "generation": (8, 20, 120), "import": (12, 24, 120)}
        per_session, per_ip, global_ = limits[action]
        prefix = action.upper()
        charges = [(f"{action}:ip:{ip}", 1, setting(prefix + "_PER_IP", per_ip)),
                   (action, 1, setting(prefix + "_GLOBAL", global_))]
        if directory is not None:
            charges.append((f"{action}:session:{directory.name}", 1, setting(prefix + "_PER_SESSION", per_session)))
        return self.charge(charges, 3600)

    def reserve_provider(self, body):
        # Include tokenizer mismatch headroom and the enforced completion ceiling.
        estimate = len(json.dumps(body, ensure_ascii=False).encode()) + 512 + body["max_completion_tokens"]
        if not self.charge([("provider:requests", 1, setting("PROVIDER_REQUESTS", 60)),
                            ("provider:tokens", estimate, setting("PROVIDER_TOKENS", 120000))], 86400):
            raise QuotaStop("Public demo provider quota reached.")


async def sweep_periodically(demo):
    while True:
        await asyncio.sleep(30)
        try:
            await asyncio.to_thread(demo.sweep)
        except (OSError, sqlite3.OperationalError):
            # Retry transient filesystem errors without logging session paths.
            continue


def client_key(scope, headers):
    value = headers.get("x-relay-client-ip") if hosted() or os.getenv("RELAY_TRUST_EDGE") == "1" else None
    try:
        address = ipaddress.ip_address(value or (scope.get("client") or ("0.0.0.0",))[0])
        if address.version == 6:
            address = address.ipv4_mapped or ipaddress.ip_network((address, 64), strict=False).network_address
    except ValueError:
        address = "unknown"
    return sha256(str(address).encode()).hexdigest()


class DeploymentBoundary:
    def __init__(self, app, seed):
        self.app = app
        self.seed = seed
        self.processing = asyncio.Lock()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith(API + "/"):
            await self.app(scope, receive, send)
            return
        path, method = scope["path"], scope["method"]
        headers = Headers(scope=scope)
        public = enabled()
        production = public or os.getenv("RELAY_MODE") == "private"
        response_headers = {"Cache-Control": "private, no-store"}

        async def reject(status, detail, **extra):
            await JSONResponse({"detail": detail}, status, headers={**response_headers, **extra})(scope, receive, send)

        if hosted() and not authenticated_proxy(headers):
            await reject(403, "Use the public ContextRelay workspace.")
            return
        if production and method in WRITE:
            origin = os.getenv("RELAY_WEB_ORIGIN")
            if (not origin or headers.getlist("origin") != [origin]
                    or headers.getlist("x-relay-request") != ["1"]):
                await reject(403, "Requests must originate from this workspace.")
                return
        async def respond(message):
            if production and message["type"] == "http.response.start":
                message["headers"] = [(key, value) for key, value in message.get("headers", []) if key != b"cache-control"]
                message["headers"].append((b"cache-control", b"private, no-store"))
            await send(message)

        async def read_body():
            limit = MAX_BODY_BYTES if hosted() else 524_288 if public else 10_485_760
            payload = bytearray()
            async with asyncio.timeout(10):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return None
                    payload.extend(message.get("body", b""))
                    if len(payload) > limit:
                        await reject(413, "Request body exceeds the workspace limit.")
                        return None
                    if not message.get("more_body"):
                        return bytes(payload)

        async def dispatch():
            if production and method in WRITE:
                try:
                    payload = await read_body()
                except TimeoutError:
                    await reject(408, "Request body timed out.")
                    return
                if payload is None:
                    return
                delivered = False

                async def replay():
                    nonlocal delivered
                    if delivered:
                        return await receive()
                    delivered = True
                    return {"type": "http.request", "body": payload, "more_body": False}

                await self.app(scope, replay, respond)
            else:
                await self.app(scope, receive, respond)

        if not public:
            await dispatch()
            return
        demo = scope["app"].state.demo
        token_before = Request(scope).cookies.get(COOKIE)
        directory = demo.acquire(token_before)
        ip = client_key(scope, headers)
        try:
            if path == API + "/session" and method == "POST":
                if directory is not None:
                    await JSONResponse({"mode": "demo"}, headers=response_headers)(scope, receive, send)
                elif not demo.allow("session", ip) or not (token := await asyncio.to_thread(demo.create, self.seed)):
                    await reject(429, "Demo session capacity reached. Try again later.")
                else:
                    response = JSONResponse({"mode": "demo", "reset": bool(token_before)}, headers=response_headers)
                    response.set_cookie(COOKIE, token, max_age=demo.ttl, secure=True, httponly=True, samesite="strict")
                    await response(scope, receive, send)
                return
            if path.startswith(API + "/evaluation/"):
                parts = path.split("/")
                if method != "GET" or parts[4] not in REPORTS or parts[5:] not in ([], ["export"]):
                    await reject(403, "Public demo access is limited to measured benchmark reports.")
                    return
                await dispatch()
                return
            if directory is None:
                await reject(401, "Start a temporary demo session.", **{"X-Relay-Session": "required"})
                return
            scope.setdefault("state", {}).update(directory=directory, demo=demo)
            action = None
            if path == API + "/context/generate" or path.endswith(("/index", "/records")):
                action = "generation"
            elif method == "POST" and path.startswith(API + "/conversations/import"):
                action = "import"
            if action:
                if self.processing.locked():
                    await reject(429, "The demo is processing another request. Try again shortly.", **{"Retry-After": "5"})
                    return
                async with self.processing:
                    if not demo.allow(action, ip, directory):
                        await reject(429, "Demo request limit reached. Try again later.")
                        return
                    await dispatch()
            else:
                await dispatch()
        finally:
            if directory is not None:
                demo.release(directory)
