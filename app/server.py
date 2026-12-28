"""피크민 블룸 고객 문의 챗봇 + 관리자 화면 서버.

ANSWER_MODE (.env)
- auto  : AI 답변을 바로 고객에게 전송. 관리자 화면은 기록 조회용.
- review: 관리자가 AI 초안을 검토·수정·승인해야 전송 (기본값).
- 고객(/): 카테고리를 고르고 문의를 보낸다. 최종 답변만 받는다 (AI 내부 판단·근거는 비노출).
- 관리자(/admin): 관리자 비밀번호로만 접근.
실행: make start  (또는 .venv/bin/uvicorn app.server:app)
"""
import os
import re
import secrets
from pathlib import Path

from fastapi import BackgroundTasks, Cookie, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import db, evaldb, experiments, llm, ontology

STATIC = Path(__file__).resolve().parent / "static"
EVAL_STAMP = re.compile(r"^\d{8}-\d{6}$")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
# auto: AI 답변을 바로 고객에게 전송 / review: 관리자 승인 후 전송
ANSWER_MODE = os.environ.get("ANSWER_MODE", "review").strip().lower()
if ANSWER_MODE not in ("auto", "review"):
    raise RuntimeError("ANSWER_MODE는 auto 또는 review 여야 합니다.")
# 관리자 화면의 '초안 검토' 탭 (로컬 전용 기능: 공지 원문 data/raw와 gh가 필요하다). 켜 둔 곳에서만 탭과 API를 연다.
DRAFT_REVIEW = os.environ.get("DRAFT_REVIEW", "").strip().lower() in ("1", "true", "on", "yes")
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


@app.get("/ontology")
def ontology_page():
    return FileResponse(STATIC / "ontology.html")


@app.get("/api/config")
def config():
    return {"answer_mode": ANSWER_MODE, "draft_review": DRAFT_REVIEW}


@app.get("/api/categories")
def categories():
    """모든 카테고리를 최신순으로. listed가 true인 것(최근 MAX_LISTED개)만 챗봇 첫 화면에서 고를 수 있다.
    목록에서 빠진 카테고리도 돌려주는 이유: 이전 대화·관리자 화면에서 이름을 표시해야 한다."""
    return [{"id": k, "label": llm.CATEGORIES[k]["label"], "scope": llm.CATEGORIES[k]["scope"],
             "thumbnail": llm.CATEGORIES[k].get("thumbnail"), "listed": k in llm.LISTED}
            for k in llm.CATEGORY_ORDER]


# ---------- 고객 API ----------

class NewInquiry(BaseModel):
    session_id: str = Field(min_length=8, max_length=64)
    category: str
    question: str = Field(min_length=1, max_length=2000)


@app.post("/api/inquiries")
def create_inquiry(body: NewInquiry, bg: BackgroundTasks):
    # 첫 화면 목록(llm.LISTED)에서 빠진 카테고리도 받는다: 목록이 바뀌기 전에 그 카테고리로 대화하던 고객이 있을 수 있다
    if body.category not in llm.CATEGORIES:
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


# ---------- 평가 결과 (로컬 전용, data/eval.db) ----------
# 평가 실행은 make eval, 정답 세트는 eval/questions.md. 여기서는 결과 조회와 '내용' 판정(O/△/X) 저장만 한다.
# 평가 결과의 기준은 data/eval.db다 (Google 시트 '모델 평가' 탭은 레거시).

@app.get("/api/admin/evals")
def admin_evals(admin: str | None = Cookie(None)):
    require_admin(admin)
    by_stamp = {}
    for r in evaldb.runs():
        g = by_stamp.setdefault(r["stamp"], {"stamp": r["stamp"], "question_set": r["question_set"],
                                             "cases": r["cases"], "judge": r["judge_model"],
                                             "git_commit": r["git_commit"], "change_note": r["change_note"], "models": []})
        g["models"].append({k: r[k] for k in ("model", "judged", "o", "t", "x", "human")})
    return list(by_stamp.values())


@app.get("/api/admin/evals/{stamp}")
def admin_eval(stamp: str, admin: str | None = Cookie(None)):
    require_admin(admin)
    if not EVAL_STAMP.match(stamp):
        raise HTTPException(400, "잘못된 결과 이름입니다.")
    results = evaldb.answers(stamp)
    if not results:
        raise HTTPException(404, "평가 결과를 찾을 수 없습니다.")
    return {"stamp": stamp, "results": results}


class Judgment(BaseModel):
    verdict: str = Field(pattern="^(O|△|X)$")
    note: str = Field(default="", max_length=1000)


@app.post("/api/admin/eval-answers/{answer_id}/judgment")
def admin_judge(answer_id: int, body: Judgment, admin: str | None = Cookie(None)):
    require_admin(admin)
    if not evaldb.judge(answer_id, body.verdict, body.note):
        raise HTTPException(404, "답변을 찾을 수 없습니다.")
    return {"ok": True}


@app.get("/api/admin/eval-history/{no}")
def admin_eval_history(no: int, qset: str = "48문항", admin: str | None = Cookie(None)):
    require_admin(admin)
    return evaldb.history(no, qset)


class ChangeNote(BaseModel):
    note: str = Field(default="", max_length=500)


@app.post("/api/admin/evals/{stamp}/note")
def admin_eval_note(stamp: str, body: ChangeNote, admin: str | None = Cookie(None)):
    require_admin(admin)
    if not EVAL_STAMP.match(stamp) or not evaldb.set_change_note(stamp, body.note):
        raise HTTPException(404, "평가 결과를 찾을 수 없습니다.")
    return {"ok": True}


@app.get("/api/admin/eval-batches")
def admin_eval_batches(admin: str | None = Cookie(None)):
    """평가 묶음 목록 (같은 설정으로 연달아 돌린 실행들을 한 묶음으로)."""
    require_admin(admin)
    return [{**{k: b[k] for k in ("id", "label", "change_note", "question_set", "judge", "stamps", "models")},
             "run_ids": [r["id"] for r in b["runs"]]}
            for b in evaldb.batches()]


@app.post("/api/admin/eval-batches/{batch_id}/note")
def admin_eval_batch_note(batch_id: int, body: ChangeNote, admin: str | None = Cookie(None)):
    require_admin(admin)
    if not evaldb.set_batch_note(batch_id, body.note):
        raise HTTPException(404, "평가 묶음을 찾을 수 없습니다.")
    return {"ok": True}


# ---------- 온톨로지 (data/ontology/*.yaml) ----------

@app.get("/api/admin/ontology")
def admin_ontology(admin: str | None = Cookie(None)):
    """개념·관계 그래프와 검사 결과. 요청마다 파일을 다시 읽어서 YAML 을 고치고 새로 고침하면 바로 보인다."""
    require_admin(admin)
    data = ontology.build()
    for c in data["categories"]:
        if c["id"] in llm.CATEGORIES:
            c["label"] = llm.CATEGORIES[c["id"]]["label"]
    return data


# ---------- 초안 검토 (로컬 전용, data/experiments/) ----------
# 공지 자동 확인이 올린 초안 PR을 병합 전에 읽어 본다: 초안 내용 + 초안을 쓴 모델. 고른 초안으로 답변도 만들어 볼 수 있다.
# 초안 세트는 열린 초안 PR, 작업 폴더의 초안, 떠 둔 세트 중에서 고른다.


def require_draft_review(token: str | None):
    """관리자 로그인 + 초안 검토 기능이 켜져 있어야 한다 (.env의 DRAFT_REVIEW=1). 꺼진 곳에서는 없는 주소처럼 답한다."""
    require_admin(token)
    if not DRAFT_REVIEW:
        raise HTTPException(404, "이 서버에서는 초안 검토를 쓰지 않습니다 (DRAFT_REVIEW).")


class ExpQuestions(BaseModel):
    questions: list[str] = Field(max_length=experiments.MAX_QUESTIONS)


@app.get("/api/admin/exp")
def admin_exp(admin: str | None = Cookie(None)):
    require_draft_review(admin)
    prs, pr_error = experiments.draft_prs()
    return {"notices": experiments.notices(prs), "answer_model": llm.MODEL, "runs": experiments.runs(),
            "prs": prs, "pr_error": pr_error, "models": experiments.MODELS}


@app.put("/api/admin/exp/questions/{slug}")
def admin_exp_questions(slug: str, body: ExpQuestions, admin: str | None = Cookie(None)):
    require_draft_review(admin)
    if not experiments.SLUG.match(slug):
        raise HTTPException(404, "공지를 찾을 수 없습니다.")
    return {"questions": experiments.save_questions(slug, body.questions)}


class ExpDraft(BaseModel):
    slug: str
    model: str


@app.post("/api/admin/exp/drafts")
def admin_exp_draft(body: ExpDraft, bg: BackgroundTasks, admin: str | None = Cookie(None)):
    """다른 모델로 초안 세트를 하나 더 만든다 (답변은 만들지 않는다. PR·저장소는 건드리지 않는다)."""
    require_draft_review(admin)
    if not experiments.SLUG.match(body.slug) or body.model not in experiments.MODELS:
        raise HTTPException(400, "공지와 모델을 선택하세요.")
    try:
        meta = experiments.new_run(body.slug, f"new:{body.model}", with_answers=False)
    except ValueError as e:
        raise HTTPException(400, str(e))
    bg.add_task(experiments.execute, meta["id"])
    return meta


@app.get("/api/admin/exp/runs/{run_id}")
def admin_exp_detail(run_id: str, admin: str | None = Cookie(None)):
    require_draft_review(admin)
    detail = experiments.detail(run_id)
    if not detail:
        raise HTTPException(404, "초안 세트를 찾을 수 없습니다.")
    return detail


@app.post("/api/admin/exp/runs/{run_id}/answers")
def admin_exp_answers(run_id: str, bg: BackgroundTasks, admin: str | None = Cookie(None)):
    """고른 초안으로 답변 생성. PR(pr:<번호>)·작업 폴더 초안(repo:<이름>)이면 지금 내용을 새 세트로 떠 두고 그 세트를 돌려준다."""
    require_draft_review(admin)
    try:
        meta = experiments.start_answers(run_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    bg.add_task(experiments.execute, meta["id"])
    return meta
