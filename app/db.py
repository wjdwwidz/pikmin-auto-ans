"""문의 저장소 (SQLite 파일 하나: data/app.db).

문의 상태 흐름
  review 모드: drafting(AI 초안 작성 중) → review(관리자 검토 대기) → answered(승인·전송 완료)
               drafting → failed(초안 생성 실패, 관리자가 직접 작성하거나 다시 생성)
  auto 모드:   drafting → answered (answered_by='ai', 실패해도 안내 문구로 answered)
"""
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(os.environ.get("APP_DB") or Path(__file__).resolve().parent.parent / "data" / "app.db")


def _conn():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init():
    with _conn() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS inquiries (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id   TEXT NOT NULL,
                category     TEXT NOT NULL,
                question     TEXT NOT NULL,
                state        TEXT NOT NULL DEFAULT 'drafting',
                ai_result    TEXT,
                ai_error     TEXT,
                final_answer TEXT,
                created_at   TEXT NOT NULL,
                answered_at  TEXT
            )""")
        cols = {r[1] for r in con.execute("PRAGMA table_info(inquiries)")}
        if "answered_by" not in cols:  # 기존 DB 호환: 누가 답했는지 (ai / admin)
            con.execute("ALTER TABLE inquiries ADD COLUMN answered_by TEXT")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _row(r):
    d = dict(r)
    d["ai_result"] = json.loads(d["ai_result"]) if d["ai_result"] else None
    return d


def create(session_id: str, category: str, question: str) -> int:
    with _conn() as con:
        cur = con.execute(
            "INSERT INTO inquiries (session_id, category, question, created_at) VALUES (?,?,?,?)",
            (session_id, category, question, _now()))
        return cur.lastrowid


def get(inquiry_id: int):
    with _conn() as con:
        r = con.execute("SELECT * FROM inquiries WHERE id=?", (inquiry_id,)).fetchone()
        return _row(r) if r else None


def set_draft(inquiry_id: int, result: dict):
    with _conn() as con:
        con.execute("UPDATE inquiries SET state='review', ai_result=?, ai_error=NULL WHERE id=?",
                    (json.dumps(result, ensure_ascii=False), inquiry_id))


def set_failed(inquiry_id: int, error: str):
    with _conn() as con:
        con.execute("UPDATE inquiries SET state='failed', ai_error=? WHERE id=?", (error, inquiry_id))


def set_drafting(inquiry_id: int):
    with _conn() as con:
        con.execute("UPDATE inquiries SET state='drafting', ai_error=NULL WHERE id=?", (inquiry_id,))


def approve(inquiry_id: int, answer: str, by: str = "admin"):
    with _conn() as con:
        con.execute("UPDATE inquiries SET state='answered', final_answer=?, answered_at=?, answered_by=? WHERE id=?",
                    (answer, _now(), by, inquiry_id))


def by_session(session_id: str):
    with _conn() as con:
        rows = con.execute("SELECT * FROM inquiries WHERE session_id=? ORDER BY id", (session_id,)).fetchall()
        return [_row(r) for r in rows]


def history(session_id: str, before_id: int):
    """같은 고객의 이전 대화 중 답변이 끝난 것만 (문의, 최종 답변)."""
    with _conn() as con:
        rows = con.execute(
            "SELECT question, final_answer FROM inquiries "
            "WHERE session_id=? AND id<? AND state='answered' ORDER BY id", (session_id, before_id)).fetchall()
        return [(r["question"], r["final_answer"]) for r in rows]


def all_for_admin():
    with _conn() as con:
        rows = con.execute(
            "SELECT * FROM inquiries ORDER BY CASE state WHEN 'answered' THEN 1 ELSE 0 END, id DESC").fetchall()
        return [_row(r) for r in rows]
