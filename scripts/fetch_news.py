"""피크민 블룸 공지(https://pikminbloom.com/ko/news) 최신 글을 data/raw/에 원문으로 저장한다.

- 목록은 사이트가 쓰는 내부 API(/post/api/blog.list)에서 최신 N개를 받는다. 공식 문서가 없는 API라 바뀌면 깨질 수 있다.
- 처음 보는 공지 → news-<페이지 이름>_<오늘 날짜>.html 로 저장
- 이미 받은 공지라도 본문(<main>)이 바뀌었으면 새 날짜로 하나 더 저장 (덮어쓰지 않음, data/raw/README.md 규칙)
- 같은 날 이미 저장한 파일이 있으면 건너뜀
- 요약(data/policy)·sources.json 반영은 사람이 직접 한다.
  예외: 본문에 '스테이지 1 … 1.1 …' 임무 목록이 있으면 scripts/stage_table.py가 표 이미지를 만들어
  그 공지의 요약 문서에 섹션으로 넣는다 (Claude Code로 정리, 원문 대조 검사 통과 시에만).

사용: python scripts/fetch_news.py [--limit 5] [--notify]
환경 변수 RAW_DIR 로 저장 폴더를 바꿀 수 있다 (테스트용).
"""
import argparse
import html
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = Path(os.environ.get("RAW_DIR") or ROOT / "data" / "raw")
BASE = "https://pikminbloom.com"
LIST_API = BASE + "/post/api/blog.list"
UA = "Mozilla/5.0 (pikmin-auto-ans news fetcher)"
KST = timezone(timedelta(hours=9))


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def latest_posts(limit: int) -> list[dict]:
    q = urllib.parse.urlencode({"locale": "ko", "limit": limit, "offset": 0, "orderBy": "-publishedAt"})
    data = json.loads(get(f"{LIST_API}?{q}"))
    return data["data"]["blogPosts"]


def body_text(page: str) -> str:
    """비교용 본문 텍스트. nonce·에셋 해시처럼 매번 바뀌는 부분을 피하려고 <main> 안의 글자만 본다."""
    m = re.search(r"<main\b.*?</main>", page, re.S)
    part = m.group(0) if m else page
    part = re.sub(r"<(script|style)\b.*?</\1>", " ", part, flags=re.S)
    part = re.sub(r"<[^>]+>", " ", part)
    return re.sub(r"\s+", " ", html.unescape(part)).strip()


def notify(msg: str) -> None:
    if sys.platform != "darwin":
        return
    script = f'display notification {json.dumps(msg, ensure_ascii=False)} with title "피크민 공지 원문 저장"'
    subprocess.run(["osascript", "-e", script], check=False)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=5, help="확인할 최신 공지 수 (기본 5)")
    ap.add_argument("--notify", action="store_true", help="새로 저장한 게 있으면 macOS 알림")
    args = ap.parse_args()

    today = datetime.now(KST).strftime("%Y-%m-%d")
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    new, changed, failed, tables = [], [], [], []

    for post in latest_posts(args.limit):
        slug = post["url"].rstrip("/").split("/")[-1]
        title = post.get("title", "")
        out = RAW_DIR / f"news-{slug}_{today}.html"
        existing = sorted(RAW_DIR.glob(f"news-{slug}_*.html"))
        if out in existing:
            continue
        try:
            page = get(BASE + post["url"]).decode("utf-8")
        except Exception as e:  # 한 공지 실패가 나머지를 막지 않게
            failed.append(f"{slug} ({e})")
            continue
        if existing:
            prev = existing[-1].read_text(encoding="utf-8", errors="replace")
            if body_text(prev) == body_text(page):
                continue
            changed.append(f"{slug} — {title}")
        else:
            new.append(f"{slug} — {title}")
        out.write_text(page, encoding="utf-8")
        try:  # 표 만들기 실패가 공지 저장을 막지 않게
            import stage_table
            if msg := stage_table.process(out):
                tables.append(msg)
        except Exception as e:
            tables.append(f"표 만들기 실패({slug}): {e}")

    print(f"[{datetime.now(KST):%Y-%m-%d %H:%M}] 최신 {args.limit}개 확인 → {RAW_DIR}")
    for label, items in (("새 공지", new), ("내용 바뀜", changed), ("실패", failed), ("스테이지 표", tables)):
        for it in items:
            print(f"  {label}: {it}")
    if not (new or changed or failed):
        print("  변경 없음")

    if args.notify and (new or changed):
        notify(f"새 공지 {len(new)}개, 바뀐 공지 {len(changed)}개를 data/raw에 저장했습니다."
               + (f" 스테이지 표: {len(tables)}건 (로그 확인)" if tables else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
