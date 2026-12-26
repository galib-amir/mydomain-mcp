import os, re
from pathlib import Path

# mcp-admin/ sits next to server/ and site/
MCP_ADMIN_DIR = Path(os.path.dirname(os.path.abspath(__file__))).resolve()
PROJECT_ROOT = MCP_ADMIN_DIR.parent

# Only these two folders are reachable through the file tools.
# mcp-admin itself is deliberately NOT in this list: a tool running on this
# server should not be able to rewrite its own safety rules or audit log.
ALLOWED_ROOTS = [PROJECT_ROOT / "server", PROJECT_ROOT / "site"]

# Never readable/writable through list_dir / read_file / write_file,
# even though they're inside server/ or site/: this is real users' private
# data (diary entries, DMs, photos) and the venvs/caches/VCS metadata.
EXCLUDED_DIR_NAMES = {"venv", "__pycache__", "uploads", ".git", "node_modules"}
EXCLUDED_SUFFIXES = {".db", ".pyc", ".sqlite", ".sqlite3"}


class PathError(ValueError):
    pass


def safe_path(rel_path: str) -> Path:
    """Resolve rel_path against one of ALLOWED_ROOTS and verify it stays
    inside it, doesn't touch an excluded dir/file, and isn't a symlink
    escape. Raises PathError with a user-facing reason on any violation."""
    if not rel_path or not isinstance(rel_path, str):
        raise PathError("Path is required.")
    if rel_path.startswith("/") or rel_path.startswith("~"):
        raise PathError("Use a path relative to 'server/' or 'site/', e.g. 'server/app.py'.")

    parts = Path(rel_path).parts
    if any(p in EXCLUDED_DIR_NAMES for p in parts):
        raise PathError("That path is off-limits (private data, venv, or VCS metadata).")

    candidate = (PROJECT_ROOT / rel_path).resolve()

    in_allowed = any(
        candidate == root or root in candidate.parents
        for root in (r.resolve() for r in ALLOWED_ROOTS)
    )
    if not in_allowed:
        raise PathError("That path is outside server/ and site/.")

    if candidate.suffix in EXCLUDED_SUFFIXES:
        raise PathError("That file type is off-limits.")

    return candidate


# Best-effort deny-list for the raw-command escalation path. This is NOT a
# sandbox or jail -- a determined/careless command can still get around
# string matching. It only catches the obviously catastrophic cases.
DENY_PATTERNS = [
    r"\brm\s+-[a-z]*r[a-z]*f?\s+/(\s|$)",   # rm -rf /
    r"\bsudo\b",
    r"\bsu\s+-?\s*root\b",
    r"\bshutdown\b", r"\breboot\b", r"\bpoweroff\b", r"\bhalt\b",
    r"\bmkfs(\.\w+)?\b",
    r"\bdd\s+if=",
    r":\(\)\s*\{\s*:\s*\|\s*:\s*&?\s*\}\s*;\s*:",   # fork bomb
    r"\bchmod\s+(-R\s+)?777\s+/(\s|$)",
    r"/etc/shadow\b", r"/etc/passwd\b", r"\.ssh/", r"authorized_keys",
    r">\s*/dev/sd[a-z]", r">\s*/dev/nvme",
    r"\bmount\b", r"\bumount\b",
    r"\biptables\b", r"\bufw\b", r"\bfirewalld\b",
    r"\bkillall\s+-9\b",
    r"\|\s*sh\b", r"\|\s*bash\b",   # curl ... | sh style
    r"\bcrontab\b",
    r"\buseradd\b", r"\buserdel\b", r"\bpasswd\b",
]
_DENY_RE = re.compile("|".join(DENY_PATTERNS), re.IGNORECASE)


def deny_reason(command: str):
    """Returns a reason string if the command is blocked, else None."""
    if not command or not command.strip():
        return "Empty command."
    if len(command) > 2000:
        return "Command too long."
    if _DENY_RE.search(command):
        return "This command matches the deny-list and will not be queued, even with approval."
    return None
