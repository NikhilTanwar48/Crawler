from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.normalize import JobPosting


class JobStore:
    """SQLite persistence for job postings, cache, watchlist, saved searches, and budget."""

    def __init__(self, db_path: str | Path = "data/jobs.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS postings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    source_detail TEXT DEFAULT '',
                    job_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    city TEXT DEFAULT '',
                    location_raw TEXT DEFAULT '',
                    remote_flag INTEGER DEFAULT 0,
                    employment_type TEXT DEFAULT '',
                    role_family TEXT DEFAULT '',
                    posted_date TEXT,
                    valid_through TEXT,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    description_text TEXT DEFAULT '',
                    language_of_posting TEXT DEFAULT '',
                    german_level TEXT DEFAULT '',
                    english_ok INTEGER,
                    skills_required TEXT DEFAULT '[]',
                    skills_nice TEXT DEFAULT '[]',
                    posting_url TEXT NOT NULL,
                    apply_url TEXT DEFAULT '',
                    also_on TEXT DEFAULT '[]',
                    status_open TEXT DEFAULT 'unknown',
                    raw_json_path TEXT DEFAULT '',
                    app_status TEXT DEFAULT 'none',
                    app_note TEXT DEFAULT '',
                    app_date TEXT,
                    UNIQUE(source, job_id)
                );

                CREATE TABLE IF NOT EXISTS search_cache (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    query TEXT NOT NULL,
                    location TEXT NOT NULL,
                    source TEXT NOT NULL,
                    fetched_at TEXT NOT NULL,
                    result_count INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS budget_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    month_key TEXT NOT NULL,
                    source TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    estimated_usd REAL DEFAULT 0.0,
                    actual_usd REAL DEFAULT 0.0,
                    items_fetched INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS watchlist (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    company TEXT NOT NULL,
                    career_url TEXT NOT NULL UNIQUE,
                    last_checked TEXT,
                    last_new_count INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS saved_searches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    query TEXT NOT NULL,
                    location TEXT NOT NULL,
                    filters_json TEXT DEFAULT '{}',
                    last_run TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )

    def upsert_postings(self, postings: List[JobPosting]) -> tuple[int, int]:
        """Insert or update postings. Returns (inserted_count, updated_count)."""
        inserted = 0
        updated = 0
        now = datetime.utcnow().isoformat(timespec="seconds")
        with self._connect() as conn:
            for p in postings:
                existing = conn.execute(
                    "SELECT id, first_seen, app_status, app_note, app_date FROM postings WHERE source = ? AND job_id = ?",
                    (p.source, p.job_id),
                ).fetchone()
                if existing:
                    conn.execute(
                        """
                        UPDATE postings SET
                            source_detail=?, title=?, company=?, city=?, location_raw=?,
                            remote_flag=?, employment_type=?, role_family=?, posted_date=?,
                            valid_through=?, last_seen=?, description_text=?, language_of_posting=?,
                            german_level=?, english_ok=?, skills_required=?, skills_nice=?,
                            posting_url=?, apply_url=?, also_on=?, status_open=?, raw_json_path=?
                        WHERE id=?
                        """,
                        (
                            p.source_detail,
                            p.title,
                            p.company,
                            p.city,
                            p.location_raw,
                            int(p.remote_flag),
                            p.employment_type,
                            p.role_family,
                            p.posted_date,
                            p.valid_through,
                            now,
                            p.description_text,
                            p.language_of_posting,
                            p.german_level,
                            None if p.english_ok is None else int(p.english_ok),
                            json.dumps(p.skills_required),
                            json.dumps(p.skills_nice),
                            p.posting_url,
                            p.apply_url,
                            json.dumps(p.also_on),
                            p.status_open,
                            p.raw_json_path,
                            existing["id"],
                        ),
                    )
                    updated += 1
                else:
                    conn.execute(
                        """
                        INSERT INTO postings (
                            source, source_detail, job_id, title, company, city, location_raw,
                            remote_flag, employment_type, role_family, posted_date, valid_through,
                            first_seen, last_seen, description_text, language_of_posting,
                            german_level, english_ok, skills_required, skills_nice,
                            posting_url, apply_url, also_on, status_open, raw_json_path,
                            app_status, app_note, app_date
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            p.source,
                            p.source_detail,
                            p.job_id,
                            p.title,
                            p.company,
                            p.city,
                            p.location_raw,
                            int(p.remote_flag),
                            p.employment_type,
                            p.role_family,
                            p.posted_date,
                            p.valid_through,
                            p.first_seen or now,
                            p.last_seen or now,
                            p.description_text,
                            p.language_of_posting,
                            p.german_level,
                            None if p.english_ok is None else int(p.english_ok),
                            json.dumps(p.skills_required),
                            json.dumps(p.skills_nice),
                            p.posting_url,
                            p.apply_url,
                            json.dumps(p.also_on),
                            p.status_open,
                            p.raw_json_path,
                            p.app_status,
                            p.app_note,
                            p.app_date,
                        ),
                    )
                    inserted += 1
        return inserted, updated

    def _row_to_posting(self, row: sqlite3.Row) -> JobPosting:
        return JobPosting(
            source=row["source"],
            source_detail=row["source_detail"] or "",
            job_id=row["job_id"],
            title=row["title"],
            company=row["company"],
            city=row["city"] or "",
            location_raw=row["location_raw"] or "",
            remote_flag=bool(row["remote_flag"]),
            employment_type=row["employment_type"] or "",
            role_family=row["role_family"] or "",
            posted_date=row["posted_date"],
            valid_through=row["valid_through"],
            first_seen=row["first_seen"],
            last_seen=row["last_seen"],
            description_text=row["description_text"] or "",
            language_of_posting=row["language_of_posting"] or "",
            german_level=row["german_level"] or "",
            english_ok=None if row["english_ok"] is None else bool(row["english_ok"]),
            skills_required=json.loads(row["skills_required"] or "[]"),
            skills_nice=json.loads(row["skills_nice"] or "[]"),
            posting_url=row["posting_url"],
            apply_url=row["apply_url"] or "",
            also_on=json.loads(row["also_on"] or "[]"),
            status_open=row["status_open"] or "unknown",
            raw_json_path=row["raw_json_path"] or "",
            app_status=row["app_status"] or "none",
            app_note=row["app_note"] or "",
            app_date=row["app_date"],
        )

    def get_all_postings(self, exclude_hidden: bool = True) -> List[JobPosting]:
        query = "SELECT * FROM postings"
        if exclude_hidden:
            query += " WHERE app_status != 'hidden'"
        query += " ORDER BY posted_date DESC, first_seen DESC"
        with self._connect() as conn:
            rows = conn.execute(query).fetchall()
        return [self._row_to_posting(r) for r in rows]

    def count_postings(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM postings").fetchone()[0])

    def delete_by_source(self, source: str) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM postings WHERE source=?", (source,))
            return cur.rowcount

    def get_existing_urls(self) -> set[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT posting_url, apply_url FROM postings").fetchall()
        urls: set[str] = set()
        for r in rows:
            if r["posting_url"]:
                urls.add(r["posting_url"])
            if r["apply_url"]:
                urls.add(r["apply_url"])
        return urls

    def update_application_status(
        self, source: str, job_id: str, app_status: str, app_note: str = ""
    ) -> None:
        now = datetime.utcnow().strftime("%Y-%m-%d")
        with self._connect() as conn:
            conn.execute(
                "UPDATE postings SET app_status=?, app_note=?, app_date=? WHERE source=? AND job_id=?",
                (app_status, app_note, now, source, job_id),
            )

    def update_open_status(self, source: str, job_id: str, status_open: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE postings SET status_open=? WHERE source=? AND job_id=?",
                (status_open, source, job_id),
            )

    def record_search_cache(self, query: str, location: str, source: str, count: int) -> None:
        now = datetime.utcnow().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO search_cache (query, location, source, fetched_at, result_count) VALUES (?, ?, ?, ?, ?)",
                (query.lower().strip(), location.lower().strip(), source, now, count),
            )

    def has_recent_search(self, query: str, location: str, source: str, ttl_hours: int = 24) -> Optional[str]:
        cutoff = (datetime.utcnow() - timedelta(hours=ttl_hours)).isoformat(timespec="seconds")
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT fetched_at FROM search_cache
                WHERE query=? AND location=? AND source=? AND fetched_at >= ?
                ORDER BY fetched_at DESC LIMIT 1
                """,
                (query.lower().strip(), location.lower().strip(), source, cutoff),
            ).fetchone()
        return row["fetched_at"] if row else None

    def log_budget(self, source: str, actor_id: str, estimated_usd: float, actual_usd: float, items: int) -> None:
        now = datetime.utcnow().isoformat(timespec="seconds")
        month_key = datetime.utcnow().strftime("%Y-%m")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO budget_log (month_key, source, actor_id, estimated_usd, actual_usd, items_fetched, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (month_key, source, actor_id, estimated_usd, actual_usd, items, now),
            )

    def get_monthly_spend(self, month_key: Optional[str] = None) -> float:
        mk = month_key or datetime.utcnow().strftime("%Y-%m")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(actual_usd), 0.0) FROM budget_log WHERE month_key=?",
                (mk,),
            ).fetchone()
        return float(row[0])

    # Watchlist
    def add_watchlist(self, company: str, career_url: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO watchlist (company, career_url) VALUES (?, ?)",
                (company.strip(), career_url.strip()),
            )

    def get_watchlist(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM watchlist ORDER BY company").fetchall()
        return [dict(r) for r in rows]

    def update_watchlist_checked(self, career_url: str, new_count: int) -> None:
        now = datetime.utcnow().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                "UPDATE watchlist SET last_checked=?, last_new_count=? WHERE career_url=?",
                (now, new_count, career_url),
            )

    # Saved searches
    def save_search(self, name: str, query: str, location: str, filters: Dict[str, Any]) -> None:
        now = datetime.utcnow().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO saved_searches (name, query, location, filters_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (name, query, location, json.dumps(filters), now),
            )

    def get_saved_searches(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM saved_searches ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]
