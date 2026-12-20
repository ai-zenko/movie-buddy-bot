"""SQLite storage: what the user watched and how they liked it, free-form
preferences, and the current conversation with Claude."""

import hashlib
import json
import sqlite3
import time

STATUSES = ("loved", "liked", "ok", "disliked", "not_interested", "want_to_watch")

SCHEMA = """
CREATE TABLE IF NOT EXISTS titles (
    user_id   INTEGER NOT NULL,
    tmdb_id   INTEGER NOT NULL,
    kind      TEXT    NOT NULL,          -- movie | tv
    title     TEXT    NOT NULL,
    year      INTEGER,
    status    TEXT    NOT NULL,
    rating    INTEGER,                   -- 1..10, optional
    note      TEXT,
    updated   REAL    NOT NULL,
    PRIMARY KEY (user_id, tmdb_id, kind)
);
CREATE TABLE IF NOT EXISTS preferences (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id  INTEGER NOT NULL,
    text     TEXT    NOT NULL,
    created  REAL    NOT NULL
);
CREATE TABLE IF NOT EXISTS conversations (
    user_id   INTEGER PRIMARY KEY,
    messages  TEXT    NOT NULL,
    updated   REAL    NOT NULL
);
"""


class Store:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    # --- watched titles -------------------------------------------------
    def save_title(self, user_id: int, tmdb_id: int, kind: str, title: str,
                   year: int | None, status: str, rating: int | None,
                   note: str | None) -> None:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        if kind not in ("movie", "tv"):
            raise ValueError("kind must be 'movie' or 'tv'")
        if rating is not None and not 1 <= rating <= 10:
            raise ValueError("rating must be 1..10")
        if not tmdb_id:
            # No TMDB: a negative id derived from the title keeps one row per title.
            tmdb_id = -(int(hashlib.sha1(f"{title.lower().strip()}|{year}".encode()).hexdigest()[:12], 16))
        self.conn.execute(
            """INSERT INTO titles (user_id, tmdb_id, kind, title, year, status, rating, note, updated)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (user_id, tmdb_id, kind) DO UPDATE SET
                 title=excluded.title, year=excluded.year, status=excluded.status,
                 rating=COALESCE(excluded.rating, titles.rating),
                 note=COALESCE(excluded.note, titles.note), updated=excluded.updated""",
            (user_id, tmdb_id, kind, title, year, status, rating, note, time.time()),
        )
        self.conn.commit()

    def remove_title(self, user_id: int, tmdb_id: int, kind: str) -> bool:
        cur = self.conn.execute(
            "DELETE FROM titles WHERE user_id=? AND tmdb_id=? AND kind=?",
            (user_id, tmdb_id, kind),
        )
        self.conn.commit()
        return cur.rowcount > 0

    def titles(self, user_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT tmdb_id, kind, title, year, status, rating, note FROM titles "
            "WHERE user_id=? ORDER BY updated DESC",
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    # --- preferences ----------------------------------------------------
    def add_preference(self, user_id: int, text: str) -> int:
        cur = self.conn.execute(
            "INSERT INTO preferences (user_id, text, created) VALUES (?, ?, ?)",
            (user_id, text.strip(), time.time()),
        )
        self.conn.commit()
        return cur.lastrowid

    def remove_preference(self, user_id: int, pref_id: int) -> bool:
        cur = self.conn.execute(
            "DELETE FROM preferences WHERE user_id=? AND id=?", (user_id, pref_id)
        )
        self.conn.commit()
        return cur.rowcount > 0

    def preferences(self, user_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT id, text FROM preferences WHERE user_id=? ORDER BY id", (user_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    # --- conversation ---------------------------------------------------
    def load_conversation(self, user_id: int) -> list[dict]:
        row = self.conn.execute(
            "SELECT messages FROM conversations WHERE user_id=?", (user_id,)
        ).fetchone()
        return json.loads(row["messages"]) if row else []

    def save_conversation(self, user_id: int, messages: list[dict]) -> None:
        self.conn.execute(
            """INSERT INTO conversations (user_id, messages, updated) VALUES (?, ?, ?)
               ON CONFLICT (user_id) DO UPDATE SET messages=excluded.messages, updated=excluded.updated""",
            (user_id, json.dumps(messages, ensure_ascii=False), time.time()),
        )
        self.conn.commit()

    def clear_conversation(self, user_id: int) -> None:
        self.conn.execute("DELETE FROM conversations WHERE user_id=?", (user_id,))
        self.conn.commit()

    # --- profile summary for the model ----------------------------------
    def profile_text(self, user_id: int) -> str:
        titles = self.titles(user_id)
        prefs = self.preferences(user_id)
        if not titles and not prefs:
            return "Профіль порожній: користувач ще нічого не розповідав."
        lines = []
        if prefs:
            lines.append("Вподобання та обставини:")
            lines += [f"  [pref {p['id']}] {p['text']}" for p in prefs]
        by_status: dict[str, list[dict]] = {}
        for t in titles:
            by_status.setdefault(t["status"], []).append(t)
        for status in STATUSES:
            items = by_status.get(status)
            if not items:
                continue
            lines.append(f"{status}:")
            for t in items:
                extra = []
                if t["rating"]:
                    extra.append(f"оцінка {t['rating']}/10")
                if t["note"]:
                    extra.append(t["note"])
                year = f" ({t['year']})" if t["year"] else ""
                tail = f" — {'; '.join(extra)}" if extra else ""
                lines.append(f"  {t['kind']}:{t['tmdb_id']} {t['title']}{year}{tail}")
        return "\n".join(lines)
