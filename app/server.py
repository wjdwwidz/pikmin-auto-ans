"""피크민 블룸 고객 문의 챗봇 + 관리자 검토 서버.

- 고객(/): 카테고리를 고르고 문의를 보낸다. 관리자가 승인한 최종 답변만 받는다.
- 관리자(/admin): 들어온 문의마다 AI 초안을 검토·수정하고, 승인해야만 고객에게 전송된다.
실행: make start  (또는 .venv/bin/uvicorn app.server:app)
"""
import os
import secrets
from pathlib import Path

from fastapi import BackgroundTasks, Cookie, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import db, llm

STATIC = Path(__file__).resolve().parent / "static"
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
ADMIN_TOKENS: set[str] = set()  # 로그인한 관리자 세션 (서버 재시작 시 초기화)

db.init()
app = FastAPI()


# ---------- AI 초안 (백그라운드) ----------

def run_draft(inquiry_id: int):
    q = db.get(inquiry_id)
    if not q:
        return
    try:
        result = llm.draft_answer(q["category"], q["question"], db.history(q["session_id"], inquiry_id))
        db.set_draft(inquiry_id, result)
    except llm.DraftError as e:
        db.set_failed(inquiry_id, str(e))
    except Exception as e:  # 예상 못 한 오류도 관리자 화면에 남긴다
        db.set_failed(inquiry_id, f"알 수 없는 오류: {type(e).__name__}")


# ---------- 화면 ----------

@app.get("/")
def chat_page():
    return FileResponse(STATIC / "chat.html")


@app.get("/admin")
def admin_page():
    return FileResponse(STATIC / "admin.html")


@app.get("/api/categories")
def categories():
    return [{"id": k, "label": v["label"], "scope": v["scope"]} for k, v in llm.CATEGORIES.items()]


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


@app.get("/api/inquiries")
def my_inquiries(session_id: str):
    # 고객에게는 AI 초안을 절대 보내지 않는다: 승인된 최종 답변만.
    return [
        {"id": q["id"], "category": q["category"], "question": q["question"],
         "answered": q["state"] == "answered",
         "answer": q["final_answer"] if q["state"] == "answered" else None,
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
