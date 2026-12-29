"""SQLite local state, O(1) deduplication, review loop history, and token telemetry."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def today_date_str(timezone_name: str = "Asia/Kolkata") -> str:
    return datetime.now(ZoneInfo(timezone_name)).strftime("%Y-%m-%d")


def make_dedup_key(company: str, title: str, external_id: str = "", url: str = "") -> str:
    """Compute canonical O(1) deduplication key."""
    norm_company = " ".join(company.lower().strip().split())
    norm_title = " ".join(title.lower().strip().split())
    norm_ext = external_id.lower().strip()
    if norm_ext:
        raw = f"{norm_company}|{norm_ext}"
    elif url.strip():
        raw = f"{norm_company}|{norm_title}|{url.strip().lower().rstrip('/')}"
    else:
        raw = f"{norm_company}|{norm_title}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _extract_url_job_id(url: str) -> str:
    """Extract an explicit job/requisition ID from a direct posting URL, or '' for generic search URLs."""
    raw = (url or "").strip().lower()
    if not raw:
        return ""
    patterns = (
        r"[?&](?:vjk|jk|jobid|gh_jid)=([a-z0-9]{4,})",
        r"/job-(\d{4,})\b",
        r"/jobs?/(\d{4,})\b",
        r"/j/[^?#]*?-(\d{4,})\b",
        r"-(\d{6,})(?:[/?#]|$)",
        r"/vacancy/[^?#]*?-([a-z0-9_]{8,})",
        r"/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(?:[/?#]|$)",
    )
    for pat in patterns:
        m = re.search(pat, raw)
        if m:
            return m.group(1)
    return ""


def _urls_compatible_for_dedup(url_a: str, url_b: str) -> bool:
    """Return True when two URLs for the same (company, title) represent the same posting."""
    a = (url_a or "").strip().lower().rstrip("/")
    b = (url_b or "").strip().lower().rstrip("/")
    if not a or not b or a == b:
        return True
    id_a = _extract_url_job_id(a)
    id_b = _extract_url_job_id(b)
    return not (id_a and id_b and id_a != id_b)


def _pick_better_url(existing_url: str, incoming_url: str) -> str:
    """Prefer explicit direct job URLs over generic search URLs over empty strings."""
    cur = (existing_url or "").strip()
    inc = (incoming_url or "").strip()
    if not inc:
        return cur
    if not cur:
        return inc
    cur_id = _extract_url_job_id(cur)
    inc_id = _extract_url_job_id(inc)
    if inc_id and not cur_id:
        return inc
    if cur_id and not inc_id:
        return cur
    return inc if len(inc) >= len(cur) else cur


def _extract_date_iso(raw_date: str) -> str | None:
    """Normalize sheet date strings like 'Dec 14, 2026' or '2026-12-04 (...)' to YYYY-MM-DD."""
    s = (raw_date or "").strip()
    if not s:
        return None
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", s)
    if m:
        return m.group(1)
    head = s.split("(")[0].strip()
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(head, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _extract_expiry_date(posted_date: str, jd_text: str) -> str:
    """Extract explicit closing/deadline/apply-by date as YYYY-MM-DD when present."""
    blob = f"{posted_date or ''}\n{jd_text or ''}"
    m = re.search(
        r"(?:closing\s+date|apply\s+by|expires(?:\s+on)?|expiry\s+date|deadline|last\s+date(?:\s+to\s+apply)?|closes\s+on)\s*[:\-–]?\s*"
        r"([A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})",
        blob,
        flags=re.IGNORECASE,
    )
    if not m:
        return ""
    return _extract_date_iso(m.group(1)) or ""


def _date_ordinal_or_zero(iso_date: str) -> int:
    try:
        return datetime.strptime(iso_date, "%Y-%m-%d").date().toordinal()
    except ValueError:
        return 0


def _categorize_channel(raw_portal: str, url: str = "") -> tuple[str, str]:
    """Normalize raw portal/source strings into (top_level_channel, subchannel_label)."""
    p = (raw_portal or "manual").strip()
    pl = p.lower()
    ul = (url or "").strip().lower()
    host = ""
    if ul.startswith(("http://", "https://")):
        host = urlparse(ul).netloc.removeprefix("www.")
    elif pl.startswith(("http://", "https://")):
        host = urlparse(pl).netloc.removeprefix("www.")

    primary_portals = [
        ("naukri", "Naukri"),
        ("linkedin", "LinkedIn"),
        ("indeed", "Indeed"),
        ("instahyre", "Instahyre"),
        ("hirist", "Hirist"),
        ("foundit", "Foundit"),
        ("monster", "Foundit"),
        ("wellfound", "Wellfound"),
        ("cutshort", "Cutshort"),
    ]
    for token, category in primary_portals:
        if token in pl or token in host:
            if "/" in p and not pl.startswith("http"):
                parts = [seg.strip() for seg in p.split("/") if seg.strip()]
                tail = " / ".join(s for s in parts if s.lower() != token)
                sub = tail.title() if tail else f"{category} Direct"
            else:
                sub = f"{category} Direct"
            return category, sub

    if any(k in pl or k in host for k in ("greenhouse", "lever", "ashby", "workday", "oracle", "rippling", "smartrecruiters", "icims")):
        sub = host or p.title()
        return "ATS Platforms", sub

    if any(
        k in pl
        for k in ("job board", "careerjet", "testdevjobs", "built in", "jobaaj", "qa jobs india", "torre", "weekday", "codingjobboa")
    ):
        return "Job Boards & Aggregators", p.title()

    if "email" in pl or "referral" in pl:
        return "Direct Email & Referrals", p.title()

    if "direct" in pl or "career" in pl or host:
        sub = host or p.title()
        return "Company Career Pages", sub

    return "Other / Manual", p.title()


def _bucket_status(status: str) -> str:
    if status == "applied":
        return "applied"
    if status in ("ready_to_sync", "synced", "prefilled_awaiting_submit"):
        return "ready_to_apply"
    if status == "discarded":
        return "discarded"
    return "decision_pending"


class StateDB:
    """SQLite persistence backing CLI, pipeline stages, and FastAPI dashboard."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=30000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dedup_key TEXT NOT NULL UNIQUE,
                    external_id TEXT DEFAULT '',
                    portal TEXT NOT NULL,
                    url TEXT DEFAULT '',
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    location TEXT DEFAULT '',
                    work_mode TEXT DEFAULT 'Unknown',
                    salary TEXT DEFAULT 'Undisclosed',
                    posted_date TEXT DEFAULT '',
                    discovery_date TEXT DEFAULT '',
                    expiry_date TEXT DEFAULT '',
                    applied_date TEXT DEFAULT '',
                    jd_text TEXT DEFAULT '',
                    jd_hash TEXT DEFAULT '',
                    verification_status TEXT DEFAULT 'Active',
                    discovery_source TEXT DEFAULT 'native',
                    mcp_run_json TEXT DEFAULT '{}',
                    fit_score REAL DEFAULT 0.0,
                    fit_breakdown_json TEXT DEFAULT '{}',
                    watchouts_json TEXT DEFAULT '[]',
                    ats_collision_flag INTEGER DEFAULT 0,
                    ats_notes TEXT DEFAULT '',
                    verdict TEXT DEFAULT 'Hold',
                    status TEXT DEFAULT 'discovered',
                    archetype TEXT DEFAULT '',
                    cv_path TEXT DEFAULT '',
                    cover_letter_path TEXT DEFAULT '',
                    audit_notes_path TEXT DEFAULT '',
                    drive_folder_url TEXT DEFAULT '',
                    drive_cv_url TEXT DEFAULT '',
                    drive_cl_url TEXT DEFAULT '',
                    tracker_synced INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_jobs_dedup ON jobs(dedup_key);
                CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
                CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company);

                CREATE TABLE IF NOT EXISTS review_loops (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                    loop_number INTEGER NOT NULL,
                    score REAL NOT NULL,
                    passed INTEGER NOT NULL,
                    dimensions_json TEXT DEFAULT '{}',
                    findings_json TEXT DEFAULT '[]',
                    advisor_escalated INTEGER DEFAULT 0,
                    advisor_notes TEXT DEFAULT '',
                    audit_notes_md TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS step_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id INTEGER,
                    step TEXT NOT NULL,
                    status TEXT NOT NULL,
                    summary TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS token_telemetry (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id INTEGER,
                    step TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    fallback_used INTEGER DEFAULT 0,
                    fallback_from TEXT DEFAULT '',
                    input_tokens INTEGER DEFAULT 0,
                    output_tokens INTEGER DEFAULT 0,
                    cost_usd REAL DEFAULT 0.0,
                    budget_downgraded INTEGER DEFAULT 0,
                    latency_ms INTEGER DEFAULT 0,
                    status TEXT NOT NULL,
                    error_reason TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS batch_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    stages TEXT NOT NULL,
                    auto_revise INTEGER DEFAULT 1,
                    audit_only INTEGER DEFAULT 0,
                    auto_sync INTEGER DEFAULT 1,
                    status TEXT NOT NULL,
                    cancel_requested INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS batch_run_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id INTEGER NOT NULL REFERENCES batch_runs(id) ON DELETE CASCADE,
                    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                    company TEXT NOT NULL,
                    title TEXT NOT NULL,
                    archetype TEXT DEFAULT '',
                    state TEXT NOT NULL,
                    stage_detail TEXT DEFAULT '',
                    score REAL,
                    passed INTEGER,
                    synced INTEGER DEFAULT 0,
                    error TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_batch_items_batch ON batch_run_items(batch_id);
                """
            )
            job_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(jobs)").fetchall()
            }
            if "discovery_date" not in job_cols:
                conn.execute("ALTER TABLE jobs ADD COLUMN discovery_date TEXT DEFAULT '';")
            if "expiry_date" not in job_cols:
                conn.execute("ALTER TABLE jobs ADD COLUMN expiry_date TEXT DEFAULT '';")
            if "applied_date" not in job_cols:
                conn.execute("ALTER TABLE jobs ADD COLUMN applied_date TEXT DEFAULT '';")
            if "discovery_source" not in job_cols:
                conn.execute("ALTER TABLE jobs ADD COLUMN discovery_source TEXT DEFAULT 'native';")
            if "mcp_run_json" not in job_cols:
                conn.execute("ALTER TABLE jobs ADD COLUMN mcp_run_json TEXT DEFAULT '{}';")
            if "local_decision_at" not in job_cols:
                conn.execute("ALTER TABLE jobs ADD COLUMN local_decision_at TEXT DEFAULT '';")
                # Protect decisions made before this column existed.
                conn.execute(
                    """
                    UPDATE jobs SET local_decision_at = COALESCE(
                        (SELECT MAX(s.created_at) FROM step_runs s
                         WHERE s.job_id = jobs.id AND s.step = 'decision'), '')
                    """
                )
            self._backfill_applied_dates(conn)
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(token_telemetry)").fetchall()
            }
            if "cost_usd" not in cols:
                conn.execute("ALTER TABLE token_telemetry ADD COLUMN cost_usd REAL DEFAULT 0.0;")
            if "budget_downgraded" not in cols:
                conn.execute("ALTER TABLE token_telemetry ADD COLUMN budget_downgraded INTEGER DEFAULT 0;")

    @staticmethod
    def _iso_to_local_date(ts: str, timezone_name: str = "Asia/Kolkata") -> str:
        raw = (ts or "").strip()
        if not raw:
            return ""
        try:
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                return raw[:10]
            return dt.astimezone(ZoneInfo(timezone_name)).strftime("%Y-%m-%d")
        except ValueError:
            return _extract_date_iso(raw) or ""

    def _backfill_applied_dates(self, conn: sqlite3.Connection) -> int:
        """Populate missing applied_date for status='applied' rows from step_runs, Tracker/Report dates, or timestamps."""
        missing = conn.execute(
            "SELECT id, posted_date, discovery_date, updated_at, created_at FROM jobs WHERE status = 'applied' AND COALESCE(applied_date, '') = ''"
        ).fetchall()
        if not missing:
            return 0
        step_rows = conn.execute(
            """
            SELECT job_id, created_at FROM step_runs
            WHERE step = 'decision' AND summary LIKE '%mark_applied%' AND job_id IS NOT NULL
            ORDER BY id ASC
            """
        ).fetchall()
        step_date_by_job: dict[int, str] = {}
        for sr in step_rows:
            jid = int(sr["job_id"])
            if jid not in step_date_by_job:
                local_d = self._iso_to_local_date(str(sr["created_at"] or ""))
                if local_d:
                    step_date_by_job[jid] = local_d

        updated = 0
        for r in missing:
            jid = int(r["id"])
            resolved = (
                step_date_by_job.get(jid)
                or _extract_date_iso(str(r["posted_date"] or ""))
                or str(r["discovery_date"] or "").strip()
                or self._iso_to_local_date(str(r["updated_at"] or ""))
                or self._iso_to_local_date(str(r["created_at"] or ""))
                or today_date_str()
            )
            if resolved:
                conn.execute("UPDATE jobs SET applied_date = ? WHERE id = ?", (resolved, jid))
                updated += 1
        return updated

    def find_duplicate(
        self, company: str, title: str, external_id: str = "", url: str = ""
    ) -> dict[str, Any] | None:
        key = make_dedup_key(company=company, title=title, external_id=external_id, url=url)
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE dedup_key = ?", (key,)).fetchone()
            if row:
                return dict(row)
            if not external_id.strip():
                norm_c = " ".join((company or "").lower().strip().split())
                norm_t = " ".join((title or "").lower().strip().split())
                candidates = conn.execute(
                    """
                    SELECT * FROM jobs
                    WHERE LOWER(TRIM(company)) = ? AND LOWER(TRIM(title)) = ?
                    ORDER BY CASE WHEN COALESCE(cv_path, '') != '' THEN 0 ELSE 1 END, id DESC
                    """,
                    (norm_c, norm_t),
                ).fetchall()
                for cand in candidates:
                    if _urls_compatible_for_dedup(str(cand["url"] or ""), url):
                        return dict(cand)
        return None

    def upsert_job(self, payload: dict[str, Any]) -> tuple[int, bool]:
        """Insert or update a job by dedup_key or compatible (company, title). Returns (job_id, is_new)."""
        company = str(payload.get("company", "Unknown"))
        title = str(payload.get("title", "Unknown Role"))
        external_id = str(payload.get("external_id", ""))
        url = str(payload.get("url", ""))
        explicit_key = payload.get("dedup_key")
        dedup_key = explicit_key or make_dedup_key(company, title, external_id, url)
        jd_text = str(payload.get("jd_text", ""))
        posted_date = str(payload.get("posted_date", today_date_str()))
        discovery_date = str(payload.get("discovery_date") or "").strip()
        expiry_date = str(payload.get("expiry_date") or _extract_expiry_date(posted_date, jd_text))
        has_status = "status" in payload and bool(str(payload.get("status") or "").strip())
        status_val = str(payload.get("status", "discovered")) if has_status else "discovered"
        applied_date = str(payload.get("applied_date") or "").strip()
        if not applied_date and status_val == "applied":
            applied_date = _extract_date_iso(posted_date) or today_date_str()
        jd_hash = hashlib.sha256(jd_text.encode("utf-8")).hexdigest()[:16] if jd_text else ""
        now = utc_now_iso()

        with self._connect() as conn:
            existing = conn.execute("SELECT * FROM jobs WHERE dedup_key = ?", (dedup_key,)).fetchone()
            if existing is None and not explicit_key and not external_id.strip():
                norm_c = " ".join(company.lower().strip().split())
                norm_t = " ".join(title.lower().strip().split())
                candidates = conn.execute(
                    """
                    SELECT * FROM jobs
                    WHERE LOWER(TRIM(company)) = ? AND LOWER(TRIM(title)) = ?
                    ORDER BY CASE WHEN COALESCE(cv_path, '') != '' THEN 0 ELSE 1 END, id DESC
                    """,
                    (norm_c, norm_t),
                ).fetchall()
                for cand in candidates:
                    if _urls_compatible_for_dedup(str(cand["url"] or ""), url):
                        existing = cand
                        break

            if existing is not None:
                ex = dict(existing)
                best_url = _pick_better_url(str(ex.get("url") or ""), url)
                incoming_portal = str(payload.get("portal") or "").strip()
                best_portal = incoming_portal if (best_url != ex.get("url") and incoming_portal) else (str(ex.get("portal") or "") or incoming_portal)
                best_location = str(payload.get("location") or "").strip() or str(ex.get("location") or "")
                inc_wm = str(payload.get("work_mode") or "").strip()
                best_wm = inc_wm if (inc_wm and inc_wm != "Unknown") else str(ex.get("work_mode") or "Unknown")
                inc_sal = str(payload.get("salary") or "").strip()
                best_sal = inc_sal if (inc_sal and inc_sal != "Undisclosed") else str(ex.get("salary") or "Undisclosed")
                best_posted = posted_date.strip() or str(ex.get("posted_date") or "")
                existing_jd = str(ex.get("jd_text") or "")
                if jd_text and (not existing_jd or len(jd_text) >= len(existing_jd)):
                    best_jd = jd_text
                    best_jd_hash = jd_hash
                else:
                    best_jd = existing_jd
                    best_jd_hash = str(ex.get("jd_hash") or "")
                decided = bool(ex.get("local_decision_at"))
                if decided:
                    payload = {k: v for k, v in payload.items() if k != "verdict"}
                    applied_date = ""
                best_status = status_val if has_status and not decided else str(ex.get("status") or "discovered")
                best_arch = str(payload.get("archetype") or "").strip() or str(ex.get("archetype") or "")

                new_key = str(ex["dedup_key"])
                if not explicit_key and best_url != ex.get("url"):
                    candidate_key = make_dedup_key(company, title, str(ex.get("external_id") or external_id), best_url)
                    conflict = conn.execute(
                        "SELECT id FROM jobs WHERE dedup_key = ? AND id != ?",
                        (candidate_key, ex["id"]),
                    ).fetchone()
                    if conflict is None:
                        new_key = candidate_key

                conn.execute(
                    """
                    UPDATE jobs SET
                        dedup_key = ?,
                        portal = ?,
                        url = ?,
                        location = ?,
                        work_mode = ?,
                        salary = ?,
                        posted_date = ?,
                        jd_text = ?,
                        jd_hash = ?,
                        verification_status = ?,
                        discovery_source = ?,
                        mcp_run_json = ?,
                        fit_score = ?,
                        fit_breakdown_json = ?,
                        watchouts_json = ?,
                        ats_collision_flag = ?,
                        ats_notes = ?,
                        verdict = ?,
                        status = ?,
                        archetype = ?,
                        discovery_date = CASE WHEN COALESCE(discovery_date, '') = '' AND ? != '' THEN ? ELSE discovery_date END,
                        expiry_date = CASE WHEN ? != '' THEN ? ELSE expiry_date END,
                        applied_date = CASE WHEN COALESCE(applied_date, '') = '' AND ? != '' THEN ? ELSE applied_date END,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        new_key,
                        best_portal,
                        best_url,
                        best_location,
                        best_wm,
                        best_sal,
                        best_posted,
                        best_jd,
                        best_jd_hash,
                        payload.get("verification_status", ex.get("verification_status", "Active")),
                        str(payload.get("discovery_source", ex.get("discovery_source", "native"))),
                        json.dumps(payload.get("mcp_run", json.loads(ex.get("mcp_run_json") or "{}"))),
                        float(payload.get("fit_score", ex.get("fit_score", 0.0))),
                        json.dumps(payload.get("fit_breakdown", json.loads(ex.get("fit_breakdown_json") or "{}"))),
                        json.dumps(payload.get("watchouts", json.loads(ex.get("watchouts_json") or "[]"))),
                        int(bool(payload.get("ats_collision_flag", ex.get("ats_collision_flag", False)))),
                        str(payload.get("ats_notes", ex.get("ats_notes", ""))),
                        payload.get("verdict", ex.get("verdict", "Hold")),
                        best_status,
                        best_arch,
                        discovery_date,
                        discovery_date,
                        expiry_date,
                        expiry_date,
                        applied_date,
                        applied_date,
                        now,
                        ex["id"],
                    ),
                )
                return int(ex["id"]), False

            cur = conn.execute(
                """
                INSERT INTO jobs (
                    dedup_key, external_id, portal, url, title, company, location,
                    work_mode, salary, posted_date, discovery_date, expiry_date, applied_date, jd_text, jd_hash,
                    verification_status, discovery_source, mcp_run_json, fit_score, fit_breakdown_json, watchouts_json,
                    ats_collision_flag, ats_notes, verdict, status, archetype,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dedup_key,
                    external_id,
                    str(payload.get("portal", "manual")),
                    url,
                    title,
                    company,
                    str(payload.get("location", "")),
                    str(payload.get("work_mode", "Unknown")),
                    str(payload.get("salary", "Undisclosed")),
                    posted_date,
                    discovery_date,
                    expiry_date,
                    applied_date,
                    jd_text,
                    jd_hash,
                    str(payload.get("verification_status", "Active")),
                    str(payload.get("discovery_source", "native")),
                    json.dumps(payload.get("mcp_run", {})),
                    float(payload.get("fit_score", 0.0)),
                    json.dumps(payload.get("fit_breakdown", {})),
                    json.dumps(payload.get("watchouts", [])),
                    int(bool(payload.get("ats_collision_flag", False))),
                    str(payload.get("ats_notes", "")),
                    str(payload.get("verdict", "Hold")),
                    status_val,
                    str(payload.get("archetype", "")),
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid), True

    def deduplicate_existing_jobs(self) -> int:
        """Merge compatible duplicate (company, title) rows while preserving staged artifacts and FKs."""
        merged_count = 0
        with self._connect() as conn:
            dup_groups = conn.execute(
                """
                SELECT LOWER(TRIM(company)) AS nc, LOWER(TRIM(title)) AS nt
                FROM jobs
                GROUP BY nc, nt
                HAVING COUNT(*) > 1
                """
            ).fetchall()

            for grp in dup_groups:
                rows = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT * FROM jobs WHERE LOWER(TRIM(company)) = ? AND LOWER(TRIM(title)) = ? ORDER BY id ASC",
                        (grp["nc"], grp["nt"]),
                    ).fetchall()
                ]
                clusters: list[list[dict[str, Any]]] = []
                for row in rows:
                    placed = False
                    for cluster in clusters:
                        if all(_urls_compatible_for_dedup(str(row.get("url") or ""), str(m.get("url") or "")) for m in cluster):
                            cluster.append(row)
                            placed = True
                            break
                    if not placed:
                        clusters.append([row])

                for cluster in clusters:
                    if len(cluster) < 2:
                        continue
                    survivor = max(
                        cluster,
                        key=lambda r: (
                            1 if str(r.get("cv_path") or "").strip() else 0,
                            1 if str(r.get("cover_letter_path") or "").strip() else 0,
                            1 if str(r.get("status") or "") == "applied" else 0,
                            1 if str(r.get("verification_status") or "") == "Imported from Tracker" else 0,
                            int(r["id"]),
                        ),
                    )
                    losers = [r for r in cluster if r["id"] != survivor["id"]]
                    latest_tracker = max(
                        (r for r in cluster if str(r.get("verification_status") or "") == "Imported from Tracker"),
                        key=lambda r: int(r["id"]),
                        default=None,
                    )
                    newest = max(cluster, key=lambda r: int(r["id"]))

                    merged_cv = next((str(r["cv_path"]) for r in sorted(cluster, key=lambda x: int(x["id"])) if str(r.get("cv_path") or "").strip()), "")
                    merged_cl = next((str(r["cover_letter_path"]) for r in sorted(cluster, key=lambda x: int(x["id"])) if str(r.get("cover_letter_path") or "").strip()), "")
                    merged_audit = next((str(r["audit_notes_path"]) for r in sorted(cluster, key=lambda x: int(x["id"])) if str(r.get("audit_notes_path") or "").strip()), "")
                    merged_df = next((str(r["drive_folder_url"]) for r in cluster if str(r.get("drive_folder_url") or "").strip()), "")
                    merged_dcv = next((str(r["drive_cv_url"]) for r in cluster if str(r.get("drive_cv_url") or "").strip()), "")
                    merged_dcl = next((str(r["drive_cl_url"]) for r in cluster if str(r.get("drive_cl_url") or "").strip()), "")

                    best_url = ""
                    best_portal = str(survivor.get("portal") or "")
                    for r in cluster:
                        cand_url = _pick_better_url(best_url, str(r.get("url") or ""))
                        if cand_url != best_url:
                            best_url = cand_url
                            if str(r.get("portal") or "").strip():
                                best_portal = str(r["portal"])

                    disc_dates = sorted(
                        {
                            d
                            for r in cluster
                            for d in (
                                str(r.get("discovery_date") or "").strip(),
                                _extract_date_iso(str(r.get("posted_date") or "")) or "",
                            )
                            if d
                        }
                    )
                    best_disc = next((str(r.get("discovery_date") or "").strip() for r in cluster if str(r.get("discovery_date") or "").strip()), "") or (disc_dates[0] if disc_dates else "")
                    best_salary = next(
                        (str(r["salary"]) for r in cluster if str(r.get("salary") or "").strip() not in ("", "Undisclosed")),
                        str(survivor.get("salary") or "Undisclosed"),
                    )
                    best_loc = next((str(r["location"]) for r in reversed(cluster) if str(r.get("location") or "").strip()), "")
                    best_wm = next((str(r["work_mode"]) for r in reversed(cluster) if str(r.get("work_mode") or "").strip() not in ("", "Unknown")), str(survivor.get("work_mode") or "Unknown"))
                    best_jd = max((str(r.get("jd_text") or "") for r in cluster), key=len)
                    best_jd_hash = hashlib.sha256(best_jd.encode("utf-8")).hexdigest()[:16] if best_jd else ""
                    best_applied_date = next((str(r["applied_date"]) for r in cluster if str(r.get("applied_date") or "").strip()), "")

                    decided_rows = [r for r in cluster if r.get("local_decision_at")]
                    latest_decision = max(decided_rows, key=lambda r: str(r["local_decision_at"]), default=None)
                    if latest_decision is not None:
                        best_status = str(latest_decision["status"])
                        best_verdict = str(latest_decision["verdict"])
                    elif any(str(r.get("status") or "") == "applied" for r in cluster):
                        best_status = "applied"
                        best_verdict = next((str(r["verdict"]) for r in cluster if str(r.get("status") or "") == "applied"), str(survivor.get("verdict") or "Apply (High Priority)"))
                    elif latest_tracker is not None:
                        best_status = str(latest_tracker["status"])
                        best_verdict = str(latest_tracker["verdict"])
                    else:
                        best_status = str(newest["status"])
                        best_verdict = str(newest["verdict"])

                    sid = int(survivor["id"])
                    if latest_decision is not None:
                        conn.execute(
                            "UPDATE jobs SET local_decision_at = ? WHERE id = ?",
                            (latest_decision["local_decision_at"], sid),
                        )
                    for loser in losers:
                        lid = int(loser["id"])
                        for tbl in ("review_loops", "token_telemetry", "batch_run_items", "step_runs"):
                            conn.execute(f"UPDATE {tbl} SET job_id = ? WHERE job_id = ?", (sid, lid))
                        conn.execute("DELETE FROM jobs WHERE id = ?", (lid,))
                        merged_count += 1

                    cand_key = make_dedup_key(str(survivor["company"]), str(survivor["title"]), str(survivor.get("external_id") or ""), best_url)
                    conflict = conn.execute("SELECT id FROM jobs WHERE dedup_key = ? AND id != ?", (cand_key, sid)).fetchone()
                    final_key = str(survivor["dedup_key"]) if conflict is not None else cand_key
                    conn.execute(
                        """
                        UPDATE jobs SET
                            dedup_key = ?, portal = ?, url = ?, location = ?, work_mode = ?, salary = ?,
                            discovery_date = ?, applied_date = ?, jd_text = ?, jd_hash = ?,
                            status = ?, verdict = ?,
                            cv_path = ?, cover_letter_path = ?, audit_notes_path = ?,
                            drive_folder_url = ?, drive_cv_url = ?, drive_cl_url = ?,
                            tracker_synced = CASE WHEN ? != '' OR tracker_synced = 1 THEN 1 ELSE 0 END,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            final_key,
                            best_portal,
                            best_url,
                            best_loc,
                            best_wm,
                            best_salary,
                            best_disc,
                            best_applied_date,
                            best_jd,
                            best_jd_hash,
                            best_status,
                            best_verdict,
                            merged_cv,
                            merged_cl,
                            merged_audit,
                            merged_df,
                            merged_dcv,
                            merged_dcl,
                            best_status if latest_tracker is not None else "",
                            utc_now_iso(),
                            sid,
                        ),
                    )
        return merged_count

    def count_company_active_reqs(self, company: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM jobs WHERE LOWER(company) = LOWER(?) AND status != 'discarded'",
                (company.strip(),),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def get_job(self, job_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return self._hydrate_job(row) if row else None

    def list_jobs(self, status: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM jobs WHERE status = ? ORDER BY id DESC",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM jobs ORDER BY id DESC").fetchall()

        hydrated = [self._hydrate_job(r) for r in rows]

        def sort_key(job: dict[str, Any]) -> tuple[int, int, int, float, int]:
            days = job.get("days_to_expiry")
            disc_ord = _date_ordinal_or_zero(str(job.get("discovery_date", "")))
            fit = float(job.get("fit_score", 0.0) or 0.0)
            jid = int(job.get("id", 0) or 0)
            if isinstance(days, int) and days >= 0:
                return (0, days, -disc_ord, -fit, -jid)
            if days is None:
                return (1, 0, -disc_ord, -fit, -jid)
            return (2, -int(days), -disc_ord, -fit, -jid)

        hydrated.sort(key=sort_key)
        return hydrated[:limit]

    def _hydrate_job(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["fit_breakdown"] = json.loads(d.pop("fit_breakdown_json", "{}") or "{}")
        d["watchouts"] = json.loads(d.pop("watchouts_json", "[]") or "[]")
        d["mcp_run"] = json.loads(d.pop("mcp_run_json", "{}") or "{}")
        d["discovery_source"] = str(d.get("discovery_source") or "native")
        d["ats_collision_flag"] = bool(d.get("ats_collision_flag"))
        d["tracker_synced"] = bool(d.get("tracker_synced"))

        stored_disc = str(d.get("discovery_date") or "").strip()
        ver_status = str(d.get("verification_status", "") or "")
        posted = str(d.get("posted_date", "") or "")
        created_date = str(d.get("created_at", "") or "")[:10]
        if stored_disc:
            discovery_date = stored_disc
        elif ver_status.startswith("Imported from "):
            discovery_date = _extract_date_iso(posted) or created_date
        else:
            discovery_date = created_date or _extract_date_iso(posted) or ""
        d["discovery_date"] = discovery_date

        expiry_date = str(d.get("expiry_date") or "").strip() or _extract_expiry_date(
            posted, str(d.get("jd_text", "") or "")
        )
        d["expiry_date"] = expiry_date
        today_ord = _date_ordinal_or_zero(today_date_str())
        exp_ord = _date_ordinal_or_zero(expiry_date) if expiry_date else 0
        d["days_to_expiry"] = (exp_ord - today_ord) if (expiry_date and exp_ord and today_ord) else None

        applied_date = str(d.get("applied_date") or "").strip()
        d["applied_date"] = applied_date
        app_ord = _date_ordinal_or_zero(applied_date) if applied_date else 0
        d["days_since_applied"] = (
            (today_ord - app_ord) if (d.get("status") == "applied" and applied_date and app_ord and today_ord) else None
        )

        cat, _ = _categorize_channel(str(d.get("portal", "manual")), str(d.get("url", "")))
        d["channel_category"] = cat
        return d

    def update_job_fields(self, job_id: int, **fields: Any) -> None:
        if not fields:
            return
        stamp_if_empty = False
        if fields.get("status") == "applied" and "applied_date" not in fields:
            stamp_if_empty = True
        fields["updated_at"] = utc_now_iso()
        set_parts = [f"{k} = ?" for k in fields]
        vals = list(fields.values())
        if stamp_if_empty:
            set_parts.append("applied_date = CASE WHEN COALESCE(applied_date, '') = '' THEN ? ELSE applied_date END")
            vals.append(today_date_str())
        cols = ", ".join(set_parts)
        vals.append(job_id)
        with self._connect() as conn:
            conn.execute(f"UPDATE jobs SET {cols} WHERE id = ?", vals)

    def delete_job(self, job_id: int) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT id FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                return False
            for table in ("review_loops", "token_telemetry", "batch_run_items", "step_runs"):
                conn.execute(f"DELETE FROM {table} WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            return True

    def add_review_loop(
        self,
        job_id: int,
        loop_number: int,
        score: float,
        passed: bool,
        dimensions: dict[str, Any],
        findings: list[str],
        advisor_escalated: bool = False,
        advisor_notes: str = "",
        audit_notes_md: str = "",
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO review_loops (
                    job_id, loop_number, score, passed, dimensions_json,
                    findings_json, advisor_escalated, advisor_notes, audit_notes_md, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    loop_number,
                    score,
                    int(passed),
                    json.dumps(dimensions),
                    json.dumps(findings),
                    int(advisor_escalated),
                    advisor_notes,
                    audit_notes_md,
                    utc_now_iso(),
                ),
            )
            return int(cur.lastrowid)

    def get_review_loops(self, job_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM review_loops WHERE job_id = ? ORDER BY loop_number ASC, id ASC",
                (job_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["dimensions"] = json.loads(d.pop("dimensions_json", "{}") or "{}")
                d["findings"] = json.loads(d.pop("findings_json", "[]") or "[]")
                d["passed"] = bool(d["passed"])
                d["advisor_escalated"] = bool(d["advisor_escalated"])
                out.append(d)
            return out

    def log_step_run(self, step: str, status: str, summary: str = "", job_id: int | None = None) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO step_runs (job_id, step, status, summary, created_at) VALUES (?, ?, ?, ?, ?)",
                (job_id, step, status, summary, utc_now_iso()),
            )

    def get_recent_step_runs(self, limit: int = 12) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT s.id, s.job_id, s.step, s.status, s.summary, s.created_at,
                       j.company, j.title
                FROM step_runs s
                LEFT JOIN jobs j ON j.id = s.job_id
                ORDER BY s.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def log_telemetry(
        self,
        step: str,
        tier: str,
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        status: str,
        fallback_used: bool = False,
        fallback_from: str = "",
        cost_usd: float = 0.0,
        budget_downgraded: bool = False,
        latency_ms: int = 0,
        error_reason: str = "",
        job_id: int | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO token_telemetry (
                    job_id, step, tier, provider, model, fallback_used, fallback_from,
                    input_tokens, output_tokens, cost_usd, budget_downgraded,
                    latency_ms, status, error_reason, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    step,
                    tier,
                    provider,
                    model,
                    int(fallback_used),
                    fallback_from,
                    input_tokens,
                    output_tokens,
                    round(float(cost_usd), 6),
                    int(budget_downgraded),
                    latency_ms,
                    status,
                    error_reason,
                    utc_now_iso(),
                ),
            )

    def get_job_token_usage(self, job_id: int) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens,
                    COALESCE(SUM(cost_usd), 0.0) AS cost_usd
                FROM token_telemetry WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()
            return {
                "tokens": int(row["tokens"]) if row else 0,
                "cost_usd": round(float(row["cost_usd"]), 6) if row else 0.0,
            }

    def get_budget_status(self, budget_cfg: Any) -> dict[str, Any]:
        today_prefix = today_date_str()
        month_prefix = today_prefix[:7]
        with self._connect() as conn:
            t_row = conn.execute(
                """
                SELECT
                    COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens,
                    COALESCE(SUM(cost_usd), 0.0) AS cost_usd
                FROM token_telemetry WHERE created_at LIKE ?
                """,
                (f"{today_prefix}%",),
            ).fetchone()
            m_row = conn.execute(
                """
                SELECT
                    COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens,
                    COALESCE(SUM(cost_usd), 0.0) AS cost_usd
                FROM token_telemetry WHERE created_at LIKE ?
                """,
                (f"{month_prefix}%",),
            ).fetchone()
        today_usd = round(float(t_row["cost_usd"]), 4) if t_row else 0.0
        month_usd = round(float(m_row["cost_usd"]), 4) if m_row else 0.0
        daily_cap = max(0.0001, float(budget_cfg.daily_usd_cap))
        monthly_cap = max(0.0001, float(budget_cfg.monthly_usd_cap))
        daily_pct = today_usd / daily_cap if budget_cfg.daily_usd_cap > 0 else 1.0
        monthly_pct = month_usd / monthly_cap if budget_cfg.monthly_usd_cap > 0 else 1.0
        max_ratio = max(daily_pct, monthly_pct)
        return {
            "enabled": bool(budget_cfg.enabled),
            "today_usd": today_usd,
            "month_usd": month_usd,
            "today_tokens": int(t_row["tokens"]) if t_row else 0,
            "month_tokens": int(m_row["tokens"]) if m_row else 0,
            "daily_usd_cap": float(budget_cfg.daily_usd_cap),
            "monthly_usd_cap": float(budget_cfg.monthly_usd_cap),
            "max_tokens_per_job": int(budget_cfg.max_tokens_per_job),
            "soft_downgrade_pct": float(budget_cfg.soft_downgrade_pct),
            "hard_stop_at_cap": bool(budget_cfg.hard_stop_at_cap),
            "daily_pct": round(daily_pct * 100.0, 1),
            "monthly_pct": round(monthly_pct * 100.0, 1),
            "soft_downgrade_active": bool(budget_cfg.enabled and max_ratio >= float(budget_cfg.soft_downgrade_pct)),
            "hard_cap_reached": bool(budget_cfg.enabled and budget_cfg.hard_stop_at_cap and max_ratio >= 1.0),
        }

    def get_telemetry_summary(self) -> dict[str, Any]:
        today_prefix = today_date_str()
        with self._connect() as conn:
            totals = conn.execute(
                """
                SELECT
                    COUNT(*) AS calls,
                    COALESCE(SUM(input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(output_tokens), 0) AS output_tokens,
                    COALESCE(SUM(cost_usd), 0.0) AS cost_usd,
                    COALESCE(SUM(budget_downgraded), 0) AS downgraded_calls,
                    COALESCE(SUM(fallback_used), 0) AS fallback_triggers
                FROM token_telemetry
                """
            ).fetchone()
            today_totals = conn.execute(
                """
                SELECT
                    COUNT(*) AS calls,
                    COALESCE(SUM(input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(output_tokens), 0) AS output_tokens,
                    COALESCE(SUM(cost_usd), 0.0) AS cost_usd,
                    COALESCE(SUM(budget_downgraded), 0) AS downgraded_calls,
                    COALESCE(SUM(fallback_used), 0) AS fallback_triggers
                FROM token_telemetry WHERE created_at LIKE ?
                """,
                (f"{today_prefix}%",),
            ).fetchone()
            by_step = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT step, tier,
                        COUNT(*) AS calls,
                        COALESCE(SUM(input_tokens), 0) AS input_tokens,
                        COALESCE(SUM(output_tokens), 0) AS output_tokens,
                        COALESCE(SUM(cost_usd), 0.0) AS cost_usd,
                        COALESCE(SUM(fallback_used), 0) AS fallback_triggers
                    FROM token_telemetry GROUP BY step, tier ORDER BY step
                    """
                ).fetchall()
            ]
            recent = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM token_telemetry ORDER BY id DESC LIMIT 20"
                ).fetchall()
            ]
            return {
                "cumulative": dict(totals) if totals else {},
                "today": dict(today_totals) if today_totals else {},
                "by_step_tier": by_step,
                "recent": recent,
            }

    def query_telemetry(
        self,
        *,
        job_id: int | None = None,
        step: str | None = None,
        provider: str | None = None,
        tier: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Filterable telemetry query using parameterized SQL."""
        clauses: list[str] = []
        params: list[Any] = []
        if job_id is not None:
            clauses.append("job_id = ?")
            params.append(job_id)
        if step:
            clauses.append("step = ?")
            params.append(step)
        if provider:
            clauses.append("provider = ?")
            params.append(provider)
        if tier:
            clauses.append("tier = ?")
            params.append(tier)
        if date_from:
            clauses.append("substr(created_at, 1, 10) >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("substr(created_at, 1, 10) <= ?")
            params.append(date_to)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, 1000)))
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM token_telemetry {where} ORDER BY id DESC LIMIT ?",
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_today_snapshot(self) -> dict[str, Any]:
        today_prefix = today_date_str()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, title, company, portal, url, status, verdict, posted_date, discovery_date,
                       applied_date, verification_status, tracker_synced, created_at, updated_at
                FROM jobs
                """
            ).fetchall()
            ready_links = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT id, title, company, url, drive_folder_url, status, fit_score
                    FROM jobs
                    WHERE status IN ('ready_to_sync', 'synced', 'prefilled_awaiting_submit')
                    ORDER BY id DESC LIMIT 10
                    """
                ).fetchall()
            ]

        total_identified = len(rows)
        identified_today = 0
        pending_approvals = 0
        in_review = 0
        synced_today = 0
        applied_today = 0
        applied_date_counts: dict[str, int] = {}
        follow_up_queue: list[dict[str, Any]] = []
        today_ord = _date_ordinal_or_zero(today_prefix)

        for r in rows:
            st = str(r["status"] or "")
            verdict = str(r["verdict"] or "")
            ver_status = str(r["verification_status"] or "")
            stored_disc = str(r["discovery_date"] or "").strip()
            norm_posted = _extract_date_iso(str(r["posted_date"] or ""))
            disc_date = stored_disc or norm_posted
            created_today = str(r["created_at"] or "").startswith(today_prefix)
            updated_today = str(r["updated_at"] or "").startswith(today_prefix)
            is_imported = ver_status.startswith("Imported from ")

            if is_imported:
                if disc_date == today_prefix:
                    identified_today += 1
            elif created_today or disc_date == today_prefix:
                identified_today += 1

            if st == "discovered" and verdict.startswith("Apply"):
                pending_approvals += 1
            if st in ("drafted", "review_failed"):
                in_review += 1
            if int(r["tracker_synced"] or 0) == 1:
                if is_imported:
                    if norm_posted == today_prefix:
                        synced_today += 1
                elif updated_today:
                    synced_today += 1

            if st == "applied":
                app_date = str(r["applied_date"] or "").strip()
                if app_date == today_prefix:
                    applied_today += 1
                if app_date:
                    applied_date_counts[app_date] = applied_date_counts.get(app_date, 0) + 1
                    app_ord = _date_ordinal_or_zero(app_date)
                    days_ago = (today_ord - app_ord) if (app_ord and today_ord) else 0
                    if days_ago >= 7:
                        follow_up_queue.append(
                            {
                                "id": int(r["id"]),
                                "company": str(r["company"] or ""),
                                "title": str(r["title"] or ""),
                                "portal": str(r["portal"] or ""),
                                "url": str(r["url"] or ""),
                                "applied_date": app_date,
                                "days_since_applied": days_ago,
                            }
                        )

        follow_up_queue.sort(key=lambda x: (-x["days_since_applied"], x["company"]))
        applied_by_date = [
            {"date": d, "count": cnt}
            for d, cnt in sorted(applied_date_counts.items(), key=lambda kv: kv[0], reverse=True)
        ]

        return {
            "date": today_prefix,
            "total_identified": total_identified,
            "identified_today": identified_today,
            "discovered_today": identified_today,
            "pending_approvals": pending_approvals,
            "in_recruiter_review": in_review,
            "synced_today": synced_today,
            "applied_today": applied_today,
            "follow_ups_due_count": len(follow_up_queue),
            "follow_up_queue": follow_up_queue[:200],
            "applied_by_date": applied_by_date[:14],
            "ready_to_apply_links": ready_links,
        }

    def get_funnel_metrics(self) -> dict[str, Any]:
        with self._connect() as conn:
            all_jobs = [dict(r) for r in conn.execute("SELECT * FROM jobs").fetchall()]
        total = len(all_jobs)
        by_status = {
            "discovered": 0,
            "approved": 0,
            "drafted": 0,
            "review_failed": 0,
            "ready_to_sync": 0,
            "synced": 0,
            "prefilled_awaiting_submit": 0,
            "applied": 0,
            "hold": 0,
            "discarded": 0,
        }
        work_modes = {"Remote": 0, "Gurugram": 0, "Delhi": 0, "Noida": 0, "Other": 0}
        cat_buckets: dict[str, dict[str, Any]] = {}
        for j in all_jobs:
            st = j.get("status", "discovered")
            by_status[st] = by_status.get(st, 0) + 1
            wm = j.get("work_mode", "Other")
            if wm in work_modes:
                work_modes[wm] += 1
            else:
                work_modes["Other"] += 1

            cat, sub = _categorize_channel(str(j.get("portal", "manual")), str(j.get("url", "")))
            bucket = _bucket_status(st)
            entry = cat_buckets.setdefault(
                cat,
                {
                    "channel": cat,
                    "total": 0,
                    "applied": 0,
                    "ready_to_apply": 0,
                    "decision_pending": 0,
                    "discarded": 0,
                    "_subs": {},
                },
            )
            entry["total"] += 1
            entry[bucket] += 1
            sub_entry = entry["_subs"].setdefault(
                sub,
                {
                    "name": sub,
                    "total": 0,
                    "applied": 0,
                    "ready_to_apply": 0,
                    "decision_pending": 0,
                    "discarded": 0,
                },
            )
            sub_entry["total"] += 1
            sub_entry[bucket] += 1

        hierarchy: list[dict[str, Any]] = []
        channels: dict[str, int] = {}
        for item in sorted(cat_buckets.values(), key=lambda x: (-x["total"], x["channel"])):
            subs = sorted(item.pop("_subs").values(), key=lambda s: (-s["total"], s["name"]))
            item["subchannels"] = subs
            hierarchy.append(item)
            channels[item["channel"]] = item["total"]

        ready_to_apply = by_status["ready_to_sync"] + by_status["synced"] + by_status["prefilled_awaiting_submit"]
        decision_pending = by_status["discovered"] + by_status["approved"] + by_status["drafted"] + by_status["review_failed"] + by_status["hold"]
        return {
            "total_surfaced": total,
            "applied": by_status["applied"],
            "ready_to_apply": ready_to_apply,
            "decision_pending": decision_pending,
            "discarded": by_status["discarded"],
            "by_status": by_status,
            "work_mode_split": work_modes,
            "channel_yield": channels,
            "channel_hierarchy": hierarchy,
        }

    def create_batch_run(
        self,
        items: list[dict[str, Any]],
        *,
        stages: str,
        auto_revise: bool,
        audit_only: bool,
        auto_sync: bool,
    ) -> dict[str, Any]:
        """Persist a new Phase B batch run and its queued items."""
        now = utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO batch_runs (
                    stages, auto_revise, audit_only, auto_sync, status, cancel_requested, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'queued', 0, ?, ?)
                """,
                (stages, int(auto_revise), int(audit_only), int(auto_sync), now, now),
            )
            batch_id = int(cur.lastrowid)
            for it in items:
                conn.execute(
                    """
                    INSERT INTO batch_run_items (
                        batch_id, job_id, company, title, archetype, state, stage_detail, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 'queued', 'Waiting in sequential queue', ?)
                    """,
                    (
                        batch_id,
                        int(it["job_id"]),
                        str(it.get("company", "")),
                        str(it.get("title", "")),
                        str(it.get("archetype", "")),
                        now,
                    ),
                )
        return self.get_batch_run(batch_id) or {}

    def update_batch_run(self, batch_id: int, **fields: Any) -> None:
        allowed = {"status", "cancel_requested"}
        clean = {k: v for k, v in fields.items() if k in allowed}
        if not clean:
            return
        clean["updated_at"] = utc_now_iso()
        assignments = ", ".join(f"{k} = ?" for k in clean)
        with self._connect() as conn:
            conn.execute(f"UPDATE batch_runs SET {assignments} WHERE id = ?", [*clean.values(), batch_id])

    def update_batch_run_item(self, batch_id: int, job_id: int, **fields: Any) -> None:
        allowed = {"state", "stage_detail", "score", "passed", "synced", "error", "archetype"}
        clean = {k: v for k, v in fields.items() if k in allowed}
        if not clean:
            return
        clean["updated_at"] = utc_now_iso()
        assignments = ", ".join(f"{k} = ?" for k in clean)
        with self._connect() as conn:
            conn.execute(
                f"UPDATE batch_run_items SET {assignments} WHERE batch_id = ? AND job_id = ?",
                [*clean.values(), batch_id, job_id],
            )
            conn.execute("UPDATE batch_runs SET updated_at = ? WHERE id = ?", (clean["updated_at"], batch_id))

    def mark_queued_items_halted(self, batch_id: int, reason: str) -> None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE batch_run_items
                SET state = 'halted', stage_detail = ?, updated_at = ?
                WHERE batch_id = ? AND state = 'queued'
                """,
                (reason, now, batch_id),
            )
            conn.execute("UPDATE batch_runs SET updated_at = ? WHERE id = ?", (now, batch_id))

    def request_batch_cancel(self, batch_id: int) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                "UPDATE batch_runs SET cancel_requested = 1, updated_at = ? WHERE id = ?",
                (now, batch_id),
            )
        return self.get_batch_run(batch_id)

    def _hydrate_batch(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        batch = dict(row)
        batch["auto_revise"] = bool(batch["auto_revise"])
        batch["audit_only"] = bool(batch["audit_only"])
        batch["auto_sync"] = bool(batch["auto_sync"])
        batch["cancel_requested"] = bool(batch["cancel_requested"])
        item_rows = conn.execute(
            "SELECT * FROM batch_run_items WHERE batch_id = ? ORDER BY id ASC",
            (batch["id"],),
        ).fetchall()
        items: list[dict[str, Any]] = []
        for ir in item_rows:
            d = dict(ir)
            d["passed"] = None if d["passed"] is None else bool(d["passed"])
            d["synced"] = bool(d["synced"])
            items.append(d)
        batch["items"] = items
        return batch

    def get_batch_run(self, batch_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM batch_runs WHERE id = ?", (batch_id,)).fetchone()
            if not row:
                return None
            return self._hydrate_batch(conn, row)

    def get_latest_batch_run(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM batch_runs ORDER BY id DESC LIMIT 1").fetchone()
            if not row:
                return None
            return self._hydrate_batch(conn, row)

    def get_active_batch_run(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM batch_runs WHERE status IN ('queued', 'running') ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if not row:
                return None
            return self._hydrate_batch(conn, row)
