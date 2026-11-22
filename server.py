from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from gradio_client import Client

load_dotenv()

APP_NAME = "RIVA Bridge"
HOST = os.getenv("RIVA_HOST", "127.0.0.1")
PORT = int(os.getenv("RIVA_PORT", "8000"))
API_KEY = os.getenv("RIVA_API_KEY", "").strip()
GRADIO_URL = os.getenv("GRADIO_URL", "").strip().rstrip("/")
GRADIO_USERNAME = os.getenv("GRADIO_USERNAME", "").strip()
GRADIO_PASSWORD = os.getenv("GRADIO_PASSWORD", "")
GRADIO_API_NAME = os.getenv("GRADIO_API_NAME", "/frontend_chat")
RIVA_CONVERSATION_ID = os.getenv("RIVA_CONVERSATION_ID", "vscode-riva")

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "").strip()
URL_CACHE_SECONDS = int(os.getenv("SUPABASE_URL_CACHE_SECONDS", "25"))

_client: Optional[Client] = None
_client_url: Optional[str] = None
_last_url_check = 0.0
_cached_url = ""
_session = requests.Session()
_FOOTER_RE = re.compile(r"\n+---\n+Model:\s*[^\n]+$", re.IGNORECASE)
_FILEPATH_HINT_RE = re.compile(
    r"(?:^|[\s`'\"(/\\])([A-Za-z0-9_./\\-]+\.(?:py|html|css|js|jsx|ts|tsx|php|sql|json|yaml|yml|md|sh|bat|cpp|c|h|java|go|rs))\b"
)
_IGNORE_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".next", "dist", "build", ".idea", ".vscode"}

_LANG_DEFAULT_FILES = {
    "html": "index.html",
    "css": "styles.css",
    "js": "script.js",
    "javascript": "script.js",
    "ts": "index.ts",
    "typescript": "index.ts",
    "py": "main.py",
    "python": "main.py",
}


def _strip_footer(text: str) -> str:
    return _FOOTER_RE.sub("", text or "")


def _infer_target_filepath(messages: list[dict[str, Any]]) -> str:
    """Only infer a fallback path when the user explicitly references a single file in the latest message."""
    for msg in reversed(messages):
        if str(msg.get("role")) != "user":
            continue
        text = _text_content(msg.get("content", ""))
        # Ignore Continue's injected active-file context blocks when checking user intent
        cleaned = re.sub(r"```[\s\S]*?```", "", text)
        matches = _FILEPATH_HINT_RE.findall(cleaned)
        unique_matches = list(dict.fromkeys(m.replace("\\", "/") for m in matches))
        if len(unique_matches) == 1:
            return unique_matches[0]
        return ""
    return ""


def _inject_filepath_into_fences(text: str, fallback_path: str) -> str:
    """Resolve each code block's target filepath independently from context or language."""
    if "```" not in text:
        return text

    lines = text.splitlines(keepends=True)
    in_fence = False
    recent_header_path = ""

    for i, line in enumerate(lines):
        stripped = line.strip()
        if not in_fence:
            # Check markdown headings/labels right before a code block, e.g. "### CSS (styles.css)" or "**`script.js`**"
            found = _FILEPATH_HINT_RE.findall(stripped)
            if found:
                recent_header_path = found[-1].replace("\\", "/")

            m = re.match(r"^(\s*```)([a-zA-Z0-9_+-]*)([ \t]*)(.*)$", line)
            if m:
                in_fence = True
                prefix, lang, _ws, rest = m.groups()
                rest_clean = rest.strip()
                if not rest_clean:
                    lang_lower = lang.lower()
                    default_for_lang = _LANG_DEFAULT_FILES.get(lang_lower, "")
                    chosen_path = (
                        recent_header_path
                        or (
                            fallback_path
                            if fallback_path
                            and (not default_for_lang or fallback_path.endswith(Path(default_for_lang).suffix))
                            else ""
                        )
                        or default_for_lang
                    )
                    if chosen_path:
                        ending = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
                        lines[i] = f"{prefix}{lang} {chosen_path}{ending}"
                recent_header_path = ""
        else:
            if stripped.startswith("```"):
                in_fence = False

    return "".join(lines)


def _scan_local_workspace(root: str = ".", max_files: int = 120) -> str:
    base = Path(root).resolve()
    files: list[str] = []
    for cur, dirs, filenames in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in _IGNORE_DIRS and not d.startswith("."))
        for fname in sorted(filenames):
            if fname.startswith(".") and fname not in {".env.example", ".gitignore"}:
                continue
            rel = (Path(cur) / fname).relative_to(base).as_posix()
            files.append(rel)
            if len(files) >= max_files:
                break
        if len(files) >= max_files:
            break
    if not files:
        return f"Workspace `{base}` is currently empty."
    listing = "\n".join(f"- `{f}`" for f in files)
    return f"### Workspace Map (`{base.name}` — {len(files)} files)\n\n{listing}"


def _discover_gradio_url(force: bool = False) -> str:
    global _last_url_check, _cached_url
    now = time.time()

    if not (SUPABASE_URL and SUPABASE_ANON_KEY):
        if GRADIO_URL:
            return GRADIO_URL
        raise RuntimeError("Set SUPABASE_URL + SUPABASE_ANON_KEY (or GRADIO_URL) in .env")

    if not force and _cached_url and now - _last_url_check < max(5, URL_CACHE_SECONDS):
        return _cached_url
    _last_url_check = now

    resp = _session.get(
        f"{SUPABASE_URL}/rest/v1/app_state",
        params={"select": "current_url,status,desired_state", "id": "eq.riva-core", "limit": "1"},
        headers={"apikey": SUPABASE_ANON_KEY, "Authorization": f"Bearer {SUPABASE_ANON_KEY}"},
        timeout=6,
    )
    resp.raise_for_status()
    rows = resp.json()
    if not rows:
        raise RuntimeError("No riva-core row found in Supabase app_state.")
    row = rows[0]
    url = str(row.get("current_url") or "").strip().rstrip("/")
    if row.get("status") != "online" or row.get("desired_state") == "offline":
        raise RuntimeError(f"Kaggle runtime not online yet (status={row.get('status')}).")
    if not url.startswith("https://"):
        raise RuntimeError(f"Invalid current_url in Supabase: {url!r}")
    _cached_url = url
    return url


def _get_client() -> Client:
    global _client, _client_url
    url = _discover_gradio_url()
    if _client is None or _client_url != url:
        auth = (GRADIO_USERNAME, GRADIO_PASSWORD) if GRADIO_USERNAME else None
        _client = Client(url, auth=auth, verbose=False)
        _client_url = url
    return _client


async def _background_url_refresher():
    """Keeps Gradio URL and Client warm in the background so requests have zero discovery delay."""
    while True:
        try:
            await asyncio.to_thread(_get_client)
        except Exception:
            pass
        await asyncio.sleep(max(10, URL_CACHE_SECONDS))


def _check_api_key(authorization: Optional[str]) -> None:
    if not API_KEY:
        raise HTTPException(status_code=503, detail="RIVA_API_KEY is not configured on the local bridge.")
    if authorization != f"Bearer {API_KEY}":
        raise HTTPException(status_code=401, detail="Invalid API key.")


def _text_content(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(p for p in parts if p)
    return str(value or "")


def _extract_text(item: Any) -> str:
    if isinstance(item, (list, tuple)):
        item = item[-1] if item else ""
    if isinstance(item, dict):
        return _strip_footer(str(item.get("text") or item.get("response") or ""))
    return _strip_footer(str(item or ""))


def _expand_slash_skill(user_text: str, target_path: str) -> tuple[str, Optional[str]]:
    """Expand built-in RIVA slash skills (/review, /fix, /test, /explain, /optimize)."""
    stripped = user_text.strip()
    lower = stripped.lower()

    if lower.startswith("/review"):
        body = stripped[7:].strip()
        return (
            "SKILL: SENIOR CODE REVIEW\n"
            "Audit the provided code for bugs, security vulnerabilities, race conditions, and edge cases. "
            "List findings by severity, then provide the complete corrected file with filepath in the code fence.\n\n"
            + body,
            "Coder",
        )
    if lower.startswith("/fix"):
        body = stripped[4:].strip()
        return (
            "SKILL: ROOT-CAUSE BUG FIX\n"
            "Identify the exact bug, explain the root cause in 2 bullets, and output the complete fixed file "
            f"with `{target_path or 'filepath'}` in the opening code fence.\n\n"
            + body,
            "Coder",
        )
    if lower.startswith("/test"):
        body = stripped[5:].strip()
        return (
            "SKILL: AUTOMATED UNIT TEST SUITE\n"
            "Write a comprehensive, runnable unit test file covering normal paths, boundary values, and error cases. "
            "Include the test filepath in the opening code fence.\n\n"
            + body,
            "Coder",
        )
    if lower.startswith("/optimize"):
        body = stripped[9:].strip()
        return (
            "SKILL: PERFORMANCE & COMPLEXITY OPTIMIZATION\n"
            "Optimize time and space complexity, state the before/after Big-O complexity, and output the complete "
            f"optimized file with `{target_path or 'filepath'}` in the opening code fence.\n\n"
            + body,
            "Coder",
        )
    return user_text, None


def _build_prompt(messages: list[dict[str, Any]]) -> tuple[str, Optional[str]]:
    target_path = _infer_target_filepath(messages)
    fence_hint = f" (e.g. ```html {target_path})" if target_path else " (e.g. ```html index.html or ```css styles.css)"
    sys_parts = [
        "IMPORTANT: User is inside VS Code Continue. NEVER queue a background ZIP/project job. "
        f"EVERY fenced code block MUST include its exact target relative file path in its opening fence header{fence_hint}. "
        "When generating multiple files, give each file its own distinct relative filepath in its code fence header. "
        "Output complete, runnable code with zero placeholders or truncation. "
        "When editing existing code, preserve all surrounding logic and imports."
    ]
    history_parts, latest_user = [], ""
    for msg in messages:
        role = str(msg.get("role", ""))
        text = _text_content(msg.get("content", "")).strip()
        if not text:
            continue
        if role in {"system", "developer"}:
            sys_parts.append(text[:1800])
        elif role == "user":
            if latest_user:
                history_parts.append(f"User: {latest_user[:1500]}")
            latest_user = text
        elif role == "assistant":
            history_parts.append(f"Assistant: {text[:1500]}")
    if not latest_user:
        raise HTTPException(status_code=400, detail="No user message supplied.")

    latest_user, forced_mode = _expand_slash_skill(latest_user, target_path)
    blocks = ["Instructions:\n" + "\n\n".join(sys_parts)]
    if history_parts:
        blocks.append("Recent context:\n" + "\n\n".join(history_parts[-4:]))
    blocks.append("User request:\n" + latest_user)
    return "\n\n".join(blocks), forced_mode


def _agent_task_and_transcript(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, str]]]:
    calls: dict[str, str] = {}
    trace: list[dict[str, str]] = []
    history: list[str] = []
    latest_user = ""

    for msg in messages:
        role = str(msg.get("role", ""))
        text = _text_content(msg.get("content", "")).strip()
        if role == "user" and text:
            if latest_user:
                history.append(f"Previous User: {latest_user[:1500]}")
            latest_user = text
        elif role == "assistant":
            if text:
                history.append(f"Previous Assistant:\n{text[:2500]}")
            for call in msg.get("tool_calls") or []:
                cid = str(call.get("id") or "")
                fn = call.get("function") or {}
                calls[cid] = f"{fn.get('name', 'tool')} {fn.get('arguments', '{}')}"
        elif role in {"tool", "function"}:
            cid = str(msg.get("tool_call_id") or msg.get("name") or "")
            tool_label = calls.get(cid, str(msg.get("name") or "IDE tool"))
            trace.append({"action": tool_label, "result": (text or "Tool executed successfully.")[:6500]})

    if not latest_user:
        latest_user = "Continue executing the previous user instruction based on the latest tool results."

    # Loop guard: warn model if the last two tool calls were identical
    if len(trace) >= 2 and trace[-1]["action"] == trace[-2]["action"]:
        trace.append({
            "action": "loop_guard",
            "result": "You already ran that exact action twice. Do NOT repeat it; write/edit the file or return action='final'.",
        })

    task = ("\n\n".join(history[-3:]) + f"\n\nCurrent Request: {latest_user}") if history else latest_user
    return task, trace[-10:]


def _available_tools(body: dict[str, Any]) -> dict[str, list[str]]:
    tools_map: dict[str, list[str]] = {}
    for item in body.get("tools") or []:
        fn = item.get("function") if isinstance(item, dict) else None
        if isinstance(fn, dict) and fn.get("name"):
            props = list(((fn.get("parameters") or {}).get("properties") or {}).keys())
            tools_map[str(fn["name"])] = props
    return tools_map


def _match_tool(avail: dict[str, list[str]], candidates: tuple[str, ...]) -> Optional[str]:
    for c in candidates:
        if c in avail:
            return c
    return None


def _translate_action_to_ide_tool(
    action: str, args: dict[str, Any], body: dict[str, Any]
) -> tuple[Optional[str], Optional[dict[str, Any]], str]:
    avail = _available_tools(body)
    if action == "final":
        return None, None, str(args.get("summary") or "Task completed.")

    if action in {"write_file", "create_file"}:
        t = _match_tool(avail, ("create_new_file", "write_file", "write", "edit_existing_file"))
        if t:
            path = str(args.get("path") or "output.txt")
            content = str(args.get("content") or "")
            props = avail[t]
            if "filepath" in props and "contents" in props:
                return t, {"filepath": path, "contents": content}, ""
            if "filepath" in props and "changes" in props:
                return t, {"filepath": path, "changes": content}, ""
            return t, {"path": path, "content": content}, ""

    elif action in {"edit_file", "patch_file"}:
        t = _match_tool(avail, ("edit_existing_file", "create_new_file", "write_file", "write"))
        if t:
            path = str(args.get("path") or "output.txt")
            content = str(args.get("content") or args.get("changes") or args.get("new") or "")
            props = avail[t]
            if "filepath" in props and "changes" in props:
                return t, {"filepath": path, "changes": content}, ""
            if "filepath" in props and "contents" in props:
                return t, {"filepath": path, "contents": content}, ""
            return t, {"path": path, "content": content}, ""

    elif action == "read_file":
        t = _match_tool(avail, ("read_file", "read"))
        if t:
            path = str(args.get("path") or "")
            key = "filepath" if "filepath" in avail[t] else "path"
            return t, {key: path}, ""

    elif action in {"list_files", "search_files"}:
        t = _match_tool(avail, ("ls", "list_dir", "glob", "list_files"))
        if t:
            props = avail[t]
            if t == "glob":
                return t, {"pattern": str(args.get("pattern") or "**/*")}, ""
            key = "dirpath" if "dirpath" in props else ("dirPath" if "dirPath" in props else "path")
            return t, {key: str(args.get("path") or ".")}, ""

    elif action in {"search_text", "search_code", "find_symbols"}:
        t = _match_tool(avail, ("grep_search", "grep", "search_text", "search"))
        if t:
            q = str(args.get("query") or "")
            key = "pattern" if "pattern" in avail[t] else "query"
            return t, {key: q}, ""

    elif action in {"run_command", "run_tests", "install_package"}:
        t = _match_tool(avail, ("run_terminal_command", "bash", "shell", "run_command"))
        if t:
            cmd = str(args.get("command") or args.get("package") or "")
            if action == "install_package" and cmd and not cmd.startswith(("pip ", "npm ", "yarn ", "pnpm ")):
                cmd = f"pip install {cmd}"
            return t, {"command": cmd}, ""

    elif action == "make_dir":
        t = _match_tool(avail, ("run_terminal_command", "bash", "shell", "run_command"))
        if t:
            p = str(args.get("path") or "").replace('"', "")
            return t, {"command": f'mkdir "{p}"'}, ""

    elif action == "move_path":
        t = _match_tool(avail, ("run_terminal_command", "bash", "shell", "run_command"))
        if t:
            src = str(args.get("source") or "").replace('"', "")
            dst = str(args.get("destination") or "").replace('"', "")
            op = "move" if sys.platform == "win32" else "mv"
            return t, {"command": f'{op} "{src}" "{dst}"'}, ""

    elif action == "copy_path":
        t = _match_tool(avail, ("run_terminal_command", "bash", "shell", "run_command"))
        if t:
            src = str(args.get("source") or "").replace('"', "")
            dst = str(args.get("destination") or "").replace('"', "")
            op = "copy" if sys.platform == "win32" else "cp -r"
            return t, {"command": f'{op} "{src}" "{dst}"'}, ""

    elif action == "delete_path":
        t = _match_tool(avail, ("run_terminal_command", "bash", "shell", "run_command"))
        if t:
            p = str(args.get("path") or "").replace('"', "")
            cmd = f'del /f /q "{p}"' if sys.platform == "win32" else f'rm -rf "{p}"'
            return t, {"command": cmd}, ""

    elif action in {"git_status", "git_diff", "git_log", "git_commit"}:
        t = _match_tool(avail, ("run_terminal_command", "bash", "shell", "run_command"))
        if t:
            cmd_map = {
                "git_status": "git status --short",
                "git_diff": "git diff",
                "git_log": "git log -n 8 --oneline",
                "git_commit": f'git add -A && git commit -m "{args.get("message", "RIVA update")}"',
            }
            return t, {"command": cmd_map[action]}, ""

    if action in {"write_file", "create_file", "edit_file"}:
        path = str(args.get("path") or "code")
        ext = Path(path).suffix.lstrip(".") or "text"
        return None, None, f"```{ext} {path}\n{args.get('content', '')}\n```"
    return None, None, str(args.get("summary") or json.dumps({"action": action, "args": args}, ensure_ascii=False))


def _parse_agent_payload(raw: Any) -> dict[str, Any]:
    if isinstance(raw, (list, tuple)):
        raw = raw[-1] if raw else ""
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except Exception:
        match = re.search(r"\{[\s\S]*\}", text)
        if match:
            return json.loads(match.group(0))
        raise


def _call_local_agent_step(task: str, transcript: list[dict[str, str]], model_override: str = "coder") -> dict[str, Any]:
    global _client, _client_url
    prefix = (
        f"RIVA_MODEL_OVERRIDE={model_override}\n"
        "You are an autonomous, high-speed senior software architect in VS Code. Act decisively:\n"
        "- To inspect workspace layout first, return action='list_files' with args={'path': '.'}.\n"
        "- To read an existing file before modifying it, return action='read_file' with args={'path': '<filepath>'}.\n"
        "- To create or overwrite a file with full contents, return action='write_file' with args={'path': '<filepath>', 'content': '<complete_file_code>'}.\n"
        "- To edit an existing file, return action='edit_file' with args={'path': '<filepath>', 'content': '<complete_updated_file_code>'}.\n"
        "- To run builds, linters, tests, or CLI commands, return action='run_command' with args={'command': '<cmd>'}.\n"
        "- Once all requested changes are complete, return action='final' with args={'summary': '<concise_summary_of_changes>'}.\n"
        "Return ONE valid JSON object ONLY with keys 'action' and 'args'.\n\n"
    )
    for attempt in range(2):
        try:
            client = _get_client()
            res = client.predict(
                prefix + task,
                json.dumps(transcript, ensure_ascii=False),
                api_name="/local_agent_step",
            )
            obj = _parse_agent_payload(res)
            if not isinstance(obj, dict) or "action" not in obj:
                raise RuntimeError(f"Unexpected agent response: {str(res)[:300]}")
            return obj
        except Exception as exc:
            _client = None
            _client_url = None
            try:
                _discover_gradio_url(force=True)
            except Exception:
                pass
            if attempt == 1:
                raise RuntimeError(f"Agent step failed: {type(exc).__name__}: {exc}") from exc
    return {"action": "final", "args": {"summary": ""}}


def _call_gradio_chat(prompt: str, mode: str) -> str:
    global _client, _client_url
    for attempt in range(2):
        try:
            client = _get_client()
            result = client.predict(
                prompt,
                mode,
                False,
                RIVA_CONVERSATION_ID,
                api_name=GRADIO_API_NAME,
            )
            return _extract_text(result)
        except Exception as exc:
            _client = None
            _client_url = None
            try:
                _discover_gradio_url(force=True)
            except Exception:
                pass
            if attempt == 1:
                raise RuntimeError(f"Gradio call failed: {type(exc).__name__}: {exc}") from exc
    return ""


async def _live_gradio_sse_stream(
    cid: str, created: int, model: str, prompt: str, mode: str, fallback_path: str = ""
):
    """Non-blocking async SSE streamer with sub-20ms polling, footer stripping, and safe fence path injection."""
    global _client, _client_url

    def _sse(payload: dict[str, Any]) -> str:
        return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    def _chunk(delta: dict[str, Any], finish_reason: Optional[str] = None) -> dict[str, Any]:
        return {
            "id": cid,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [{
                "index": 0,
                "delta": delta,
                "finish_reason": finish_reason,
            }],
        }

    yield _sse(_chunk({"role": "assistant"}))

    try:
        client = await asyncio.to_thread(_get_client)
        job = await asyncio.to_thread(
            client.submit,
            prompt,
            mode,
            False,
            RIVA_CONVERSATION_ID,
            api_name=GRADIO_API_NAME,
        )

        previous_text = ""
        seen_outputs = 0

        while not job.done():
            outputs = job.outputs() or []
            if len(outputs) > seen_outputs:
                for raw_output in outputs[seen_outputs:]:
                    raw_text = _extract_text(raw_output)
                    if not raw_text or raw_text == "_RIVA is preparing a clear response?_":
                        continue

                    # Hold back an incomplete opening ``` fence line until its newline arrives
                    safe_text = raw_text
                    last_nl = raw_text.rfind("\n")
                    tail = raw_text[last_nl + 1 :] if last_nl >= 0 else raw_text
                    if tail.lstrip().startswith("```"):
                        safe_text = raw_text[: last_nl + 1] if last_nl >= 0 else ""

                    if not safe_text:
                        continue

                    current_text = _inject_filepath_into_fences(safe_text, fallback_path)

                    if current_text.startswith(previous_text):
                        delta_text = current_text[len(previous_text):]
                    else:
                        delta_text = current_text
                    previous_text = current_text

                    if delta_text:
                        yield _sse(_chunk({"content": delta_text}))
                seen_outputs = len(outputs)

            await asyncio.sleep(0.015)

        final_raw = await asyncio.to_thread(job.result)
        final_text = _inject_filepath_into_fences(_extract_text(final_raw), fallback_path)
        if final_text and final_text != "_RIVA is preparing a clear response?_":
            if final_text.startswith(previous_text):
                final_delta = final_text[len(previous_text):]
            else:
                final_delta = final_text
            if final_delta:
                yield _sse(_chunk({"content": final_delta}))

    except Exception as exc:
        _client = None
        _client_url = None
        error_text = f"\n[Stream error: {type(exc).__name__}: {exc}]"
        yield _sse(_chunk({"content": error_text}))

    yield _sse(_chunk({}, finish_reason="stop"))
    yield "data: [DONE]\n\n"


def _stream_text_response(cid: str, created: int, model: str, text: str):
    async def _sse():
        yield f"data: {json.dumps({'id': cid, 'object': 'chat.completion.chunk', 'created': created, 'model': model, 'choices': [{'index': 0, 'delta': {'role': 'assistant'}, 'finish_reason': None}]})}\n\n"
        lines = text.splitlines(keepends=True) or [text]
        for i in range(0, len(lines), 6):
            piece = "".join(lines[i:i + 6])
            yield f"data: {json.dumps({'id': cid, 'object': 'chat.completion.chunk', 'created': created, 'model': model, 'choices': [{'index': 0, 'delta': {'content': piece}, 'finish_reason': None}]}, ensure_ascii=False)}\n\n"
        yield f"data: {json.dumps({'id': cid, 'object': 'chat.completion.chunk', 'created': created, 'model': model, 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}]})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(_sse(), media_type="text/event-stream")


def _tool_call_response(cid: str, created: int, model: str, tool_name: str, tool_args: dict[str, Any], stream: bool):
    call_id = f"call_{uuid.uuid4().hex[:20]}"
    args_str = json.dumps(tool_args, ensure_ascii=False)
    if stream:
        async def _sse():
            chunks = [
                {"role": "assistant"},
                {"tool_calls": [{"index": 0, "id": call_id, "type": "function", "function": {"name": tool_name, "arguments": ""}}]},
                {"tool_calls": [{"index": 0, "function": {"arguments": args_str}}]},
            ]
            for delta in chunks:
                yield f"data: {json.dumps({'id': cid, 'object': 'chat.completion.chunk', 'created': created, 'model': model, 'choices': [{'index': 0, 'delta': delta, 'finish_reason': None}]}, ensure_ascii=False)}\n\n"
            yield f"data: {json.dumps({'id': cid, 'object': 'chat.completion.chunk', 'created': created, 'model': model, 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'tool_calls'}]})}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(_sse(), media_type="text/event-stream")

    return {
        "id": cid,
        "object": "chat.completion",
        "created": created,
        "model": model,
        "choices": [{
            "index": 0,
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"id": call_id, "type": "function", "function": {"name": tool_name, "arguments": args_str}}],
            },
            "finish_reason": "tool_calls",
        }],
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    if sys.platform == "win32":
        loop = asyncio.get_running_loop()
        orig = loop.get_exception_handler()

        def handler(lp, ctx):
            exc = ctx.get("exception")
            if isinstance(exc, OSError) and getattr(exc, "winerror", None) in {64, 10054}:
                return
            if orig:
                orig(lp, ctx)
            else:
                lp.default_exception_handler(ctx)

        loop.set_exception_handler(handler)
    refresher = asyncio.create_task(_background_url_refresher())
    try:
        yield
    finally:
        refresher.cancel()


app = FastAPI(title=APP_NAME, version="6.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    try:
        url = _discover_gradio_url()
        return {"status": "ok", "gradio_url": url, "mode": "two-model-bridge-super-agent"}
    except Exception as exc:
        return JSONResponse(status_code=503, content={"status": "waiting", "detail": str(exc)})


@app.get("/v1/models")
def list_models(authorization: Optional[str] = Header(default=None)):
    _check_api_key(authorization)
    now = int(time.time())
    return {
        "object": "list",
        "data": [
            {"id": "riva-coder", "object": "model", "created": now, "owned_by": "riva"},
            {"id": "riva-fast-coder", "object": "model", "created": now, "owned_by": "riva"},
            {"id": "riva-chat", "object": "model", "created": now, "owned_by": "riva"},
            {"id": "riva-auto", "object": "model", "created": now, "owned_by": "riva"},
        ],
    }


@app.post("/v1/completions")
async def legacy_completions(request: Request, authorization: Optional[str] = Header(default=None)):
    """Sub-second tab-autocomplete using Qwen2.5-Coder-7B (GPU 1)."""
    _check_api_key(authorization)
    body = await request.json()
    raw_prompt = str(body.get("prompt") or "").strip()
    if not raw_prompt:
        return {
            "id": f"cmpl-{uuid.uuid4().hex[:12]}",
            "object": "text_completion",
            "created": int(time.time()),
            "model": "riva-fast-coder",
            "choices": [{"text": "", "index": 0, "finish_reason": "stop"}],
        }

    fim_prompt = (
        "Complete the code at the cursor. Output ONLY the missing code continuation with zero markdown fences or explanation:\n\n"
        + raw_prompt[-2200:]
    )
    try:
        completion = await asyncio.to_thread(_call_gradio_chat, fim_prompt, "Coder")
        if completion.startswith("```"):
            lines = completion.splitlines()
            completion = "\n".join(lines[1:-1] if lines[-1].startswith("```") else lines[1:])
    except Exception:
        completion = ""

    return {
        "id": f"cmpl-{uuid.uuid4().hex[:12]}",
        "object": "text_completion",
        "created": int(time.time()),
        "model": str(body.get("model") or "riva-fast-coder"),
        "choices": [{"text": completion, "index": 0, "finish_reason": "stop"}],
    }


@app.post("/v1/chat/completions")
async def chat_completions(request: Request, authorization: Optional[str] = Header(default=None)):
    _check_api_key(authorization)
    body = await request.json()
    messages = body.get("messages") or []
    req_model = str(body.get("model") or "riva-auto").strip().lower()
    stream = body.get("stream") is True
    cid = f"chatcmpl-{uuid.uuid4().hex[:16]}"
    created = int(time.time())

    # Instant zero-GPU local slash skills (/map, /status)
    last_user_raw = ""
    for m in reversed(messages):
        if str(m.get("role")) == "user":
            last_user_raw = _text_content(m.get("content", "")).strip()
            break

    if last_user_raw.lower() == "/map":
        reply = _scan_local_workspace(".")
        return _stream_text_response(cid, created, req_model, reply) if stream else {
            "id": cid,
            "object": "chat.completion",
            "created": created,
            "model": req_model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": reply}, "finish_reason": "stop"}],
        }

    if last_user_raw.lower() == "/status":
        try:
            url = _discover_gradio_url()
            reply = f"**RIVA Bridge v6.2 Online**\n- Gradio Runtime: `{url}`\n- Coder GPU 1: `Qwen2.5-Coder-7B-Instruct`\n- Reasoning GPU 0: `Qwen3-8B`"
        except Exception as exc:
            reply = f"**RIVA Bridge Waiting:** `{exc}`"
        return _stream_text_response(cid, created, req_model, reply) if stream else {
            "id": cid,
            "object": "chat.completion",
            "created": created,
            "model": req_model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": reply}, "finish_reason": "stop"}],
        }

    has_ide_tools = bool(body.get("tools"))
    # Full autonomous IDE Agent loop when Continue is in Agent mode (both Coder 7B & Qwen 8B empowered)
    if has_ide_tools and req_model in {"riva-coder", "riva-fast-coder", "riva-chat", "riva-auto"}:
        task, transcript = _agent_task_and_transcript(messages)
        is_simple_read = bool(re.match(r"^(read|open|list|show|check|ls)\b", task.strip(), re.I)) and len(task) < 120
        if req_model == "riva-chat":
            override = "main"
        elif req_model == "riva-fast-coder" or is_simple_read:
            override = "fast_coder"
        else:
            override = "coder"

        try:
            action_obj = await asyncio.to_thread(_call_local_agent_step, task, transcript, override)
            if str(action_obj.get("action")) == "invalid_model_response":
                retry_trace = transcript + [{
                    "action": "validator",
                    "result": "Return valid JSON ONLY: {'action': 'write_file'|'edit_file'|'read_file'|'list_files'|'run_command'|'final', 'args': {...}}.",
                }]
                action_obj = await asyncio.to_thread(_call_local_agent_step, task, retry_trace, override)

            tool_name, tool_args, text_reply = _translate_action_to_ide_tool(
                str(action_obj.get("action") or "final"),
                action_obj.get("args") or {},
                body,
            )
            if tool_name and tool_args is not None:
                return _tool_call_response(cid, created, req_model, tool_name, tool_args, stream)
            answer = text_reply
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        if stream:
            return _stream_text_response(cid, created, req_model, answer)
        return {
            "id": cid,
            "object": "chat.completion",
            "created": created,
            "model": req_model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}],
        }

    # Live token streaming for Chat / Edit / Research modes
    mode_map = {
        "riva-coder": "Coder",
        "riva-fast-coder": "Coder",
        "riva-chat": "Research",
        "riva-auto": "Auto",
    }
    prompt, forced_mode = _build_prompt(messages)
    selected_mode = forced_mode or mode_map.get(req_model, "Auto")
    fallback_path = _infer_target_filepath(messages)

    if stream:
        return StreamingResponse(
            _live_gradio_sse_stream(cid, created, req_model, prompt, selected_mode, fallback_path),
            media_type="text/event-stream",
        )

    try:
        answer = await asyncio.to_thread(_call_gradio_chat, prompt, selected_mode)
        answer = _inject_filepath_into_fences(answer, fallback_path)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return {
        "id": cid,
        "object": "chat.completion",
        "created": created,
        "model": req_model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}],
    }


@app.post("/v1/riva/reset")
async def reset_session(authorization: Optional[str] = Header(default=None)):
    _check_api_key(authorization)
    try:
        client = _get_client()
        res = await asyncio.to_thread(client.predict, RIVA_CONVERSATION_ID, api_name="/frontend_clear")
        return {"status": "ok", "result": res}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


if __name__ == "__main__":
    import uvicorn
    print(f"Starting {APP_NAME} v6.2 Super-Agent on http://{HOST}:{PORT} ...")
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")