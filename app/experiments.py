"""초안 검토: 공지 자동 확인(fetch_news.py --pr)이 올린 요약 초안 PR을 병합하기 전에 관리자 화면에서 읽어 본다 (로컬 전용).

.env에 DRAFT_REVIEW=1이 있는 서버에서만 탭과 API가 열린다 (app/server.py). 배포 서버에는 넣지 않는다.

화면(관리자 '초안 검토' 탭)은 이미 만들어진 초안을 가져와 보여 주고(초안 내용 + 어떤 모델이 썼는지), 고른 초안으로 답변만 만든다.
자동으로 올라오는 초안은 한 모델(NEWS_PR_MODEL)로만 만들어지므로, 원하면 화면에서 다른 모델로 초안 세트를 하나 더 만들어 나란히 볼 수 있다.

- 공지 목록: 열린 초안 PR이 있는 공지 + data/raw에 원문이 있는 공지 (PR이 있는 공지가 먼저).
- 고를 수 있는 초안 세트
    pr:<번호>       열린 초안 PR(브랜치 feat/news-<페이지 이름>-<날짜> → dev)의 요약 문서. gh로 PR 목록과 파일 내용을 읽는다.
                    초안 모델은 PR 설명의 '초안 모델: ...' 줄에서 읽는다 (이 줄이 생기기 전 PR은 '기록 없음').
    repo:<페이지 이름> 지금 작업 폴더의 data/policy에 있는 요약 문서 (카테고리 폴더 전체, 또는 _drafts의 이 공지 초안 세트).
    <폴더 이름>      data/experiments/<시간>_<페이지 이름>_<출처>/ — 답변을 만들 때 그때의 초안을 떠 둔 것, 또는 make draft-set으로 만든 것.
                    meta.json(상태·출처·초안 모델·답변 모델), docs/*.md(초안 세트), answers.json(질문별 답변)
- 테스트 질문: 공지마다 한 번 정해 두고 모든 초안에 똑같이 쓴다 → data/experiments/questions/<페이지 이름>.json
- 답변은 서비스 모델(OPENAI_MODEL)로 고정해, 답변 차이가 초안에서 오게 한다.
- 다른 모델로 초안 세트 만들기: 화면의 '다른 모델로 초안 만들기', 또는 터미널에서 make draft-set NOTICE=<페이지 이름> MODEL=<모델>
  (scripts/news_pr.py의 build_drafts — 자동 초안 PR과 같은 코드, git·PR 없음. data/raw에 그 공지 원문이 있어야 한다)
- data/experiments/는 저장소에 올리지 않는다 (.gitignore). EXP_DIR 환경 변수로 폴더를 바꿀 수 있다 (테스트용).
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import llm

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = Path(os.environ.get("RAW_DIR") or ROOT / "data" / "raw")
EXP_DIR = Path(os.environ.get("EXP_DIR") or ROOT / "data" / "experiments")
KST = timezone(timedelta(hours=9))
RAW_NAME = re.compile(r"^news-(?P<slug>[a-z0-9-]+)_(?P<date>\d{4}-\d{2}-\d{2})\.html$")
SLUG = re.compile(r"^[a-z0-9-]{1,80}$")
MODEL_NAME = re.compile(r"^[A-Za-z0-9.\-]{1,40}$")
RUN_ID = re.compile(r"^\d{8}-\d{6}_[a-z0-9-]{1,80}_[A-Za-z0-9.\-]{1,40}$")
MAX_QUESTIONS = 20
# 화면에서 '다른 모델로 초안 만들기'에 고를 수 있는 모델. EXP_MODELS(쉼표로 구분)로 바꿀 수 있다.
MODELS = [m.strip() for m in (os.environ.get("EXP_MODELS") or "gpt-4.1,gpt-4.1-mini").split(",") if MODEL_NAME.match(m.strip())]
PR_BRANCH = re.compile(r"^feat/news-(?P<slug>[a-z0-9-]+)-(?P<date>\d{4}-\d{2}-\d{2})$")  # scripts/news_pr.py가 만드는 브랜치
PR_MODEL = re.compile(r"초안 모델:\s*`?([A-Za-z0-9.\-]+)`?")  # PR 설명에 news_pr.py가 적는 줄
PR_ID = re.compile(r"^pr:(\d{1,6})$")
GH = shutil.which("gh") or next((x for x in ("/opt/homebrew/bin/gh", "/usr/local/bin/gh") if Path(x).exists()), "gh")
_pr_cache = {"at": 0.0, "prs": [], "error": None}


def _gh(*args: str) -> str:
    r = subprocess.run([GH, *args], cwd=ROOT, capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-200:] or "gh 실행 실패")
    return r.stdout


def _pr_entry(pr: dict) -> dict | None:
    m = PR_BRANCH.match(pr.get("headRefName") or "")
    if not m:
        return None
    model = PR_MODEL.search(pr.get("body") or "")
    files = [f["path"] for f in pr.get("files") or [] if f["path"].startswith("data/policy/") and f["path"].endswith(".md")]
    return {"id": f"pr:{pr['number']}", "number": pr["number"], "title": pr["title"], "url": pr["url"],
            "slug": m["slug"], "date": m["date"], "sha": pr["headRefOid"], "created_at": pr["createdAt"],
            "draft_model": model[1] if model else "", "files": files}


def draft_prs(state: str = "open", max_age: float = 60) -> tuple[list[dict], str | None]:
    """초안 PR 목록 (최근 순)과 오류 문구. gh 호출을 줄이려고 잠깐 기억해 둔다."""
    if state == "open" and time.time() - _pr_cache["at"] < max_age:
        return _pr_cache["prs"], _pr_cache["error"]
    try:
        out = _gh("pr", "list", "--state", state, "--base", "dev", "--limit", "30", "--json",
                  "number,title,url,body,headRefName,headRefOid,createdAt,files")
        prs, error = [e for e in map(_pr_entry, json.loads(out)) if e], None
    except (RuntimeError, OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as e:
        prs, error = [], f"PR 목록을 읽지 못했습니다 ({str(e)[:120]})"
    if state == "open":
        _pr_cache.update(at=time.time(), prs=prs, error=error)
    return prs, error


def pr_docs(pr: dict) -> list[dict]:
    """PR이 올린 요약 문서 내용 (PR의 마지막 커밋 기준)."""
    return [{"name": Path(path).name,
             "text": _gh("api", "-H", "Accept: application/vnd.github.raw", f"repos/{{owner}}/{{repo}}/contents/{path}?ref={pr['sha']}")}
            for path in pr["files"]]


def _pr_view(number: int) -> dict | None:
    try:
        pr = _pr_entry(json.loads(_gh("pr", "view", str(number), "--json",
                                      "number,title,url,body,headRefName,headRefOid,createdAt,files")))
        if not pr:
            return None
        return {**pr, "status": "done", "step": "PR에서 가져옴", "source": pr["id"], "answer_model": llm.MODEL,
                "skipped": [], "error": None, "docs": pr_docs(pr), "answers": []}
    except (RuntimeError, OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return None


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def latest_raw(slug: str) -> Path | None:
    files = sorted(RAW_DIR.glob(f"news-{slug}_*.html"))
    return files[-1] if files else None


def _title(path: Path) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", path.read_text(encoding="utf-8", errors="replace"), re.S)
    title = re.sub(r"\s+", " ", html.unescape(m[1])).strip() if m else ""
    return re.sub(r"\s*[—-]\s*Pikmin Bloom$", "", title)  # 사이트 이름 꼬리표는 뗀다


def questions(slug: str) -> list[str]:
    return _read(EXP_DIR / "questions" / f"{slug}.json", [])


def save_questions(slug: str, items: list[str]) -> list[str]:
    items = [q.strip()[:500] for q in items if q.strip()][:MAX_QUESTIONS]
    _write(EXP_DIR / "questions" / f"{slug}.json", items)
    return items


def _scripts():
    sys.path.insert(0, str(ROOT / "scripts"))
    import news_pr  # 초안 PR과 같은 코드를 쓴다
    return news_pr


def repo_docs(slug: str) -> list[Path]:
    """저장소에 이미 있는 이 공지의 요약 문서 세트.
    - 카테고리에 들어간 공지: 그 카테고리 폴더의 문서 전체 (챗봇이 실제로 읽는 묶음).
    - 아직 _drafts에 있는 공지: 공지 초안 + 공지 원문이 링크한 관련 문서 초안(page-·faq-) 중 _drafts에 있는 것."""
    policy = ROOT / "data" / "policy"
    hits = sorted(policy.glob(f"*/news-{slug}.md"), key=lambda f: f.parent.name == "_drafts")
    if not hits:
        return []
    doc = hits[0]
    if doc.parent.name != "_drafts":
        return sorted(doc.parent.glob("*.md"))
    out, raw = [doc], latest_raw(slug)
    if raw:
        news_pr = _scripts()
        links = news_pr.related_links(raw.read_text(encoding="utf-8", errors="replace"))
        for kind, name, _url in list(links):  # 상세 페이지 원문을 받아 둔 게 있으면 그 안의 FAQ 링크까지 (2단계)
            pages = sorted(RAW_DIR.glob(f"page-{name}_*.html")) if kind == "page" else []
            if pages:
                links += news_pr.related_links(pages[-1].read_text(encoding="utf-8", errors="replace"), kinds=("faq",))
        for kind, name, _url in links:
            f = doc.parent / f"{kind}-{name}.md"
            if f.exists() and f not in out:
                out.append(f)
    return out


def notices(prs: list[dict] = ()) -> list[dict]:
    """고를 수 있는 공지: 열린 초안 PR이 있는 공지(먼저) + data/raw에 원문이 있는 공지 (가장 최근에 받은 것 기준, 최근 순)."""
    latest = {}
    for f in sorted(RAW_DIR.glob("news-*.html")):
        m = RAW_NAME.match(f.name)
        if m:
            latest[m["slug"]] = (m["date"], f)
    by_slug = {}
    for pr in prs:
        by_slug.setdefault(pr["slug"], []).append(pr["number"])
        latest.setdefault(pr["slug"], (pr["date"], None))  # 원문을 이 컴퓨터에서 받지 않은 PR도 보이게
    out = [{"slug": slug, "date": date, "title": (f and _title(f)) or slug, "questions": questions(slug),
            "prs": by_slug.get(slug, []),
            "repo_docs": [str(d.relative_to(ROOT / "data" / "policy")) for d in repo_docs(slug)]}
           for slug, (date, f) in latest.items()]
    return sorted(out, key=lambda x: (bool(x["prs"]), x["date"]), reverse=True)


def runs() -> list[dict]:
    """테스트셋 목록 (최근 순)."""
    out = []
    for d in sorted(EXP_DIR.glob("*/meta.json"), reverse=True):
        meta = _read(d, None)
        if meta and RUN_ID.match(d.parent.name):
            out.append(meta)
    return out


def run_detail(run_id: str) -> dict | None:
    d = EXP_DIR / run_id
    meta = _read(d / "meta.json", None)
    if not meta:
        return None
    docs = [{"name": f.name, "text": f.read_text(encoding="utf-8")} for f in sorted((d / "docs").glob("*.md"))]
    return {**meta, "docs": docs, "answers": _read(d / "answers.json", [])}


def _commit_model(path: Path) -> str:
    """작업 폴더의 초안을 쓴 모델: 그 파일을 처음 넣은 커밋 메시지의 '초안 모델: ...'에서 읽는다 (없으면 빈 문자열)."""
    try:
        r = subprocess.run(["git", "log", "--diff-filter=A", "--format=%B", "-1", "--", str(path.relative_to(ROOT))],
                           cwd=ROOT, capture_output=True, text=True, timeout=10)
        m = PR_MODEL.search(r.stdout)
        return m[1] if m else ""
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return ""


def _repo_view(slug: str) -> dict | None:
    """저장소 초안을 테스트셋과 같은 모양으로 (폴더 없이 그때그때 읽는다. 답변은 떠 둔 세트에만 있다)."""
    files = repo_docs(slug)
    if not files:
        return None
    return {"id": f"repo:{slug}", "status": "done", "step": "저장소에서 가져옴", "slug": slug, "source": "repo",
            "draft_model": _commit_model(next((f for f in files if f.name == f"news-{slug}.md"), files[0])),
            "answer_model": llm.MODEL, "skipped": [], "error": None,
            "docs": [{"name": f.name, "text": f.read_text(encoding="utf-8")} for f in files], "answers": []}


def detail(run_id: str) -> dict | None:
    """화면에서 고른 초안 세트: 'pr:<번호>', 'repo:<페이지 이름>', 또는 떠 둔 세트의 폴더 이름."""
    if PR_ID.match(run_id):
        return _pr_view(int(run_id[3:]))
    if run_id.startswith("repo:"):
        slug = run_id[5:]
        return _repo_view(slug) if SLUG.match(slug) else None
    return run_detail(run_id) if RUN_ID.match(run_id) else None


def new_run(slug: str, source: str, with_answers: bool = True, pr: dict | None = None) -> dict:
    """초안 세트 폴더를 만들고 meta를 돌려준다. 실제 작업은 execute(run_id)가 한다.
    source: pr:<번호>(PR의 초안을 떠 둔다) / repo(작업 폴더의 초안을 떠 둔다) / new:<모델>(그 모델로 새로 쓴다).
    폴더 이름의 마지막 칸이 출처다 (pr<번호>, repo, 모델 이름)."""
    raw = latest_raw(slug)
    qs = questions(slug)
    if with_answers and not qs:
        raise ValueError("테스트 질문을 먼저 저장하세요.")
    kind, _, arg = source.partition(":")
    extra = {}
    if kind == "new" and MODEL_NAME.match(arg):
        if not raw:
            raise ValueError("이 공지의 원문이 data/raw에 없습니다.")
        tag, label = arg, arg
    elif kind == "pr" and pr:
        tag, label = f"pr{pr['number']}", pr["draft_model"]
        extra = {"pr": {"number": pr["number"], "url": pr["url"], "sha": pr["sha"]}}
    elif source == "repo" and repo_docs(slug):
        tag, label = "repo", ""
    else:
        raise ValueError("가져올 초안이 없습니다.")
    now = datetime.now(KST)
    run_id = f"{now:%Y%m%d-%H%M%S}_{slug}_{tag}"
    meta = {"id": run_id, "status": "running", "step": "초안 준비 중", "slug": slug,
            "title": (raw and _title(raw)) or (pr or {}).get("title") or slug,
            "raw": raw.name if raw else None, "source": source, "draft_model": label, "answer_model": llm.MODEL,
            "questions": len(qs) if with_answers else 0, "with_answers": with_answers,
            "started_at": now.isoformat(timespec="seconds"), "finished_at": None, "skipped": [], "error": None, **extra}
    _write(EXP_DIR / run_id / "meta.json", meta)
    return meta


def start_answers(run_id: str) -> dict:
    """화면의 '답변 생성': 고른 초안으로 답변을 만들 준비를 하고 meta를 돌려준다. 실제 작업은 execute(meta["id"]).
    저장소 초안이면 지금 내용을 새 세트로 떠 두고, 이미 있는 세트면 그 세트의 답변을 지금 질문으로 다시 만든다."""
    if PR_ID.match(run_id):
        pr = _pr_view(int(run_id[3:]))
        if not pr:
            raise ValueError("PR을 읽지 못했습니다.")
        meta = new_run(pr["slug"], pr["id"], pr=pr)
        for d in pr["docs"]:  # PR의 지금 내용을 떠 둔다
            _write_text(EXP_DIR / meta["id"] / "docs" / d["name"], d["text"])
        return meta
    if run_id.startswith("repo:"):
        return new_run(run_id[5:], "repo")
    meta = _read(EXP_DIR / run_id / "meta.json", None) if RUN_ID.match(run_id) else None
    if not meta:
        raise ValueError("초안 세트를 찾을 수 없습니다.")
    if meta["status"] == "running":
        raise ValueError("이미 만드는 중입니다.")
    qs = questions(meta["slug"])
    if not qs:
        raise ValueError("테스트 질문을 먼저 저장하세요.")
    meta.update(status="running", step="답변 만드는 중", questions=len(qs), with_answers=True, answer_model=llm.MODEL,
                error=None, finished_at=None)
    _write(EXP_DIR / run_id / "meta.json", meta)
    _write(EXP_DIR / run_id / "answers.json", [])
    return meta


def prepare_docs(meta: dict, out: Path) -> list[str]:
    """초안 세트를 out 폴더에 둔다 (이미 있으면 그대로 쓴다). 돌려주는 값: 따라가지 않은 링크 (새로 쓸 때만)."""
    if list(out.glob("*.md")):
        return meta.get("skipped", [])
    out.mkdir(parents=True, exist_ok=True)
    kind, _, arg = meta["source"].partition(":")
    if kind == "new":
        files, _related, skipped = _scripts().build_drafts(RAW_DIR / meta["raw"], meta["title"], model=arg, skip_existing=False)
        for target, text in files:
            (out / Path(target).name).write_text(text, encoding="utf-8")
        return skipped
    for f in repo_docs(meta["slug"]):
        (out / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    return []


def execute(run_id: str) -> None:
    d = EXP_DIR / run_id
    meta = _read(d / "meta.json", None)
    if not meta:
        return

    def save(**kw):
        meta.update(kw)
        _write(d / "meta.json", meta)

    try:
        skipped = prepare_docs(meta, d / "docs")
        save(skipped=skipped, docs=[f.name for f in sorted((d / "docs").glob("*.md"))])
        if meta.get("with_answers", True):
            save(step="답변 만드는 중")
            ctx = llm.experiment_context(d / "docs", meta["title"])
            answers = []
            for i, q in enumerate(questions(meta["slug"]), 1):
                try:
                    answers.append({"no": i, "question": q, **llm.experiment_answer(ctx, q)})
                except llm.DraftError as e:
                    answers.append({"no": i, "question": q, "error": str(e)})
                _write(d / "answers.json", answers)
                save(step=f"답변 만드는 중 ({i}/{meta['questions']})")
        save(status="done", step="완료", finished_at=datetime.now(KST).isoformat(timespec="seconds"))
    except Exception as e:  # 실패 사유를 화면에 남긴다
        save(status="failed", step="실패", error=f"{type(e).__name__}: {str(e)[:300]}",
             finished_at=datetime.now(KST).isoformat(timespec="seconds"))


if __name__ == "__main__":  # 초안 세트를 새로 만든다 (답변은 화면에서): python -m app.experiments <페이지 이름> <모델>
    if len(sys.argv) != 3:
        sys.exit("사용: python -m app.experiments <공지 페이지 이름> <초안 모델>  (make draft-set NOTICE=... MODEL=...)")
    try:
        made = new_run(sys.argv[1], f"new:{sys.argv[2]}", with_answers=False)
    except ValueError as e:
        sys.exit(str(e))
    execute(made["id"])
    done = _read(EXP_DIR / made["id"] / "meta.json", {})
    print(f"{done.get('step')}: {EXP_DIR / made['id']}", done.get("error") or "")
    sys.exit(0 if done.get("status") == "done" else 1)
