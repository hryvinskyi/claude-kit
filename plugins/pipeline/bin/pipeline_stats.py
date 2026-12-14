"""Private, immutable snapshots of completed pipeline measurements."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
import os

METRICS = ("tokens", "input_tokens", "cached_input_tokens", "output_tokens", "usd_estimate",
           "unpriced_tokens", "missing_usage", "responses", "cli_calls", "worker_seconds")
GROUPS = {
    "day": "date(started,'unixepoch','localtime')",
    "week": "date(started,'unixepoch','localtime','-6 days','weekday 1')",
    "month": "strftime('%Y-%m',started,'unixepoch','localtime')",
    "source": "source", "project": "project", "pipeline": "pipeline", "task": "project || '/' || task",
    "run": "id", "phase": "phase", "model": "model", "agent": "agent", "role": "role",
}


def label(value):
    """Only keep short identifiers, never arbitrary descriptions or paths."""
    return value if isinstance(value, str) and re.fullmatch(r'[\w.#@+-]{1,96}', value) else 'unknown'


def database():
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return Path(os.environ.get("PIPELINE_STATS_DIR") or data / "pipeline-stats").resolve() / "runs.sqlite3"


def save(first, until, phases, details, missing, pipeline, task, project):
    source = label(first.get("source", "codex"))
    key = hashlib.sha256(json.dumps([source, first["thread"], first["at"]]).encode()).hexdigest()[:24]
    path = database()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=15)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY, source TEXT, started REAL, finished REAL, project TEXT, pipeline TEXT,
            task TEXT, missing_threads INTEGER)""")
        db.execute("""CREATE TABLE IF NOT EXISTS measurements (
            run_id TEXT REFERENCES runs(id), phase TEXT, model TEXT, agent TEXT, role TEXT,
            wall_seconds REAL, wait_seconds REAL, """ +
                   ", ".join(m + (" REAL" if m in ("usd_estimate", "worker_seconds") else " INTEGER")
                             for m in METRICS) + ")")
        if not db.execute("INSERT OR IGNORE INTO runs VALUES (?,?,?,?,?,?,?,?)",
                          (key, source, first["at"], until, label(project or first.get("project")),
                           label(pipeline or first.get("pipeline")), label(task or first.get("task")),
                           missing)).rowcount:
            return
        # Wall time belongs to the phase once, regardless of parallel work.
        def insert(phase, model=None, agent=None, role=None, values=None, wall=0):
            wait = wall if phase in ("approval", "waiting", "wait-user") else 0
            row = [key, label(phase.replace("/", ".")), model, agent, role, wall, wait]
            row.extend((values or {}).get(m, 0) for m in METRICS)
            db.execute("INSERT INTO measurements VALUES (" + ",".join("?" for _ in row) + ")", row)

        for phase, values in phases.items():
            if "wall_seconds" in values:
                insert(phase, wall=values["wall_seconds"])
        for (phase, model, agent, role), values in details.items():
            insert(phase, label(model), label(agent), label(role), values)


def stats(args):
    path = database()
    if not path.exists():
        print("[]")
        return
    filters = []
    params = []
    for field in ("source", "project", "pipeline", "task"):
        value = getattr(args, field)
        if value:
            filters.append(field + " = ?")
            params.append(value)
    for value, op in [(args.since, ">="), (args.before, "<")]:
        if value:
            filters.append("date(started,'unixepoch','localtime') " + op + " ?")
            params.append(value.isoformat())
    fields = [GROUPS[args.by] + " AS bucket", "count(distinct id) AS runs",
              "count(distinct case when missing_threads > 0 then id end) AS runs_missing_threads"]
    if args.by in ("model", "agent", "role"):
        filters.append("model IS NOT NULL")
    else:
        fields.extend(["round(sum(wall_seconds - wait_seconds),2) AS active_seconds",
                       "round(sum(wait_seconds),2) AS wait_seconds"])
    if args.by == "run":
        fields.extend(["datetime(started,'unixepoch','localtime') AS started_local", "source", "project", "pipeline", "task"])
    fields.extend("round(sum(" + m + "),8) AS " + m if m in ("usd_estimate", "worker_seconds")
                  else "sum(" + m + ") AS " + m for m in METRICS)
    fields.extend(["round(sum(usd_estimate)/count(distinct id),8) AS avg_usd_per_run",
                   "round(100.0*sum(cached_input_tokens)/sum(input_tokens),2) AS cache_pct"])
    sql = "SELECT " + ", ".join(fields) + " FROM runs JOIN measurements ON id = run_id"
    if filters:
        sql += " WHERE " + " AND ".join(filters)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        print(json.dumps([dict(row) for row in db.execute(sql + " GROUP BY 1 ORDER BY 1", params)], indent=2))
