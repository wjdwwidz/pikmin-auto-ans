"""평가 결과 저장소 (로컬 전용 SQLite).

- 파일: EVAL_DB 경로, 기본 data/eval.db (Git 제외). 고객 문의 DB(app.db·PostgreSQL)와 분리한다.
- 평가는 로컬에서만 돌린다. 배포 서버(Railway)에는 이 파일이 없다.
- eval_runs      : 실행 1회 × 모델 1개 (eval/results/eval-<stamp>.json 하나에 모델이 여럿일 수 있음)
- eval_answers   : 실행의 문항별 답변. 그때의 기대값(정답 세트)을 함께 저장한다.
- eval_judgments : '내용' 판정 O/△/X. judge = 판정자 (사람 / claude-opus-5-5 / gpt-4.1 ...)
기준: 평가 결과의 기준은 이 DB다. Google 시트 '모델 평가' 탭은 레거시 기록.
"""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("EVAL_DB") or ROOT / "data" / "eval.db")
VERDICTS = ("O", "△", "X")
HUMAN = "사람"

SCHEMA = """
CREATE TABLE IF NOT EXISTS eval_runs (
  id INTEGER PRIMARY KEY,
  stamp TEXT NOT NULL,            -- 실행 시각 (결과 파일 이름)
  model TEXT NOT NULL,            -- 예) gpt-4.1-mini, gpt-5-mini@low
  question_set TEXT NOT NULL,     -- 정답 세트: '30문항(구버전)' / '48문항'
  cases INTEGER NOT NULL,
  judge_model TEXT NOT NULL DEFAULT '',  -- 실행 때 '내용'을 자동 채점한 모델 (없으면 '')
  git_commit TEXT NOT NULL DEFAULT '',   -- 실행 당시 코드 버전 (make eval이 자동 기록)
  change_note TEXT NOT NULL DEFAULT '',  -- 이 실행 전에 무엇을 바꿨는지 (문항 이력 화면에 표시)
  imported_at TEXT NOT NULL,
  UNIQUE (stamp, model)
);
CREATE TABLE IF NOT EXISTS eval_answers (
  id INTEGER PRIMARY KEY,
  run_id INTEGER NOT NULL REFERENCES eval_runs(id) ON DELETE CASCADE,
  no INTEGER NOT NULL,
  data TEXT NOT NULL,             -- 문항·기대값·AI 응답·스크립트 채점 (JSON)
  UNIQUE (run_id, no)
);
CREATE TABLE IF NOT EXISTS eval_judgments (
  answer_id INTEGER PRIMARY KEY REFERENCES eval_answers(id) ON DELETE CASCADE,
  verdict TEXT NOT NULL CHECK (verdict IN ('O', '△', 'X')),
  note TEXT NOT NULL DEFAULT '',
  judge TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
"""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def _conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def init():
    with _conn() as con:
        con.executescript(SCHEMA)
        cols = {r["name"] for r in con.execute("PRAGMA table_info(eval_runs)")}
        for col in ("git_commit", "change_note"):  # 예전 DB 파일에 컬럼 추가
            if col not in cols:
                con.execute(f"ALTER TABLE eval_runs ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")


def question_set(cases: int) -> str:
    return "48문항" if cases >= 48 else f"{cases}문항(구버전)"


# 답변 JSON에서 저장할 필드 (평가 스크립트 버전마다 조금씩 다르다)
KEEP = ("no", "category", "question", "type", "expect_status", "expect_suggested", "expect", "cites",
        "status", "suggested", "citations", "reasons", "clarify_question", "draft",
        "score", "seconds", "usage", "judge_issue", "error")


def import_file(path: Path, git_commit: str = "", change_note: str = "") -> list[str]:
    """eval/results/eval-<stamp>.json 하나를 가져온다. 이미 있는 (실행, 모델)은 건너뛴다.
    실행 때 judge 모델이 '내용'을 채점했으면 그 결과를 판정자 = 그 모델로 넣는다."""
    init()
    stamp = path.stem.removeprefix("eval-")
    data = json.loads(path.read_text(encoding="utf-8"))
    judge_model = data.get("judge") or ""
    added = []
    with _conn() as con:
        for model, rows in data.get("results", {}).items():
            if con.execute("SELECT 1 FROM eval_runs WHERE stamp=? AND model=?", (stamp, model)).fetchone():
                continue
            cur = con.execute(
                "INSERT INTO eval_runs (stamp, model, question_set, cases, judge_model, git_commit, change_note, imported_at)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (stamp, model, question_set(len(rows)), len(rows), judge_model, git_commit, change_note, _now()))
            run_id = cur.lastrowid
            for r in rows:
                a = con.execute("INSERT INTO eval_answers (run_id, no, data) VALUES (?,?,?)",
                                (run_id, r["no"], json.dumps({k: r.get(k) for k in KEEP}, ensure_ascii=False)))
                content = (r.get("score") or {}).get("content")
                if judge_model and content is not None:
                    con.execute("INSERT INTO eval_judgments (answer_id, verdict, note, judge, updated_at) VALUES (?,?,?,?,?)",
                                (a.lastrowid, "O" if content else "X", r.get("judge_issue") or "", judge_model, _now()))
            added.append(f"{stamp} {model}")
    return added


def runs():
    """실행 목록 (최신 먼저). 판정 수 요약 포함."""
    init()
    with _conn() as con:
        rows = con.execute("""
          SELECT r.*, COUNT(j.answer_id) AS judged,
                 SUM(j.verdict='O') AS o, SUM(j.verdict='△') AS t, SUM(j.verdict='X') AS x,
                 SUM(j.judge=?) AS human
          FROM eval_runs r
          LEFT JOIN eval_answers a ON a.run_id = r.id
          LEFT JOIN eval_judgments j ON j.answer_id = a.id
          GROUP BY r.id ORDER BY r.stamp DESC, r.model""", (HUMAN,)).fetchall()
    return [{**dict(r), "o": r["o"] or 0, "t": r["t"] or 0, "x": r["x"] or 0, "human": r["human"] or 0} for r in rows]


def answers(stamp: str):
    """한 실행(stamp)의 모델별 답변과 판정."""
    init()
    with _conn() as con:
        rows = con.execute("""
          SELECT r.id AS run_id, r.model, a.id, a.data, j.verdict, j.note, j.judge, j.updated_at
          FROM eval_runs r JOIN eval_answers a ON a.run_id = r.id
          LEFT JOIN eval_judgments j ON j.answer_id = a.id
          WHERE r.stamp = ? ORDER BY r.model, a.no""", (stamp,)).fetchall()
    out = {}
    for r in rows:
        d = json.loads(r["data"])
        d["answer_id"] = r["id"]
        d["run_id"] = r["run_id"]
        d["judgment"] = ({"verdict": r["verdict"], "note": r["note"], "judge": r["judge"], "updated_at": r["updated_at"]}
                         if r["verdict"] else None)
        out.setdefault(r["model"], []).append(d)
    return out


def judge(answer_id: int, verdict: str, note: str = "", by: str = HUMAN) -> bool:
    """판정 저장(덮어쓰기). 답변이 없으면 False."""
    if verdict not in VERDICTS:
        raise ValueError("판정은 O, △, X 중 하나입니다.")
    init()
    with _conn() as con:
        if not con.execute("SELECT 1 FROM eval_answers WHERE id=?", (answer_id,)).fetchone():
            return False
        con.execute("""INSERT INTO eval_judgments (answer_id, verdict, note, judge, updated_at) VALUES (?,?,?,?,?)
                       ON CONFLICT(answer_id) DO UPDATE SET verdict=excluded.verdict, note=excluded.note,
                       judge=excluded.judge, updated_at=excluded.updated_at""",
                    (answer_id, verdict, note.strip(), by, _now()))
    return True


def answer_id(stamp: str, model: str, no: int):
    init()
    with _conn() as con:
        r = con.execute("""SELECT a.id FROM eval_answers a JOIN eval_runs r ON r.id = a.run_id
                           WHERE r.stamp=? AND r.model=? AND a.no=?""", (stamp, model, no)).fetchone()
    return r["id"] if r else None


def history(no: int, qset: str = "48문항"):
    """한 문항의 답변을 모든 실행에 걸쳐 시간순으로 (같은 정답 세트끼리만)."""
    init()
    with _conn() as con:
        rows = con.execute("""
          SELECT r.id AS run_id, r.stamp, r.model, r.git_commit, r.change_note,
                 a.id AS answer_id, a.data, j.verdict, j.note, j.judge
          FROM eval_runs r JOIN eval_answers a ON a.run_id = r.id
          LEFT JOIN eval_judgments j ON j.answer_id = a.id
          WHERE a.no = ? AND r.question_set = ? ORDER BY r.stamp, r.model""", (no, qset)).fetchall()
    out = []
    for r in rows:
        d = json.loads(r["data"])
        out.append({"run_id": r["run_id"], "stamp": r["stamp"], "model": r["model"],
                    "git_commit": r["git_commit"], "change_note": r["change_note"], "answer_id": r["answer_id"],
                    "answer": d,
                    "judgment": {"verdict": r["verdict"], "note": r["note"], "judge": r["judge"]} if r["verdict"] else None})
    return out


def set_change_note(stamp: str, note: str) -> int:
    """같은 실행 시각의 모든 모델에 변경 메모를 적는다. 바뀐 행 수."""
    init()
    with _conn() as con:
        return con.execute("UPDATE eval_runs SET change_note=? WHERE stamp=?", (note.strip(), stamp)).rowcount
