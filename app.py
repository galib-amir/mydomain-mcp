"""
mcp-admin: a separate, standalone MCP server that lets Claude manage the
`server/` and `site/` folders next to it -- without touching their code,
their venvs, or `run.sh` / `run_site.sh`.

Two tiers of tools:
  - Tier 1 (immediate, always logged): list_dir, read_file, write_file,
    restart_api, restart_site, git_pull, get_recent_log.
  - Tier 2 (priority / escalated, two-step approval): request_command,
    check_command_status, execute_command. Meant for anything outside
    server/ and site/, or that the fixed tools don't cover.

Nothing here can read or write server/data.db, server/uploads/, any venv,
or .git internals -- see safety.py. The raw-command path also runs past a
deny-list, but that is a best-effort filter, not a sandbox: treat Tier 2
as "can do real damage if misused," because it can.
"""
import os, shutil, subprocess, datetime
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.requests import Request

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

import db
import safety

db.init()

BASE = Path(os.path.dirname(os.path.abspath(__file__))).resolve()
PROJECT_ROOT = safety.PROJECT_ROOT
BACKUPS = BASE / "backups"
LOGS = BASE / "logs"
BACKUPS.mkdir(exist_ok=True)
LOGS.mkdir(exist_ok=True)

TOKEN = os.environ.get("MCP_ADMIN_TOKEN")
if not TOKEN:
    raise SystemExit("MCP_ADMIN_TOKEN is not set -- see secrets.example.sh")

# How long an approved-but-unexecuted command stays valid, and how long a
# pending (not-yet-approved) request stays open before it auto-expires.
APPROVAL_TTL_MINUTES = 15
PENDING_TTL_MINUTES = 15

mcp = FastMCP("mydomain-admin", host="127.0.0.1", port=5002,
    transport_security=TransportSecuritySettings(
        allowed_hosts=["mcp.example.com", "127.0.0.1:*", "localhost:*"],
        allowed_origins=["https://claude.ai"]))


# ---------------------------------------------------------------- Tier 1 --

@mcp.tool()
def list_dir(path: str = "") -> dict:
    """List files/folders under server/ or site/ (pass '' for the top level
    of both, or e.g. 'server' or 'site/public'). Hides venv, __pycache__,
    uploads, .git and private data files."""
    roots = [safety.PROJECT_ROOT / "server", safety.PROJECT_ROOT / "site"] if path == "" \
        else [safety.safe_path(path)]
    out = {}
    for root in roots:
        if not root.exists():
            continue
        entries = []
        for p in sorted(root.iterdir()):
            if p.name in safety.EXCLUDED_DIR_NAMES or p.suffix in safety.EXCLUDED_SUFFIXES:
                continue
            entries.append(("dir/" if p.is_dir() else "file") + " " + p.name)
        out[str(root.relative_to(safety.PROJECT_ROOT))] = entries
    db.log("list_dir", path)
    return out


@mcp.tool()
def read_file(path: str) -> str:
    """Read one text file under server/ or site/, e.g. 'server/app.py'."""
    p = safety.safe_path(path)
    if not p.exists() or not p.is_file():
        db.log("read_file", path, "not found")
        raise FileNotFoundError(f"No such file: {path}")
    text = p.read_text(errors="replace")
    db.log("read_file", path, f"{len(text)} chars")
    return text


@mcp.tool()
def write_file(path: str, content: str) -> dict:
    """Create or overwrite one text file under server/ or site/. A
    timestamped backup of the previous content is kept under
    mcp-admin/backups/ before the write happens."""
    p = safety.safe_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    backup_note = None
    if p.exists():
        stamp = datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
        rel = p.relative_to(safety.PROJECT_ROOT)
        backup_path = BACKUPS / f"{stamp}__{str(rel).replace('/', '__')}"
        shutil.copy2(p, backup_path)
        backup_note = str(backup_path.relative_to(BASE))
    p.write_text(content)
    db.log("write_file", path, f"backup={backup_note}")
    return {"ok": True, "backup": backup_note}


def _port_pids(port: int):
    for tool, args in (("lsof", ["lsof", "-t", f"-i:{port}"]),
                       ("fuser", ["fuser", f"{port}/tcp"])):
        try:
            out = subprocess.run(args, capture_output=True, text=True, timeout=5)
            pids = [int(x) for x in out.stdout.split() if x.strip().isdigit()]
            if pids:
                return pids
        except FileNotFoundError:
            continue
    return []


def _restart(folder: str, run_script: str, port: int) -> dict:
    killed = _port_pids(port)
    for pid in killed:
        subprocess.run(["kill", str(pid)], timeout=5)
    log_file = LOGS / f"{folder}.log"
    script = safety.PROJECT_ROOT / folder / run_script
    if not script.exists():
        return {"ok": False, "error": f"{run_script} not found in {folder}/"}
    with open(log_file, "ab") as lf:
        subprocess.Popen(
            ["bash", str(script)],
            cwd=str(safety.PROJECT_ROOT / folder),
            stdout=lf, stderr=lf, stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    return {"ok": True, "killed_pids": killed, "log": str(log_file.relative_to(BASE))}


@mcp.tool()
def restart_api() -> dict:
    """Kill whatever is bound to port 5000 and relaunch server/run.sh
    detached, logging to mcp-admin/logs/server.log."""
    res = _restart("server", "run.sh", 5000)
    db.log("restart_api", "", str(res))
    return res


@mcp.tool()
def restart_site() -> dict:
    """Kill whatever is bound to port 5001 and relaunch site/run_site.sh
    detached, logging to mcp-admin/logs/site.log."""
    res = _restart("site", "run_site.sh", 5001)
    db.log("restart_site", "", str(res))
    return res


@mcp.tool()
def git_pull() -> dict:
    """Run `git pull` at the project root, if it's a git repo."""
    if not (safety.PROJECT_ROOT / ".git").exists():
        return {"ok": False, "error": "No .git directory at the project root."}
    out = subprocess.run(["git", "pull"], cwd=str(safety.PROJECT_ROOT),
                         capture_output=True, text=True, timeout=60)
    res = {"ok": out.returncode == 0, "stdout": out.stdout[-4000:], "stderr": out.stderr[-4000:]}
    db.log("git_pull", "", f"rc={out.returncode}")
    return res


@mcp.tool()
def get_recent_log(n: int = 20) -> list:
    """See the last n admin-tool actions (what ran, when, result)."""
    return db.recent_log(n)


# ---------------------------------------------------------------- Tier 2 --

@mcp.tool()
def request_command(command: str, reason: str) -> dict:
    """Queue an arbitrary shell command for approval. This does NOT run it.
    It is checked against a deny-list, then held as 'pending' until approved
    on the server itself (via approve.py) or denied/expired. Use this only
    for things the Tier-1 tools above can't do."""
    bad = safety.deny_reason(command)
    if bad:
        db.log("request_command", command, f"blocked: {bad}")
        return {"ok": False, "blocked": True, "reason": bad}
    rid = db.queue_command(command, reason)
    db.log("request_command", command, f"queued id={rid}")
    return {"ok": True, "request_id": rid, "status": "pending",
             "note": "Waiting for approval on the server (run approve.py there)."}


def _maybe_expire(row: dict) -> dict:
    if row["status"] != "pending":
        return row
    age = datetime.datetime.utcnow() - datetime.datetime.fromisoformat(row["requested_at"][:-1])
    if age.total_seconds() > PENDING_TTL_MINUTES * 60:
        db.set_status(row["id"], "expired", decided_at=db.now())
        row = db.get_command(row["id"])
    return row


@mcp.tool()
def check_command_status(request_id: int) -> dict:
    """Check whether a queued command has been approved, denied, or is
    still pending. Auto-expires stale pending requests."""
    row = db.get_command(request_id)
    if not row:
        return {"ok": False, "error": "No such request."}
    row = _maybe_expire(row)
    return row


@mcp.tool()
def execute_command(request_id: int) -> dict:
    """Run a command that has been approved on the server. Single-use: once
    executed it cannot be run again from the same request_id. Fails if the
    approval has expired."""
    row = db.get_command(request_id)
    if not row:
        return {"ok": False, "error": "No such request."}
    if row["status"] == "executed":
        return {"ok": False, "error": "Already executed (single-use)."}
    if row["status"] != "approved":
        return {"ok": False, "error": f"Not approved yet (status: {row['status']})."}
    decided = datetime.datetime.fromisoformat(row["decided_at"][:-1])
    if (datetime.datetime.utcnow() - decided).total_seconds() > APPROVAL_TTL_MINUTES * 60:
        db.set_status(request_id, "expired")
        return {"ok": False, "error": "Approval expired; request again."}

    out = subprocess.run(["bash", "-c", row["command"]], cwd=str(safety.PROJECT_ROOT),
                         capture_output=True, text=True, timeout=120)
    db.set_status(request_id, "executed", executed_at=db.now(),
                   output=out.stdout[-4000:], error=out.stderr[-4000:])
    db.log("execute_command", row["command"], f"rc={out.returncode}")
    return {"ok": True, "returncode": out.returncode,
             "stdout": out.stdout[-4000:], "stderr": out.stderr[-4000:]}


# --------------------------------------------------------------- Auth ----

class BearerAuth(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        auth = request.headers.get("authorization", "")
        if auth != f"Bearer {TOKEN}":
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return await call_next(request)


app = mcp.streamable_http_app()
app.user_middleware.insert(0, Middleware(BearerAuth))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=5002)
