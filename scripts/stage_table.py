"""공지 원문에 '스테이지 1 … 1.1 …' 형태의 임무 목록이 있으면 표 이미지를 만들고 요약 문서에 넣는다.

흐름: 원문 HTML → 스테이지 목록 부분 찾기 → Claude(이 맥의 Claude Code, `claude -p`)가 표 칸 문구로 정리(JSON)
      → 코드가 원문과 대조 검사 → 표 PNG 그리기 → 그 공지의 요약 문서(data/policy)에 섹션으로 반영

- 정리는 이 맥에 로그인된 Claude Code로 한다 (API 키 불필요, OpenAI 호출 없음). 그림은 코드가 그린다.
- 검사에 실패하면 이미지·문서를 바꾸지 않는다.
- 요약 문서는 url 머리말이 같은 공지의 파일만 고친다. 없으면 이미지만 만든다.

사용: python scripts/stage_table.py <원문 html> [--no-doc]
환경 변수: CLAUDE_BIN(기본: PATH 또는 ~/.local/bin/claude), STAGE_MODEL(기본 sonnet)
"""
import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "app" / "static" / "generated"
POLICY_DIR = ROOT / "data" / "policy"
SOURCES = ROOT / "data" / "sources.json"
CLAUDE_BIN = os.environ.get("CLAUDE_BIN") or shutil.which("claude") or str(Path.home() / ".local/bin/claude")
MODEL = os.environ.get("STAGE_MODEL", "sonnet")
FONT = "/System/Library/Fonts/AppleSDGothicNeo.ttc"

ITEM_RE = re.compile(r"(\d+)\.(\d+)\s+(.+?)(?=\s+\d+\.\d+\s|\s+스테이지\s*\d|\s*\*|$)")
BEGIN, END = "<!-- stage-table:begin -->", "<!-- stage-table:end -->"


# ── 1. 원문에서 스테이지 목록 찾기 ─────────────────────────
def page_text(page: str) -> str:
    m = re.search(r"<main\b.*?</main>", page, re.S)
    part = m.group(0) if m else page
    part = re.sub(r"<(script|style)\b.*?</\1>", " ", part, flags=re.S)
    part = re.sub(r"<[^>]+>", " ", part)
    return re.sub(r"\s+", " ", html.unescape(part)).strip()


def find_block(text: str) -> str | None:
    """'스테이지 1 1.1 …'부터 마지막 'n.m 임무'까지. 스테이지가 2개 이상일 때만."""
    m = re.search(r"스테이지\s*1\s+1\.1\s", text)
    if not m:
        return None
    rest = text[m.start():]
    stop = re.search(r"\s\*|\S*니다[.!]", rest)  # 각주(*)나 "~니다." 문장이 나오면 목록이 끝난 것
    block = rest[:stop.start()] if stop else rest
    return block if len(re.findall(r"스테이지\s*\d+", block)) >= 2 else None


def parse_reference(block: str) -> list[list[list[str]]]:
    """검사용: 원문 그대로의 [스테이지][단계][임무] 구조."""
    stages = []
    for part in re.split(r"스테이지\s*\d+", block)[1:]:
        rows: dict[int, list[str]] = {}
        for a, _b, task in ITEM_RE.findall(part.strip()):
            rows.setdefault(int(a), []).append(task.strip())
        stages.append([rows[k] for k in sorted(rows)])
    return stages


# ── 2. Claude로 칸 문구 정리 ──────────────────────────
PROMPT = """사용자가 보내는 것은 게임 이벤트 공지의 임무 목록이다. 표에 넣을 짧은 문구로 바꿔 JSON으로만 답하라.

규칙:
- "n.m"에서 n은 단계, m은 그 단계 안의 순서다. 같은 n은 한 줄(row)에 m 순서대로 넣는다.
- 동사를 빼고 대상+수량만 쓴다: "1,000걸음 걷기"→"1,000걸음", "버섯 2개 파괴하기"→"버섯 2개",
  "탐험 2회 완료하기"→"탐험 2회", "피크민 2마리 기르기"→"피크민 2마리", "꽃 1000송이 심기"→"꽃 1,000송이".
- 숫자는 천 단위 쉼표를 넣는다 (1500→1,500). 숫자 값은 절대 바꾸지 않는다.
- 색과 꽃 이름, 꽃 이름과 숫자 사이는 띄운다: "하양프림로즈1,500송이 심기"→"하양 프림로즈 1,500송이".
- 목록에 없는 임무를 만들지 않고, 있는 임무를 빼지 않는다.

출력 형식: {"stages": [{"rows": [["칸", "칸"], ["칸"]]}]}"""

SCHEMA = {"type": "object", "required": ["stages"], "properties": {"stages": {"type": "array", "items": {
    "type": "object", "required": ["rows"], "properties": {"rows": {"type": "array", "items": {
        "type": "array", "items": {"type": "string"}}}}}}}}


def ask_claude(block: str) -> list[list[list[str]]]:
    """도구·MCP 없이, 기본 시스템 프롬프트 대신 PROMPT만 써서 한 번 호출한다 (빈 임시 폴더에서 실행)."""
    cmd = [CLAUDE_BIN, "-p", "--output-format", "json", "--json-schema", json.dumps(SCHEMA),
           "--tools", "", "--strict-mcp-config", "--no-session-persistence",
           "--model", MODEL, "--system-prompt", PROMPT]
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run(cmd, input="목록: " + block, capture_output=True, text=True, timeout=300, cwd=tmp)
    if r.returncode != 0:
        raise RuntimeError(f"claude 실행 실패: {(r.stderr or r.stdout).strip()[:200]}")
    out = json.loads(r.stdout).get("structured_output")
    if not out:
        raise RuntimeError("claude 응답에 structured_output 없음")
    return [st["rows"] for st in out["stages"]]


# ── 3. 원문과 대조 검사 ───────────────────────────────────
def digits(s: str) -> list[str]:
    return re.findall(r"\d+", s.replace(",", ""))


def check(table, ref) -> list[str]:
    errs = []
    if len(table) != len(ref):
        return [f"스테이지 수 다름: LLM {len(table)} / 원문 {len(ref)}"]
    for si, (rows, rrows) in enumerate(zip(table, ref), 1):
        if len(rows) != len(rrows):
            errs.append(f"스테이지 {si}: 단계 수 다름 ({len(rows)} / {len(rrows)})")
            continue
        for ri, (cells, rcells) in enumerate(zip(rows, rrows), 1):
            if len(cells) != len(rcells):
                errs.append(f"스테이지 {si} {ri}단계: 임무 수 다름 ({len(cells)} / {len(rcells)})")
                continue
            for c, rc in zip(cells, rcells):
                if not c.strip() or digits(c) != digits(rc):
                    errs.append(f"스테이지 {si} {ri}단계: '{c}' ↔ 원문 '{rc}'")
    return errs


# ── 4. 표 그리기 ──────────────────────────────────────────
DARK, LIGHT, WHITE, LINE, TEXT = "#5A8A36", "#E3EFD6", "#FFFFFF", "#C8C8C8", "#222222"


def render(title: str, table, out: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont
    f_title = ImageFont.truetype(FONT, 50, index=6)  # Bold
    f_stage = ImageFont.truetype(FONT, 34, index=6)  # Bold
    f_cell = ImageFont.truetype(FONT, 28, index=0)
    ncol = max(len(r) for rows in table for r in rows)
    pad, title_h, row_h, stage_w = 40, 110, 66, 225
    measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    cell_w = max(260, max(measure.textlength(c, font=f_cell) for rows in table for r in rows for c in r) + 50)
    W = pad * 2 + stage_w + int(cell_w) * ncol
    H = pad * 2 + title_h + row_h * sum(len(rows) for rows in table)
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    x0, y = pad, pad
    d.rectangle([x0, y, W - pad, y + title_h], fill=DARK)
    d.text((W / 2, y + title_h / 2), title, font=f_title, fill=WHITE, anchor="mm")
    y += title_h
    for si, rows in enumerate(table):
        bg = WHITE if si % 2 == 0 else LIGHT
        top = y
        for r in rows:
            for ci in range(ncol):
                cx = x0 + stage_w + int(cell_w) * ci
                d.rectangle([cx, y, cx + int(cell_w), y + row_h], fill=bg, outline=LINE, width=2)
                if ci < len(r):
                    d.text((cx + cell_w / 2, y + row_h / 2), r[ci], font=f_cell, fill=TEXT, anchor="mm")
            y += row_h
        d.rectangle([x0, top, x0 + stage_w, y], fill=DARK)
        d.text((x0 + stage_w / 2, (top + y) / 2), f"스테이지{si + 1}", font=f_stage, fill=WHITE, anchor="mm")
        d.line([x0, y, W - pad, y], fill=DARK if si == len(table) - 1 else LINE, width=2)
    d.rectangle([x0, pad, W - pad, H - pad], outline="#1E1E1E", width=4)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)


# ── 5. 요약 문서에 반영 ───────────────────────────────────
def policy_file(url: str) -> Path | None:
    for f in sorted(POLICY_DIR.glob("*/*.md")):
        if re.search(rf"^url: {re.escape(url)}\s*$", f.read_text(encoding="utf-8"), flags=re.M):
            return f
    return None


def section_text(sec_id: str, title: str, table, img_url: str) -> str:
    lines = [BEGIN, f"## {sec_id} 이벤트 도전 임무 스테이지별 목록 (표 이미지)",
             "- 아래 목록은 원문 임무를 표 칸 문구로 줄인 것이다 (걷기·기르기·완료하기·심기·파괴하기 생략)."]
    for si, rows in enumerate(table, 1):
        lines.append(f"- 스테이지 {si}: " + " / ".join(f"{ri}단계 " + " + ".join(r) for ri, r in enumerate(rows, 1)))
    lines += [f"![{title}]({img_url})", END]
    return "\n".join(lines)


def update_doc(doc: Path, url: str, title: str, table, img_url: str) -> str:
    text = doc.read_text(encoding="utf-8")
    old = re.search(re.escape(BEGIN) + r"\n## ([A-Z]{1,2}-\d{2}) .*?" + re.escape(END), text, re.S)
    if old:
        sec_id = old.group(1)
        text = text[:old.start()] + section_text(sec_id, title, table, img_url) + text[old.end():]
    else:
        ids = re.findall(r"^#{2,3} ([A-Z]{1,2})-(\d{2}) ", text, flags=re.M)
        prefix = ids[0][0] if ids else "T"
        sec_id = f"{prefix}-{max([int(n) for p, n in ids if p == prefix] or [-1]) + 1:02d}"
        text = text.rstrip() + "\n\n" + section_text(sec_id, title, table, img_url) + "\n"
    doc.write_text(text, encoding="utf-8")
    src = json.loads(SOURCES.read_text(encoding="utf-8"))
    if sec_id not in src:
        src[sec_id] = url
        SOURCES.write_text(json.dumps(src, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return sec_id


# ── 전체 ─────────────────────────────────────────────────
def process(raw: Path, update_policy: bool = True) -> str:
    """결과 한 줄 요약을 돌려준다. 스테이지 목록이 없으면 빈 문자열."""
    page = raw.read_text(encoding="utf-8", errors="replace")
    block = find_block(page_text(page))
    if not block:
        return ""
    slug = re.sub(r"^news-|_\d{4}-\d{2}-\d{2}$", "", raw.stem)
    month = re.search(r"_\d{4}-(\d{2})-\d{2}$", raw.stem)
    m = re.search(r'"publishedAt":"\d{4}-(\d{2})', page) or month
    title = f"{int(m.group(1))}월 미션표"
    ref = parse_reference(block)
    table = ask_claude(block)
    errs = check(table, ref)
    if errs:
        return f"표 검사 실패({slug}): " + "; ".join(errs[:3])
    out = OUT_DIR / f"{slug}-stages.png"
    render(title, table, out)
    msg = f"표 이미지 생성: {out.relative_to(ROOT)}"
    if update_policy:
        url = f"https://pikminbloom.com/ko/news/{slug}"
        doc = policy_file(url)
        if doc:
            sec = update_doc(doc, url, title, table, f"/generated/{out.name}")
            msg += f" → {doc.relative_to(ROOT)} {sec}에 반영"
        else:
            msg += " (요약 문서 없음, 문서 반영 안 함)"
    return msg


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("raw", type=Path)
    ap.add_argument("--no-doc", action="store_true", help="요약 문서는 고치지 않고 이미지만 만든다")
    a = ap.parse_args()
    print(process(a.raw, not a.no_doc) or "스테이지 목록 없음")
