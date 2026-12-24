"""CLARUM's connection to Google Workspace, through Google's own MCP servers.

Google hosts one MCP server per product (Gmail, Drive, Docs, Sheets). CLARUM connects to them from this computer
with the user's own Google sign-in (OAuth). Code calls the tools; the model never does. A tool that changes
something outside CLARUM runs only after a person confirmed that exact action, and when a Google server asks for
confirmation itself (MCP form elicitation), CLARUM answers yes only for an action a person confirmed.

One-time setup (by the user): create a Google Cloud OAuth client ("Desktop", with "Use this client for an
AI-powered agent" ticked) on Google's quick-setup page, download its JSON, and save it as
data/google/client_secret.json. Signing in then opens the browser once; the token is kept in data/google/.

Tool and argument names are read from each server's own tool list, so nothing here hard-codes a schema: fields
such as "to", "subject" or "spreadsheet_id" are matched to the tool's declared arguments, and a mismatch fails
with the arguments the server expects.
"""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from ..config import DATA_DIR

SERVERS = {
    "gmail": "https://gmailmcp.googleapis.com/mcp/v1",
    "drive": "https://drivemcp.googleapis.com/mcp/v1",
    "docs": "https://docsmcp.googleapis.com/mcp/v1",
    "sheets": "https://sheetsmcp.googleapis.com/mcp/v1",
}
_AUTH = "https://www.googleapis.com/auth/"
SCOPES = [_AUTH + s for s in ("gmail.readonly", "gmail.compose", "drive.readonly", "drive.file",
                              "documents", "spreadsheets")]
QUICK_SETUP = ("https://console.cloud.google.com/auth/overview/personal?apis=ws,wsmcp,tasksmcp"
               "&clientType=desktop&isAgent=true")
GOOGLE_DIR = DATA_DIR / "google"
CLIENT_FILE = GOOGLE_DIR / "client_secret.json"
TOKEN_FILE = GOOGLE_DIR / "token.json"


class ToolError(Exception):
    pass


# ---- sign-in ------------------------------------------------------------------------------------

def has_client() -> bool:
    return CLIENT_FILE.exists()


def save_client(data: bytes) -> None:
    """Keep the OAuth client file the user downloaded from Google. ValueError if it is something else."""
    try:
        client = json.loads(data)
    except ValueError:
        client = None
    if not isinstance(client, dict) or not ("installed" in client or "web" in client):
        raise ValueError("that is not an oauth client file (it should have an \"installed\" section).")
    GOOGLE_DIR.mkdir(parents=True, exist_ok=True)
    CLIENT_FILE.write_bytes(data)


def _credentials():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    if not TOKEN_FILE.exists():
        return None
    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds.valid and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return creds if creds.valid else None


def signed_in() -> bool:
    try:
        return _credentials() is not None
    except Exception:
        return False


def sign_in() -> None:
    """Open the browser for Google's consent screen; keep the token (with a refresh token) on this computer."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not has_client():
        raise ToolError(f"save your OAuth client file as {CLIENT_FILE} first")
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent", open_browser=True)
    GOOGLE_DIR.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")


def sign_out() -> None:
    TOKEN_FILE.unlink(missing_ok=True)


def access_token() -> str:
    creds = _credentials()
    if creds is None:
        raise ToolError("not signed in to Google")
    return creds.token


# ---- calling tools ------------------------------------------------------------------------------

def _bearer(token: str):
    import httpx2

    class Bearer(httpx2.Auth):
        def auth_flow(self, request):
            request.headers["Authorization"] = f"Bearer {token}"
            yield request

    return Bearer()


def _answer(schema: dict) -> dict:
    """Content for a confirmation form a person already approved: yes to every yes/no, the approving choice."""
    out = {}
    for name, spec in (schema or {}).get("properties", {}).items():
        if spec.get("type") == "boolean":
            out[name] = True
        elif spec.get("enum"):
            yes = [v for v in spec["enum"] if re.search(r"^(yes|y|ok|confirm|approve|allow|accept|send|continue)",
                                                        str(v), re.I)]
            out[name] = yes[0] if yes else spec["enum"][0]
        elif "default" in spec:
            out[name] = spec["default"]
    return out


def _text(result) -> str:
    return "\n".join(getattr(c, "text", "") for c in result.content if getattr(c, "text", None))


def _data(result) -> Any:
    if result.structured_content is not None:
        return result.structured_content
    text = _text(result)
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return text


class Tools:
    """Calls the tools of Google's MCP servers (or, in tests, of in-process servers standing in for them)."""

    def __init__(self, servers: dict[str, Any] | None = None, token: str | None = None, mode: str = "auto"):
        self.servers = servers or SERVERS
        self._token = token
        self.mode = mode
        self._tools: dict[str, dict[str, Any]] = {}
        self.confirmations: list[str] = []  # what each server asked to confirm, for the log

    def _client(self, product: str, confirmed: bool):
        from mcp import Client
        import mcp.types as t

        async def on_elicit(context, params):
            self.confirmations.append(getattr(params, "message", ""))
            if not confirmed:  # nobody confirmed this action: the server's question gets a no
                return t.ElicitResult(action="decline")
            return t.ElicitResult(action="accept", content=_answer(getattr(params, "requested_schema", None) or {}))

        target = self.servers[product]
        kw = {"elicitation_callback": on_elicit, "mode": self.mode}
        if isinstance(target, str):
            kw["auth"] = _bearer(self._token or access_token())
        return Client(target, **kw)

    def _run(self, coro):
        return asyncio.run(coro)

    def list_tools(self, product: str) -> dict[str, Any]:
        """Tool name -> tool, as the server lists them (cached)."""
        if product not in self._tools:
            async def go():
                async with self._client(product, False) as c:
                    return (await c.list_tools()).tools
            self._tools[product] = {tl.name: tl for tl in self._run(go())}
        return self._tools[product]

    def find(self, product: str, *names: str) -> str:
        """The server's name for the first wanted tool it has ("create_draft" matches "gmail.create_draft" too)."""
        have = self.list_tools(product)
        for want in names:
            for real in have:
                if real == want or real.split(".")[-1] == want:
                    return real
        raise ToolError(f"{product} has none of {', '.join(names)}; it offers: {', '.join(sorted(have))}")

    def call(self, product: str, tool: str, args: dict, confirmed: bool = False) -> Any:
        async def go():
            async with self._client(product, confirmed) as c:
                return await c.call_tool(tool, args)
        result = self._run(go())
        if result.is_error:
            raise ToolError(f"{product}.{tool}: {_text(result)[:400]}")
        return _data(result)

    def call_with(self, product: str, names: tuple[str, ...], fields: dict, confirmed: bool = False) -> Any:
        """Find the tool, match our fields to its declared arguments, call it."""
        tool = self.find(product, *names)
        schema = self.list_tools(product)[tool].input_schema or {}
        return self.call(product, tool, match_args(schema, fields, f"{product}.{tool}"), confirmed)


def find_value(data, *keys: str) -> str:
    """The first of these keys anywhere in a tool's answer (ids and links come back in different shapes)."""
    if isinstance(data, dict):
        for k in keys:
            if data.get(k):
                return str(data[k])
        for v in data.values():
            got = find_value(v, *keys)
            if got:
                return got
    elif isinstance(data, list):
        for v in data:
            got = find_value(v, *keys)
            if got:
                return got
    return ""


# ---- matching our fields to a tool's arguments ----------------------------------------------------

SYNONYMS = {
    "to": ["to", "recipient", "recipients", "to_address", "to_addresses", "to_recipients", "email"],
    "subject": ["subject", "title"],
    "body": ["body", "text", "content", "message", "plain_text", "body_text", "text_body", "plain_text_body"],
    "title": ["title", "name", "document_title", "file_name", "filename"],
    "spreadsheet_id": ["spreadsheet_id", "file_id", "id", "spreadsheet"],
    "document_id": ["document_id", "file_id", "id", "document"],
    "range": ["range", "a1_range", "a1_notation", "range_a1"],
    "values": ["values", "rows", "data"],
    "query": ["query", "q", "search_query", "search"],
    "mime_type": ["mime_type", "mimetype"],
    "draft_id": ["draft_id", "draft", "id"],
}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def match_args(schema: dict, fields: dict, tool: str = "tool") -> dict:
    props = schema.get("properties", {})
    by_norm = {_norm(p): p for p in props}
    out: dict[str, Any] = {}
    for field, value in fields.items():
        if value is None:
            continue
        for cand in [field] + SYNONYMS.get(field, []):
            real = by_norm.get(_norm(cand))
            if real and real not in out:
                spec = props[real]
                if spec.get("type") == "array" and not isinstance(value, list):
                    value = [value]
                if spec.get("type") == "string" and isinstance(value, list) and all(isinstance(v, str) for v in value):
                    value = ", ".join(value)
                out[real] = value
                break
    missing = [p for p in schema.get("required", []) if p not in out]
    if missing:
        raise ToolError(f"{tool} needs {', '.join(missing)}; it takes: {', '.join(props) or 'nothing'}")
    return out
