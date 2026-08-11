#!/usr/bin/env python3
"""notes_summarizer_plugin.py — Executa stdio tool for the Mini Notes app.

The bundle invokes it via ``anna.tools.invoke({ tool_id, method: "summarize",
args: { notes, max_words } })``. It then asks the HOST to sample an LLM
(``sampling/createMessage`` reverse RPC) to produce the summary. The Executa
never holds an LLM key and never fabricates text locally.

Chain:
    iframe ── anna.tools.invoke ──▶ this Executa ── sampling/createMessage ──▶ host LLM
    summary ◀──────────────────────◀──────────────────────────────────────────┘

Protocol contract:
    * JSON-RPC 2.0 over stdio (one request per line on stdin).
    * stdout carries ONLY JSON-RPC frames; all logs go to stderr.
    * responses are flushed immediately; the process loops on stdin until EOF.
    * methods: initialize / describe / invoke / health / shutdown.
"""

from __future__ import annotations

import asyncio
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Fallback for direct execution / PyInstaller builds: locate the vendored SDK
# when it is not pip-installed. No-op when installed normally.
try:
    import executa_sdk  # noqa: F401
except ModuleNotFoundError:
    _SDK_PATH = Path(__file__).resolve().parents[2] / "vendor" / "executa-sdk"
    if _SDK_PATH.is_dir():
        sys.path.insert(0, str(_SDK_PATH))

from executa_sdk import PROTOCOL_VERSION_V2, SamplingClient, SamplingError  # noqa: E402

# ─── Manifest ────────────────────────────────────────────────────────
# `name` is the tool_id (server-minted identity). It must match executa.json
# "tool_id", pyproject [project].name / [project.scripts] key, the manifest.json
# `required_executas` handle mapping, and the bundle's dev-fallback constant.

TOOL_ID = "tool-test-notes-summarizer-12345678"

MANIFEST = {
    "name": TOOL_ID,
    "display_name": "Notes Summarizer",
    "version": "0.1.0",
    "description": (
        "Summarizes the Mini Notes app's notes by asking the host to sample an "
        "LLM (sampling/createMessage). The host owns model selection, billing "
        "and quota; the Executa needs no API key."
    ),
    "author": "Mini Notes",
    # Required for v2 reverse sampling. Without it the host refuses
    # sampling/createMessage with -32008 (NOT_NEGOTIATED).
    "host_capabilities": ["llm.sample"],
    "tools": [
        {
            "name": "summarize",
            "description": (
                "Produce a concise summary of the supplied notes. The model is "
                "selected and billed by the host; the Executa relays a single "
                "sampling/createMessage reverse-RPC."
            ),
            # Executa protocol uses `parameters: [{name, type, ...}]`, NOT
            # MCP-style `input_schema`.
            "parameters": [
                {
                    "name": "notes",
                    "type": "array",
                    "items_type": "string",
                    "description": "Note texts to summarize, in display order.",
                    "required": True,
                },
                {
                    "name": "max_words",
                    "type": "integer",
                    "description": "Approximate max words in the summary.",
                    "required": False,
                    "default": 80,
                },
            ],
        },
    ],
    "runtime": {"type": "uv", "min_version": "0.1.0"},
}

# ─── stdio plumbing ──────────────────────────────────────────────────

_stdout_lock = threading.Lock()


def _write_frame(msg: dict) -> None:
    payload = json.dumps(msg, ensure_ascii=False)
    with _stdout_lock:
        sys.stdout.write(payload + "\n")
        sys.stdout.flush()


sampling = SamplingClient(write_frame=_write_frame)

# ─── Tool implementation ─────────────────────────────────────────────


def _extract_text(result: dict) -> str:
    content = result.get("content") or {}
    if isinstance(content, dict) and content.get("type") == "text":
        return content.get("text", "")
    return ""


async def _summarize(
    notes: Any,
    max_words: int = 80,
    *,
    invoke_id: str,
) -> dict:
    """Ask the host LLM to summarize ``notes`` via sampling/createMessage."""
    if not notes:
        return {"summary": "", "note": "empty notes"}
    if isinstance(notes, str):
        notes = [notes]
    lines = [str(n).strip() for n in notes if str(n).strip()]
    if not lines:
        return {"summary": "", "note": "empty notes"}

    max_words = max(20, min(400, int(max_words)))
    # ~4 chars/token rough estimate, +slack.
    max_tokens = max(64, min(1024, max_words * 5))
    body = "\n".join(f"- {line}" for line in lines)

    t0 = time.perf_counter()
    result = await sampling.create_message(
        messages=[
            {
                "role": "user",
                "content": {
                    "type": "text",
                    "text": (
                        f"Summarize the following notes in at most {max_words} words. "
                        "Return only the summary, no preamble.\n\n---\n" + body
                    ),
                },
            }
        ],
        max_tokens=max_tokens,
        system_prompt="You are a concise editorial assistant.",
        # Correlate the sampling call with the invoking tool call for audit.
        metadata={"executa_invoke_id": invoke_id, "tool": "summarize"},
        timeout=60.0,
    )

    return {
        "summary": _extract_text(result),
        "model": result.get("model"),
        "usage": result.get("usage"),
        "stopReason": result.get("stopReason"),
        # Plugin-measured wall time of the sampling round-trip only.
        "elapsed_ms": round((time.perf_counter() - t0) * 1000),
    }


# ─── JSON-RPC dispatch ───────────────────────────────────────────────


def _make_response(req_id, *, result=None, error=None) -> dict:
    out = {"jsonrpc": "2.0", "id": req_id}
    if error is not None:
        out["error"] = error
    else:
        out["result"] = result
    return out


def _handle_initialize(req_id, params: dict) -> dict:
    proto = (params or {}).get("protocolVersion") or "1.1"
    if proto != PROTOCOL_VERSION_V2:
        sampling.disable(
            f"host did not negotiate v2 (offered protocolVersion={proto!r}); "
            "sampling/createMessage requires Executa protocol 2.0"
        )
    return _make_response(
        req_id,
        result={
            "protocolVersion": proto if proto in ("1.1", "2.0") else "2.0",
            "serverInfo": {"name": MANIFEST["display_name"], "version": MANIFEST["version"]},
            # Advertise that we WILL use reverse sampling (MCP-style).
            "client_capabilities": {"sampling": {}} if proto == PROTOCOL_VERSION_V2 else {},
            "capabilities": {},
        },
    )


def _handle_describe(req_id) -> dict:
    return _make_response(req_id, result=MANIFEST)


def _handle_health(req_id) -> dict:
    return _make_response(
        req_id,
        result={
            "status": "healthy",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "version": MANIFEST["version"],
        },
    )


_loop = asyncio.new_event_loop()
_loop_thread = threading.Thread(target=_loop.run_forever, daemon=True)
_loop_thread.start()


def _handle_invoke(req_id, params: dict) -> dict:
    tool = params.get("tool")
    args = params.get("arguments") or {}
    invoke_id = params.get("invoke_id") or ""

    if tool == "summarize":
        coro = _summarize(invoke_id=invoke_id, **args)
    else:
        return _make_response(
            req_id,
            error={"code": -32601, "message": f"Unknown tool: {tool}"},
        )

    fut = asyncio.run_coroutine_threadsafe(coro, _loop)
    try:
        data = fut.result(timeout=120.0)
    except SamplingError as e:
        return _make_response(
            req_id,
            error={"code": e.code, "message": e.message, "data": e.data},
        )
    except (TypeError, ValueError) as e:
        return _make_response(
            req_id,
            error={"code": -32602, "message": f"Invalid params: {e}"},
        )
    except Exception as e:  # noqa: BLE001
        detail = str(e) or e.__class__.__name__
        return _make_response(
            req_id,
            error={"code": -32603, "message": f"Tool execution failed: {detail}"},
        )
    return _make_response(req_id, result={"success": True, "tool": tool, "data": data})


def _handle_message(line: str) -> None:
    try:
        msg = json.loads(line)
    except json.JSONDecodeError:
        _write_frame(_make_response(None, error={"code": -32700, "message": "Parse error"}))
        return

    # Reverse-RPC reply from the host → resolve a pending sampling future.
    if "method" not in msg:
        if not sampling.dispatch_response(msg):
            print(f"⚠️  unmatched response id={msg.get('id')!r}", file=sys.stderr)
        return

    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    if method == "initialize":
        resp = _handle_initialize(req_id, params)
    elif method == "describe":
        resp = _handle_describe(req_id)
    elif method == "invoke":
        resp = _handle_invoke(req_id, params)
    elif method == "health":
        resp = _handle_health(req_id)
    elif method == "shutdown":
        resp = _make_response(req_id, result={"ok": True})
    else:
        resp = _make_response(req_id, error={"code": -32601, "message": f"Method not found: {method}"})

    if req_id is not None:
        _write_frame(resp)


def main() -> None:
    print(f"🔌 {TOOL_ID} plugin started", file=sys.stderr)
    # Invokes may run concurrently; each blocks on a reverse RPC. Offload to a
    # small pool so the stdin reader stays responsive to new invokes AND
    # incoming sampling responses on the same channel.
    pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="invoke")
    try:
        for raw in sys.stdin:
            line = raw.strip()
            if not line:
                continue
            pool.submit(_handle_message, line)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
        _loop.call_soon_threadsafe(_loop.stop)


if __name__ == "__main__":
    main()
