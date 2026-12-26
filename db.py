import os, sqlite3, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "mcp_admin.db")

SCHEMA = """
create table if not exists pending_commands(
  id integer primary key,
  command text not null,
  reason text not null default '',
  status text not null default 'pending',   -- pending | approved | denied | executed | expired
  requested_at text not null,
  decided_at text,
  executed_at text,
  output text,
  error text
);
create table if not exists audit_log(
  id integer primary key,
  ts text not null,
  tool text not null,
  detail text not null default '',
  result text not null default ''
);
"""

def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("pragma foreign_keys=on")
    return c

def init():
    c = _conn()
    c.executescript(SCHEMA)
    c.commit()
    c.close()

def now():
    return datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z"

def log(tool, detail="", result=""):
    c = _conn()
    c.execute("insert into audit_log(ts,tool,detail,result) values(?,?,?,?)",
               (now(), tool, detail[:2000], result[:2000]))
    c.commit()
    c.close()

def recent_log(n=20):
    c = _conn()
    rows = c.execute("select ts,tool,detail,result from audit_log order by id desc limit ?", (n,)).fetchall()
    c.close()
    return [dict(r) for r in rows]

def queue_command(command, reason):
    c = _conn()
    cur = c.execute("insert into pending_commands(command,reason,status,requested_at) values(?,?,?,?)",
                     (command, reason, "pending", now()))
    c.commit()
    rid = cur.lastrowid
    c.close()
    return rid

def get_command(rid):
    c = _conn()
    row = c.execute("select * from pending_commands where id=?", (rid,)).fetchone()
    c.close()
    return dict(row) if row else None

def list_pending():
    c = _conn()
    rows = c.execute("select * from pending_commands where status='pending' order by id").fetchall()
    c.close()
    return [dict(r) for r in rows]

def set_status(rid, status, **fields):
    c = _conn()
    sets = ", ".join(f"{k}=?" for k in fields) + (", " if fields else "") + "status=?"
    vals = list(fields.values()) + [status, rid]
    c.execute(f"update pending_commands set {sets} where id=?", vals)
    c.commit()
    c.close()
