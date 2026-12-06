"""새 공지·바뀐 공지를 요약 문서 초안으로 만들어 dev 앞으로 PR을 연다 (병합은 사람이 한다).

- 공지 하나 = PR 하나. 브랜치 이름: feat/news-<페이지 이름>-<받은 날짜>. 원격에 이미 있으면 건너뜀.
- 바뀐 공지: 그 공지를 요약한 기존 문서(data/policy/<카테고리>/news-<이름>.md)를 고친 초안.
- 새 공지: data/policy/_drafts/news-<이름>.md 초안. _drafts는 카테고리가 아니라 챗봇이 읽지 않는다.
  카테고리 지정·app/llm.py 설정·sources.json은 사람이 PR에서 마무리한다.
- 작업 폴더를 건드리지 않도록 임시 git worktree(origin/dev 기준)에서 커밋·푸시한다.

fetch_news.py --pr 에서 불린다. 직접 쓰기: python scripts/news_pr.py <data/raw의 html 파일>... [--dry-run]
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import openai
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_news import body_text  # noqa: E402

load_dotenv(ROOT / ".env")
POLICY = ROOT / "data" / "policy"
RULES = ROOT / "notes" / "policy-summary-rules.md"
BASE = "https://pikminbloom.com/ko/news/"
# launchd는 PATH가 짧아서 gh를 못 찾을 수 있다
GH = shutil.which("gh") or next((p for p in ("/opt/homebrew/bin/gh", "/usr/local/bin/gh") if Path(p).exists()), "gh")
RAW_NAME = re.compile(r"news-(?P<slug>.+)_(?P<date>\d{4}-\d{2}-\d{2})\.html$")

PROMPT = """너는 피크민 블룸 고객 문의 챗봇의 근거 문서(요약 문서)를 쓰는 편집자다.
공지 원문을 아래 <rules>의 작성 규칙에 맞는 마크다운 요약 문서로 만든다. <example>은 형식 참고용 기존 문서다.

- 사실(숫자·날짜·시간·아이템 이름·조건)은 원문 그대로. 원문에 없는 내용은 쓰지 않는다.
- 머리말(---)에 category, page(원문 제목), url, checked를 쓴다. checked는 {date}.
- 마크다운 문서 본문만 출력한다. 코드 블록(```)으로 감싸지 않는다.

<rules>
{rules}
</rules>

<example>
{example}
</example>"""


def run(*cmd, cwd=None, check=True):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd[:3]))} 실패: {r.stderr.strip()[-300:]}")
    return r


def existing_doc(slug: str) -> Path | None:
    hits = [p for p in POLICY.glob(f"*/news-{slug}.md") if p.parent.name != "_drafts"]
    return hits[0] if hits else None


def draft(slug: str, date: str, raw: Path, prev: Path | None, doc: Path | None) -> str:
    rules = RULES.read_text(encoding="utf-8") if RULES.exists() else ""
    example = (doc or POLICY / "community-day" / "news-dec26-communityday.md").read_text(encoding="utf-8")
    new_text = body_text(raw.read_text(encoding="utf-8", errors="replace"))
    if doc:
        old_text = body_text(prev.read_text(encoding="utf-8", errors="replace")) if prev else ""
        user = (f"이 공지 본문이 바뀌었다. <current>의 기존 요약 문서를 새 원문에 맞게 고쳐라. "
                f"바뀐 사실만 고치고 섹션 번호·구조·[연결]·[절차] 표시는 유지한다. checked는 {date}로.\n\n"
                f"<current>\n{doc.read_text(encoding='utf-8')}\n</current>\n\n"
                f"<old_source>\n{old_text}\n</old_source>\n\n<new_source url=\"{BASE}{slug}\">\n{new_text}\n</new_source>")
    else:
        user = (f"새 공지다. 요약 문서를 새로 써라. category는 아직 정하지 않았으니 TBD로 둔다. "
                f"섹션 접두어는 공지 내용에 맞는 영문 대문자 하나로 정한다.\n\n<source url=\"{BASE}{slug}\">\n{new_text}\n</source>")
    model = os.environ.get("NEWS_PR_MODEL") or os.environ.get("OPENAI_MODEL")
    resp = openai.OpenAI().chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": PROMPT.format(date=date, rules=rules, example=example)},
                  {"role": "user", "content": user}])
    text = resp.choices[0].message.content.strip()
    text = re.sub(r"^```\w*\n|\n```$", "", text)  # 지시를 어기고 감싼 경우
    return text + "\n"


def pr_body(slug: str, title: str, doc: Path | None, target: str) -> str:
    url = BASE + slug
    if doc:
        todo = ["원문과 대조해 바뀐 사실(날짜·숫자·조건)이 맞는지",
                "새 섹션이 생겼으면 `data/sources.json`에 원문 링크 추가",
                "`app/llm.py` 카테고리 `topics`·`rules`에 반영할 게 있는지"]
    else:
        todo = ["카테고리 정하기: 기존 카테고리에 넣을지, 새 카테고리를 만들지",
                f"`{target}`를 `data/policy/<카테고리>/`로 옮기고 머리말 `category` 채우기",
                "새 카테고리면 `app/llm.py` `CATEGORIES`에 label·scope·topics·guide·rules·thumbnail 추가",
                "`data/sources.json`에 섹션별 원문 링크 추가",
                "챗봇에 안 넣을 공지면 이 PR을 닫기"]
    return "\n".join([
        "## 변경 사항",
        f"- 공지 [{title}]({url}) {'내용 변경 반영' if doc else '새 요약 문서 초안'}: `{target}`",
        "- 공지 자동 확인(`fetch_news.py --pr`)이 AI로 만든 초안. 사실 확인 전에는 병합하지 않는다.",
        "",
        "## 확인 (병합 전 사람이 할 것)",
        *[f"- [ ] {t}" for t in todo],
        "",
        "🤖 Generated with [Claude Code](https://claude.com/claude-code)",
    ])


def open_pr(raw: Path, title: str = "", dry_run: bool = False) -> str:
    m = RAW_NAME.search(raw.name)
    if not m:
        return f"건너뜀 (공지 파일 이름 아님): {raw.name}"
    slug, date = m["slug"], m["date"]
    branch = f"feat/news-{slug}-{date}"
    if not dry_run and run("git", "ls-remote", "--exit-code", "--heads", "origin", branch, cwd=ROOT, check=False).returncode == 0:
        return f"건너뜀 (이미 있음): {branch}"

    older = sorted(p for p in raw.parent.glob(f"news-{slug}_*.html") if p.name < raw.name)
    prev = older[-1] if older else None
    doc = existing_doc(slug)
    target = str((doc or POLICY / "_drafts" / f"news-{slug}.md").relative_to(ROOT))
    text = draft(slug, date, raw, prev, doc)
    title = title or slug
    pr_title = f"feat: 공지 '{title}' {'변경 반영' if doc else '요약 초안'}"
    if dry_run:
        return f"[dry-run] {branch} → {target}\n{pr_title}\n\n{text}"

    run("git", "fetch", "-q", "origin", "dev", cwd=ROOT)
    wt = Path(tempfile.mkdtemp(prefix="news-pr-"))
    try:
        run("git", "worktree", "add", "-q", "-b", branch, str(wt), "origin/dev", cwd=ROOT)
        out = wt / target
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        run("git", "add", target, cwd=wt)
        run("git", "commit", "-q", "-m", f"{pr_title}\n\n공지 자동 확인이 만든 AI 초안. 사람이 확인 후 병합.", cwd=wt)
        run("git", "push", "-q", "-u", "origin", branch, cwd=wt)
        url = run(GH, "pr", "create", "--base", "dev", "--head", branch, "--title", pr_title,
                  "--body", pr_body(slug, title, doc, target), cwd=wt).stdout.strip()
        return f"PR: {url}"
    finally:
        run("git", "worktree", "remove", "--force", str(wt), cwd=ROOT, check=False)
        run("git", "branch", "-D", branch, cwd=ROOT, check=False)  # 원격에 올렸으니 로컬 브랜치는 정리


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--dry-run", action="store_true", help="초안만 출력 (커밋·푸시·PR 안 함)")
    args = ap.parse_args()
    failed = 0
    for f in args.files:
        try:
            print(open_pr(f.resolve(), dry_run=args.dry_run))
        except Exception as e:
            failed += 1
            print(f"실패: {f.name} ({e})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
