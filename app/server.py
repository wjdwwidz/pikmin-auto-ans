"""피크민 블룸 고객 문의 챗봇 + 관리자 화면 서버.

ANSWER_MODE (.env)
- auto  : AI 답변을 바로 고객에게 전송. 관리자 화면은 기록 조회용.
- review: 관리자가 AI 초안을 검토·수정·승인해야 전송 (기본값).
- 고객(/): 카테고리를 고르고 문의를 보낸다. 최종 답변만 받는다 (AI 내부 판단·근거는 비노출).
- 관리자(/admin): 관리자 비밀번호로만 접근.
실행: make start  (또는 .venv/bin/uvicorn app.server:app)
"""
import json
import os
import re
import secrets
from pathlib import Path

from fastapi import BackgroundTasks, Cookie, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import db, llm

STATIC = Path(__file__).resolve().parent / "static"
# make eval 결과 폴더 (Git 제외). 관리자 화면 '평가 결과' 탭에서 조회만 한다.
EVAL_RESULTS = Path(os.environ.get("EVAL_RESULTS", Path(__file__).resolve().parent.parent / "eval" / "results"))
EVAL_STAMP = re.compile(r"^\d{8}-\d{6}$")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
# auto: AI 답변을 바로 고객에게 전송 / review: 관리자 승인 후 전송
ANSWER_MODE = os.environ.get("ANSWER_MODE", "review").strip().lower()
if ANSWER_MODE not in ("auto", "review"):
    raise RuntimeError("ANSWER_MODE는 auto 또는 review 여야 합니다.")
AUTO_FALLBACK = "지금은 답변을 준비하지 못했어요. 잠시 후 다시 문의해 주세요."
ADMIN_TOKENS: set[str] = set()  # 로그인한 관리자 세션 (서버 재시작 시 초기화)

db.init()
app = FastAPI()


# ---------- AI 초안 (백그라운드) ----------

def run_draft(inquiry_id: int):
    q = db.get(inquiry_id)
    if not q:
        return
    try:
        result = llm.draft_answer(q["category"], q["question"], db.history(q["session_id"], inquiry_id, q["category"]))
        db.set_draft(inquiry_id, result)
    except llm.DraftError as e:
        db.set_failed(inquiry_id, str(e)); result = None
    except Exception as e:  # 예상 못 한 오류도 관리자 화면에 남긴다
        db.set_failed(inquiry_id, f"알 수 없는 오류: {type(e).__name__}"); result = None

    if ANSWER_MODE == "auto":
        # 관리자 승인 없이 바로 전송. 초안이 없거나 비어 있으면 안내 문구로 응답을 마친다.
        draft = (result or {}).get("draft", "").strip()
        db.approve(inquiry_id, draft or AUTO_FALLBACK, by="ai")


# ---------- 화면 ----------

@app.get("/")
def chat_page():
    return FileResponse(STATIC / "chat.html")


@app.get("/admin")
def admin_page():
    return FileResponse(STATIC / "admin.html")


@app.get("/api/config")
def config():
    return {"answer_mode": ANSWER_MODE}


@app.get("/api/categories")
def categories():
    return [{"id": k, "label": v["label"], "scope": v["scope"],
             "thumbnail": v.get("thumbnail")} for k, v in llm.CATEGORIES.items()]


# ---------- 고객 API ----------

class NewInquiry(BaseModel):
    session_id: str = Field(min_length=8, max_length=64)
    category: str
    question: str = Field(min_length=1, max_length=2000)


@app.post("/api/inquiries")
def create_inquiry(body: NewInquiry, bg: BackgroundTasks):
    if body.category not in llm.LOADED:
        raise HTTPException(400, "카테고리를 선택하세요.")
    inquiry_id = db.create(body.session_id, body.category, body.question.strip())
    bg.add_task(run_draft, inquiry_id)
    return {"id": inquiry_id}


def answer_images(q) -> list[dict]:
    """답변 근거 섹션에 딸린 공지 이미지 (문서에 적힌 주소만, 중복 제거)."""
    seen, out = set(), []
    for c in ((q.get("ai_result") or {}).get("citations") or []):
        for img in llm.IMAGES.get(c, []):
            if img["url"] not in seen:
                seen.add(img["url"]); out.append(img)
    return out


@app.get("/api/inquiries")
def my_inquiries(session_id: str):
    # 고객에게는 AI 초안을 절대 보내지 않는다: 승인된 최종 답변만.
    return [
        {"id": q["id"], "category": q["category"], "question": q["question"],
         "answered": q["state"] == "answered",
         "answer": q["final_answer"] if q["state"] == "answered" else None,
         "images": answer_images(q) if q["state"] == "answered" else [],
         "created_at": q["created_at"], "answered_at": q["answered_at"]}
        for q in db.by_session(session_id)
    ]


# ---------- 관리자 API ----------

class Login(BaseModel):
    password: str


def require_admin(token: str | None):
    if not token or token not in ADMIN_TOKENS:
        raise HTTPException(401, "관리자 로그인이 필요합니다.")


@app.post("/api/admin/login")
def admin_login(body: Login, response: Response):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, ".env에 ADMIN_PASSWORD를 설정하세요.")
    if not secrets.compare_digest(body.password, ADMIN_PASSWORD):
        raise HTTPException(401, "비밀번호가 틀렸습니다.")
    token = secrets.token_urlsafe(32)
    ADMIN_TOKENS.add(token)
    response.set_cookie("admin", token, httponly=True, samesite="strict")
    return {"ok": True}


@app.get("/api/admin/inquiries")
def admin_list(admin: str | None = Cookie(None)):
    require_admin(admin)
    return db.all_for_admin()


class Approve(BaseModel):
    answer: str = Field(min_length=1, max_length=5000)


@app.post("/api/admin/inquiries/{inquiry_id}/approve")
def admin_approve(inquiry_id: int, body: Approve, admin: str | None = Cookie(None)):
    require_admin(admin)
    q = db.get(inquiry_id)
    if not q:
        raise HTTPException(404, "문의를 찾을 수 없습니다.")
    if q["state"] == "answered":
        raise HTTPException(409, "이미 답변이 전송된 문의입니다.")
    db.approve(inquiry_id, body.answer.strip())
    return {"ok": True}


@app.post("/api/admin/inquiries/{inquiry_id}/regenerate")
def admin_regenerate(inquiry_id: int, bg: BackgroundTasks, admin: str | None = Cookie(None)):
    require_admin(admin)
    q = db.get(inquiry_id)
    if not q:
        raise HTTPException(404, "문의를 찾을 수 없습니다.")
    if q["state"] == "answered":
        raise HTTPException(409, "이미 답변이 전송된 문의입니다.")
    db.set_drafting(inquiry_id)
    bg.add_task(run_draft, inquiry_id)
    return {"ok": True}


# ---------- 평가 결과 조회 (읽기 전용) ----------
# 평가 실행·정답 세트 편집은 하지 않는다: 실행은 make eval, 정답 세트는 eval/questions.md, 판정 기록은 Google 시트.

def load_eval(stamp: str) -> dict:
    if not EVAL_STAMP.match(stamp):
        raise HTTPException(400, "잘못된 결과 이름입니다.")
    f = EVAL_RESULTS / f"eval-{stamp}.json"
    if not f.is_file():
        raise HTTPException(404, "평가 결과를 찾을 수 없습니다.")
    return json.loads(f.read_text(encoding="utf-8"))


@app.get("/api/admin/evals")
def admin_evals(admin: str | None = Cookie(None)):
    require_admin(admin)
    out = []
    for f in sorted(EVAL_RESULTS.glob("eval-*.json"), reverse=True):
        stamp = f.stem.removeprefix("eval-")
        if not EVAL_STAMP.match(stamp):
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        res = data.get("results", {})
        out.append({"stamp": stamp, "judge": data.get("judge") or "",
                    "models": list(res), "cases": max((len(v) for v in res.values()), default=0)})
    return out


@app.get("/api/admin/evals/{stamp}")
def admin_eval(stamp: str, admin: str | None = Cookie(None)):
    require_admin(admin)
    data = load_eval(stamp)
    keep = ("no", "category", "question", "expect_status", "expect_suggested", "expect", "cites",
            "status", "suggested", "citations", "reasons", "clarify_question", "draft",
            "score", "seconds", "judge_issue", "error")
    return {"stamp": stamp, "judge": data.get("judge") or "",
            "results": {m: [{k: r.get(k) for k in keep} for r in rows]
                        for m, rows in data.get("results", {}).items()}}
