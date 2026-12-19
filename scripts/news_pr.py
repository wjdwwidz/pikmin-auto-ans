"""새 공지·바뀐 공지를 요약 문서 초안으로 만들어 dev 앞으로 PR을 연다 (병합은 사람이 한다).

- 공지 하나 = PR 하나. 브랜치 이름: feat/news-<페이지 이름>-<받은 날짜>. 원격에 이미 있으면 건너뜀.
- 바뀐 공지: 그 공지를 요약한 기존 문서(data/policy/<카테고리>/news-<이름>.md)를 고친 초안.
- 새 공지: data/policy/_drafts/news-<이름>.md 초안. _drafts는 카테고리가 아니라 챗봇이 읽지 않는다.
  카테고리 지정·app/llm.py 설정·sources.json은 사람이 PR에서 마무리한다.
- 새 공지는 본문의 링크(<a href>)를 최대 2단계까지 따라가 관련 문서 초안을 같은 PR에 세트로 넣는다.
  예: '자세한 내용은 여기에서 확인하세요'의 '여기'.
  · 1단계(공지의 링크): pikminbloom.com 상세 페이지 → _drafts/page-<이름>.md, 도움말 개별 FAQ 글 → _drafts/faq-<번호-이름>.md
  · 2단계(1단계 상세 페이지의 링크): 도움말 개별 FAQ 글만. FAQ 글 안의 링크는 더 따라가지 않는다.
  · 다른 공지(/news/)는 그 공지의 PR이 따로 만들고, 그 밖의 사이트(스토어·SNS·지도·약관)는 따라가지 않는다.
  · 원문은 data/raw/<page|faq>-<이름>_<날짜>.html로 저장. 본문이 거의 없는 페이지('곧 업데이트 예정')는 초안을 만들지 않는다.
  링크한 쪽 초안은 '여기' 대신 관련 문서의 섹션 번호를 [연결]로 가리킨다.
- 작업 폴더를 건드리지 않도록 임시 git worktree(origin/dev 기준)에서 커밋·푸시한다.

fetch_news.py --pr 에서 불린다. 직접 쓰기: python scripts/news_pr.py <data/raw의 html 파일>... [--dry-run]
"""
import argparse
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

import openai
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_news import body_text, get  # noqa: E402

load_dotenv(ROOT / ".env")
POLICY = ROOT / "data" / "policy"
RULES = ROOT / "notes" / "policy-summary-rules.md"
BASE = "https://pikminbloom.com/ko/news/"
# launchd는 PATH가 짧아서 gh를 못 찾을 수 있다
GH = shutil.which("gh") or next((p for p in ("/opt/homebrew/bin/gh", "/usr/local/bin/gh") if Path(p).exists()), "gh")
SITE = "https://pikminbloom.com"
HELP = "https://scopelyexplore.helpshift.com"
HELP_FAQ = HELP + "/hc/ko/11-pikmin-bloom/faq/"
MAX_RELATED = 5  # 공지 하나에 붙일 관련 문서 수 상한 (1·2단계 합쳐서)
MIN_RELATED_CHARS = 500  # 본문이 이보다 짧은 관련 페이지는 초안을 만들지 않는다 (준비 중 페이지)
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


def main_part(page: str) -> str:
    m = re.search(r"<main\b.*?</main>", page, re.S)
    return m.group(0) if m else page


def classify(href: str) -> tuple[str, str, str] | None:
    """따라갈 링크면 (종류, 이름, 받을 주소). 주소는 한국어 페이지로 맞추고 앵커(#...)는 뗀다.
    page: pikminbloom.com의 공지(/news/)가 아닌 페이지. faq: 도움말의 개별 FAQ 글(/faq/<번호>-<이름>).
    그 밖(다른 공지, 도움말 첫 화면, 스토어·SNS·지도·약관)은 None."""
    u = urllib.parse.urlparse(urllib.parse.urljoin(SITE, html.unescape(href)))
    parts = [x for x in u.path.split("/") if x]
    if u.netloc == "pikminbloom.com":
        parts = [x for x in parts if x != "ko"]
        if len(parts) == 1 and parts[0] != "news":
            return "page", parts[0], f"{SITE}/ko/{parts[0]}"
    elif u.netloc == "scopelyexplore.helpshift.com" and "faq" in parts[:-1]:
        name = parts[parts.index("faq") + 1]
        if re.match(r"\d+-", name):
            return "faq", name, HELP_FAQ + name + "/"
    return None


def text_with_links(page: str) -> str:
    """AI에게 줄 본문. body_text와 같되 <a href="주소">글자</a>를 '글자(주소)'로 남긴다 ('여기' 같은 링크 글자가 뜻을 잃지 않게).
    따라가는 링크는 관련 문서의 주소(classify)와 같게 적어 AI가 짝을 찾을 수 있게 한다.
    body_text는 공지 변경 비교에 쓰이므로 건드리지 않는다."""
    def repl(m):
        href = html.unescape(m[1])
        if href.startswith("#"):  # 같은 페이지 안의 목차 링크는 글자만 남긴다
            return f" {m[2]} "
        c = classify(href)
        return f" {m[2]}({c[2] if c else urllib.parse.urljoin(SITE, href)}) "
    part = re.sub(r"<(script|style)\b.*?</\1>", " ", main_part(page), flags=re.S)
    part = re.sub(r"<a\b[^>]*?href=\"([^\"]+)\"[^>]*>(.*?)</a>", repl, part, flags=re.S)
    return body_text(f"<main>{part}</main>")


def related_links(page: str, kinds=("page", "faq")) -> list[tuple[str, str, str]]:
    """본문에서 따라갈 링크 [(종류, 이름, 받을 주소)]. 같은 페이지는 한 번만."""
    found = []
    for href in re.findall(r"<a\b[^>]*?href=\"([^\"]+)\"", main_part(page)):
        item = classify(href)
        if item and item[0] in kinds and item not in found:
            found.append(item)
    return found


def fetch_related(kind: str, name: str, url: str, date: str, raw_dir: Path) -> Path:
    """관련 페이지 원문을 data/raw/<종류>-<이름>_<날짜>.html로 저장 (같은 날 받은 게 있으면 그대로 씀)."""
    out = raw_dir / f"{kind}-{name}_{date}.html"
    if not out.exists():
        out.write_bytes(get(url))
    return out


def collect_related(raw: Path, date: str, skip_existing: bool = True) -> tuple[list[dict], list[str]]:
    """공지에서 2단계까지 따라가 받은 관련 페이지 목록과, 건너뛴 이유 목록.
    항목: {kind, name, url, raw, target, children(이 페이지가 링크한 FAQ의 url)}. 초안을 쓸 순서(FAQ 먼저)로 돌려준다."""
    items, skipped = {}, []

    def add(kind, name, url) -> bool:
        if url in items:
            return True
        if skip_existing and list(POLICY.glob(f"*/{kind}-{name}.md")):
            skipped.append(f"{url} — 이미 요약 문서가 있음")
            return False
        if len(items) >= MAX_RELATED:
            skipped.append(f"{url} — 관련 문서 상한({MAX_RELATED}개) 초과")
            return False
        try:
            path = fetch_related(kind, name, url, date, raw.parent)
        except Exception as e:  # 관련 페이지 하나가 실패해도 공지 초안은 만든다
            skipped.append(f"{url} — 받기 실패 ({e})")
            return False
        if len(body_text(path.read_text(encoding="utf-8", errors="replace"))) < MIN_RELATED_CHARS:
            skipped.append(f"{url} — 본문이 거의 없음 (준비 중일 수 있음)")
            return False
        items[url] = {"kind": kind, "name": name, "url": url, "raw": path,
                      "target": f"data/policy/_drafts/{kind}-{name}.md", "children": []}
        return True

    first = related_links(raw.read_text(encoding="utf-8", errors="replace"))
    for kind, name, url in first:  # 1단계
        add(kind, name, url)
    for kind, name, url in first:  # 2단계: 상세 페이지 안의 FAQ 글만
        if kind == "page" and url in items:
            for k2, n2, u2 in related_links(items[url]["raw"].read_text(encoding="utf-8", errors="replace"), kinds=("faq",)):
                if add(k2, n2, u2):
                    items[url]["children"].append(u2)
    order = sorted(items.values(), key=lambda x: x["kind"] != "faq")  # FAQ(잎) 먼저, 상세 페이지 나중
    return order, list(dict.fromkeys(skipped))


def used_prefixes() -> set[str]:
    ids = set()
    for f in POLICY.glob("*/*.md"):
        ids.update(re.findall(r"^#{1,3} ([A-Z]{1,2})-\d{2}", f.read_text(encoding="utf-8"), flags=re.M))
    return ids


def existing_doc(slug: str) -> Path | None:
    hits = [p for p in POLICY.glob(f"*/news-{slug}.md") if p.parent.name != "_drafts"]
    return hits[0] if hits else None


def draft_model(model: str | None = None) -> str:
    """초안을 쓰는 모델: NEWS_PR_MODEL, 없으면 서비스 모델(OPENAI_MODEL)."""
    return model or os.environ.get("NEWS_PR_MODEL") or os.environ.get("OPENAI_MODEL") or ""


def draft(slug: str, date: str, raw: Path, prev: Path | None, doc: Path | None,
          url: str = "", related: list[tuple[str, str]] = (), parent: tuple[str, str] | None = None,
          used: set[str] = frozenset(), model: str | None = None) -> str:
    """related: 본 공지와 세트로 만든 관련 문서 [(원문 주소, 초안)]. parent: 관련 페이지 초안일 때 링크를 건 공지 (제목, 주소)."""
    rules = RULES.read_text(encoding="utf-8") if RULES.exists() else ""
    example = (doc or POLICY / "community-day" / "news-dec26-communityday.md").read_text(encoding="utf-8")
    url = url or BASE + slug
    new_text = text_with_links(raw.read_text(encoding="utf-8", errors="replace"))
    taken = ", ".join(sorted(used)) or "없음"
    if doc:
        old_text = text_with_links(prev.read_text(encoding="utf-8", errors="replace")) if prev else ""
        user = (f"이 공지 본문이 바뀌었다. <current>의 기존 요약 문서를 새 원문에 맞게 고쳐라. "
                f"바뀐 사실만 고치고 섹션 번호·구조·[연결]·[절차] 표시는 유지한다. checked는 {date}로.\n\n"
                f"<current>\n{doc.read_text(encoding='utf-8')}\n</current>\n\n"
                f"<old_source>\n{old_text}\n</old_source>\n\n<new_source url=\"{url}\">\n{new_text}\n</new_source>")
    else:
        # 관련 문서는 본문이 아니라 섹션 목록(번호·제목)만 보여 준다. 본문을 주면 그 내용을 이 문서에 옮겨 써 버린다.
        rel = "".join(f"<related url=\"{u}\">\n{outline(t)}\n</related>\n" for u, t in related)
        if parent:
            head = (f"공지 '{parent[0]}'({parent[1]})에서 링크를 따라가 받은 관련 페이지다. 공지와 세트로 쓰일 요약 문서를 새로 써라. "
                    f"category는 TBD. 섹션 접두어는 영문 대문자 두 자로 정하고, 이미 쓰는 접두어({taken})와 겹치지 않게 한다.\n")
        else:
            head = (f"새 공지다. 요약 문서를 새로 써라. category는 아직 정하지 않았으니 TBD로 둔다. "
                    f"섹션 접두어는 공지 내용에 맞는 영문 대문자 하나로 정하고, 이미 쓰는 접두어({taken})와 겹치지 않게 한다.\n")
        user = (head
                + "- 머리말의 page는 이 <source> 페이지의 제목이다 (링크를 건 공지의 제목이 아니다). 한국어로만 쓴다.\n"
                "- <source>에 있는 사실만 쓴다. <related>는 다른 문서의 섹션 목록일 뿐이니 거기서 내용을 가져오지 않는다.\n"
                "- 원문에서 링크는 '글자(주소)'로 표시되어 있다. '여기에서 확인하세요'처럼 링크 글자만으로는 뜻이 없는 문장을 그대로 옮기지 않는다.\n"
                + ("- 링크 주소가 <related>의 url과 같으면 주소를 쓰지 않는다. 그 링크가 나온 섹션에 "
                   "'- [연결] <거기서 확인할 수 있는 것> (<섹션 번호>)' 줄을 쓴다. 섹션 번호는 <related> 목록에 있는 것 하나만 쓰고 "
                   "범위(XX-00~XX-05)로 쓰지 않는다. 여러 섹션이 해당하면 줄을 나눠 쓰되 링크 하나에 3줄까지.\n" if related else "")
                + "- 그 밖의 링크 중 고객 안내에 필요한 것(다른 공지, 등록·구매 페이지)만 무엇에 대한 링크인지와 주소를 일반 글자로 적는다. "
                "SNS·지도·약관 링크는 쓰지 않고, 링크만 모은 섹션을 만들지 않는다. 마크다운 링크([글자](주소))를 쓰지 않는다.\n\n"
                f"<source url=\"{url}\">\n{new_text}\n</source>\n\n{rel}")
    model = draft_model(model)
    resp = openai.OpenAI().chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": PROMPT.format(date=date, rules=rules, example=example)},
                  {"role": "user", "content": user}])
    text = resp.choices[0].message.content.strip()
    text = re.sub(r"^```\w*\n|\n```$", "", text)  # 지시를 어기고 감싼 경우
    return fix_header(text, url, date, new=not doc) + "\n"


def fix_header(text: str, url: str, date: str, new: bool) -> str:
    """머리말의 url·checked(새 문서는 category도)는 AI가 쓴 값 대신 실제 값으로 맞춘다 (관련 문서에 공지 주소를 적는 실수가 있었다)."""
    m = re.match(r"---\n(.*?)\n---\n", text, flags=re.S)
    if not m:
        return text
    head = m[1]
    for key, val in (("url", url), ("checked", date)) + ((("category", "TBD"),) if new else ()):
        line = f"{key}: {val}"
        head = re.sub(rf"^{key}:.*$", lambda _: line, head, flags=re.M) if re.search(rf"^{key}:", head, flags=re.M) else head + "\n" + line
    return f"---\n{head}\n---\n" + text[m.end():]


def outline(text: str) -> str:
    """요약 문서의 섹션 목록: '번호 제목' 한 줄씩."""
    return "\n".join(f"{i} {t}" for i, t in re.findall(r"^#{1,3} ([A-Z]{1,2}-\d{2}) (.+)$", text, flags=re.M))


def new_prefixes(text: str) -> set[str]:
    return set(re.findall(r"^#{1,3} ([A-Z]{1,2})-\d{2}", text, flags=re.M))


def pr_body(slug: str, title: str, doc: Path | None, target: str,
            related: list[tuple[str, str]] = (), skipped: list[str] = ()) -> str:
    url = BASE + slug
    if doc:
        todo = ["원문과 대조해 바뀐 사실(날짜·숫자·조건)이 맞는지",
                "새 섹션이 생겼으면 `data/sources.json`에 원문 링크 추가",
                "`app/llm.py` 카테고리 `topics`·`rules`에 반영할 게 있는지"]
    else:
        todo = ["카테고리 정하기: 기존 카테고리에 넣을지, 새 카테고리를 만들지",
                f"`{target}`를 `data/policy/<카테고리>/`로 옮기고 머리말 `category` 채우기",
                "새 카테고리면 `app/llm.py` `CATEGORIES`에 added·label·scope·topics·guide·rules·thumbnail 추가",
                "`data/sources.json`에 섹션별 원문 링크 추가",
                "챗봇에 안 넣을 공지면 이 PR을 닫기"]
        if related:
            todo.insert(2, "관련 문서 초안도 같은 카테고리로 옮기고, `[연결]`이 가리키는 섹션 번호가 맞는지")
    return "\n".join([
        "## 변경 사항",
        f"- 공지 [{title}]({url}) {'내용 변경 반영' if doc else '새 요약 문서 초안'}: `{target}`",
        *[f"- 관련 문서 초안 (공지에서 링크를 따라감): `{t}` ← {u}" for u, t in related],
        *[f"- 따라가지 않은 링크: {x}" for x in skipped],
        f"- 초안 모델: `{draft_model()}`",  # 관리자 '초안 검토' 탭이 이 줄에서 모델을 읽는다 (app/experiments.py PR_MODEL)
        "- 공지 자동 확인(`fetch_news.py --pr`)이 AI로 만든 초안. 사실 확인 전에는 병합하지 않는다.",
        "",
        "## 확인 (병합 전 사람이 할 것)",
        *[f"- [ ] {t}" for t in todo],
        "",
        "🤖 Generated with [Claude Code](https://claude.com/claude-code)",
    ])


def build_drafts(raw: Path, title: str = "", doc: Path | None = None, prev: Path | None = None,
                 model: str | None = None, skip_existing: bool = True) -> tuple[list, list, list]:
    """공지 하나의 초안 세트를 만든다 (git·PR 없음). 돌려주는 값: (files, related, skipped)
    files: [(저장소 경로, 초안)] — FAQ, 상세 페이지, 본 공지 순. related: [(원문 주소, 저장소 경로)]. skipped: 따라가지 않은 링크와 이유.
    관리자 화면의 초안 실험(app/experiments.py)도 이 함수를 쓴다 (model로 초안 모델을 바꿔 가며)."""
    m = RAW_NAME.search(raw.name)
    slug, date = m["slug"], m["date"]
    target = str((doc or POLICY / "_drafts" / f"news-{slug}.md").relative_to(ROOT))
    used = used_prefixes()
    files = []
    related, skipped = [], []
    drafts = {}  # 원문 주소 → 초안 (링크한 쪽 초안에 보여 줘 [연결]로 가리키게 한다)
    if not doc:  # 새 공지만 링크를 따라간다
        items, skipped = collect_related(raw, date, skip_existing)
        for it in items:
            rtext = draft(it["name"], date, it["raw"], None, None, url=it["url"], parent=(title or slug, BASE + slug),
                          related=[(u, drafts[u]) for u in it["children"]], used=used, model=model)
            used |= new_prefixes(rtext)
            drafts[it["url"]] = rtext
            files.append((it["target"], rtext))
            related.append((it["url"], it["target"]))
    text = draft(slug, date, raw, prev, doc, related=list(drafts.items()), used=used, model=model)
    files.append((target, text))
    return files, related, skipped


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
    files, related, skipped = build_drafts(raw, title, doc=doc, prev=prev)
    title = title or slug
    pr_title = f"feat: 공지 '{title}' {'변경 반영' if doc else '요약 초안'}" + (f" (+ 관련 문서 {len(related)}개)" if related else "")
    if dry_run:
        return f"[dry-run] {branch}\n{pr_title}\n" + "".join(f"건너뜀: {x}\n" for x in skipped) + "".join(f"\n===== {t}\n{x}" for t, x in files)

    run("git", "fetch", "-q", "origin", "dev", cwd=ROOT)
    wt = Path(tempfile.mkdtemp(prefix="news-pr-"))
    try:
        run("git", "worktree", "add", "-q", "-b", branch, str(wt), "origin/dev", cwd=ROOT)
        for t, x in files:
            out = wt / t
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(x, encoding="utf-8")
            run("git", "add", t, cwd=wt)
        run("git", "commit", "-q", "-m", f"{pr_title}\n\n공지 자동 확인이 만든 AI 초안 (초안 모델: {draft_model()}). 사람이 확인 후 병합.", cwd=wt)
        run("git", "push", "-q", "-u", "origin", branch, cwd=wt)
        url = run(GH, "pr", "create", "--base", "dev", "--head", branch, "--title", pr_title,
                  "--body", pr_body(slug, title, doc, target, related, skipped), cwd=wt).stdout.strip()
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
