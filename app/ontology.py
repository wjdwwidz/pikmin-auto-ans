"""온톨로지: data/ontology/*.yaml 을 읽어 개념·관계 그래프 하나로 합치고 검사한다.

- 화면(/ontology)이 쓰는 JSON 을 만든다: build()
- 검사만 돌리기: python -m app.ontology  (make ontology-check). 문제가 있으면 종료 코드 1.

이 모듈은 OpenAI 를 쓰지 않는다. 답변 생성(app/llm.py)과는 아직 연결돼 있지 않다.
"""
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
ONTOLOGY_DIR = ROOT / "data" / "ontology"
POLICY_DIR = ROOT / "data" / "policy"
SOURCES_FILE = ROOT / "data" / "sources.json"

# 문장 목록으로 다루는 항목 (문장마다 {text, sources} 로 쓸 수 있다)
STATEMENT_KEYS = ("facts", "rules", "exceptions", "steps")
# 그 밖에 기존 초안이 쓰던 항목: 화면에 이름표만 바꿔 그대로 보여 준다
EXTRA_LABELS = {
    "list": "목록", "examples": "예", "variants": "구분", "end_conditions": "끝나는 조건", "on_end": "끝나면",
    "clarify_question": "되물을 질문", "applies_to": "대상", "subtypes": "하위 종류", "contains": "포함", "has": "가진 것",
}
KNOWN_KEYS = {"type", "name", "definition", "synonyms", "is_a", "part_of", "periods", "interpretation_rules",
              "conflict_note", "sources", "anchor", "ambiguous", *STATEMENT_KEYS, *EXTRA_LABELS}
SECTION_RE = re.compile(r"^#{2,3}\s+([A-Z]{1,3}-\d{2})\s+(.*)$")


def _statements(items, where: str, issues: list) -> list[dict]:
    out = []
    for it in items or []:
        if isinstance(it, str):
            out.append({"text": it, "sources": []})
        elif isinstance(it, dict) and set(it) <= {"text", "sources"} and isinstance(it.get("text"), str):
            out.append({"text": it["text"], "sources": list(it.get("sources") or [])})
        else:
            # YAML 에서 쉼표·콜론 때문에 문장이 잘못 쪼개진 경우가 여기로 온다
            issues.append({"level": "error", "where": where, "message": f"문장을 읽지 못함(따옴표 필요?): {it!r}"})
    return out


def load_sections() -> dict:
    """정책 문서의 섹션 ID → 제목·카테고리·문서 이름·원문 주소."""
    urls = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    sections = {}
    for f in sorted(POLICY_DIR.glob("*/*.md")):
        page = ""
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.startswith("page:"):
                page = line[5:].strip().strip('"')
            m = SECTION_RE.match(line)
            if m:
                title = re.sub(r"\s*\[[^\]]*\]\s*$", "", m.group(2)).strip()
                sections[m.group(1)] = {"title": title, "category": f.parent.name, "page": page,
                                        "file": f"data/policy/{f.parent.name}/{f.name}", "url": urls.get(m.group(1))}
    return sections


def build() -> dict:
    schema = yaml.safe_load((ONTOLOGY_DIR / "_schema.yaml").read_text(encoding="utf-8"))
    types, predicates = schema["types"], schema["predicates"]
    sections = load_sections()
    issues: list[dict] = []
    concepts: dict[str, dict] = {}
    raw_relations: list[tuple[str, object]] = []
    categories: dict[str, dict] = {}

    for f in sorted(ONTOLOGY_DIR.glob("*.yaml")):
        if f.name.startswith("_"):
            continue
        doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        meta = doc.get("meta") or {}
        cat = meta.get("category") or f.stem
        categories[cat] = {"id": cat, "label": meta.get("label") or cat, "version": str(meta.get("version", "")),
                           "checked": str(meta.get("checked", "")), "file": f"data/ontology/{f.name}",
                           "unknowns": list(doc.get("unknowns") or [])}
        for cid, body in (doc.get("concepts") or {}).items():
            cid, body = str(cid), body or {}
            where = f"{f.name} · {cid}"
            if cid in concepts:
                issues.append({"level": "error", "where": where, "message": f"개념 ID 중복 ({concepts[cid]['category']} 에도 있음)"})
                continue
            for k in set(body) - KNOWN_KEYS:
                issues.append({"level": "error", "where": where, "message": f"모르는 항목: {k}"})
            c = {"id": cid, "name": body.get("name") or cid, "category": cat, "type": body.get("type") or "개념",
                 "definition": body.get("definition") or "", "synonyms": [str(s) for s in body.get("synonyms") or []],
                 "is_a": body.get("is_a"), "part_of": body.get("part_of"), "anchor": bool(body.get("anchor")),
                 "ambiguous": bool(body.get("ambiguous")), "conflict_note": (body.get("conflict_note") or "").strip(),
                 "sources": list(body.get("sources") or []), "periods": [], "interpretations": [], "extra": []}
            if c["type"] not in types:
                issues.append({"level": "error", "where": where, "message": f"정의 안 된 종류: {c['type']}"})
            for k in STATEMENT_KEYS:
                c[k] = _statements(body.get(k), where, issues)
            for p in body.get("periods") or []:
                if not isinstance(p, dict) or not p.get("what") or not (p.get("start") or p.get("end")) or set(p) - {"what", "start", "end", "tz"}:
                    issues.append({"level": "error", "where": where, "message": f"날짜를 읽지 못함: {p!r}"})
                    continue
                c["periods"].append({"what": p["what"], "start": str(p.get("start") or ""), "end": str(p.get("end") or ""),
                                     "tz": str(p.get("tz") or "")})
            for r in body.get("interpretation_rules") or []:
                r = r if isinstance(r, dict) else {"text": str(r)}
                c["interpretations"].append({"text": r.get("text", ""), "basis": str(r.get("basis") or "")})
            for k, label in EXTRA_LABELS.items():
                if k in body:
                    v = body[k]
                    if isinstance(v, dict):
                        v = [f"{a}: " + (" — ".join(f"{x} {y}" for x, y in b.items()) if isinstance(b, dict) else str(b))
                             for a, b in v.items()]
                    c["extra"].append({"label": label, "items": [str(x) for x in v] if isinstance(v, list) else [str(v)]})
            concepts[cid] = c
        raw_relations += [(f.name, r) for r in doc.get("relations") or []]

    # 근거 섹션 검사
    cited: set[str] = set()

    def check_sources(ids, where):
        for s in ids:
            if s in sections:
                cited.add(s)
            else:
                issues.append({"level": "error", "where": where, "message": f"없는 섹션 ID: {s}"})

    for c in concepts.values():
        where = f"{c['category']} · {c['id']}"
        check_sources(c["sources"], where)
        own = bool(c["sources"])
        for k in STATEMENT_KEYS:
            for st in c[k]:
                check_sources(st["sources"], where)
                own = own or bool(st["sources"])
                if not st["sources"] and not c["sources"]:
                    issues.append({"level": "error", "where": where, "message": f"근거 없는 문장: {st['text'][:40]}"})
        if not own and not c["anchor"]:
            issues.append({"level": "error", "where": where, "message": "근거 섹션이 없음 (기본 용어면 anchor: true)"})

    # 관계: 파일에 적힌 것 + 개념의 is_a / part_of
    edges, seen = [], set()

    def add_edge(s, p, o, where, sources=(), note="", interpretation=False):
        for end in (s, o):
            if end not in concepts:
                issues.append({"level": "error", "where": where, "message": f"정의 안 된 개념: {end}"})
                return
        if p not in predicates:
            issues.append({"level": "error", "where": where, "message": f"정의 안 된 관계: {p}"})
            return
        if (s, p, o) in seen:
            return
        seen.add((s, p, o))
        check_sources(sources, where)
        edges.append({"s": s, "p": p, "o": o, "sources": list(sources), "note": note, "interpretation": interpretation})

    for fname, r in raw_relations:
        where = f"{fname} · 관계 {r}"
        if isinstance(r, list) and len(r) == 3:
            add_edge(str(r[0]), str(r[1]), str(r[2]), where)
        elif isinstance(r, dict) and {"s", "p", "o"} <= set(r) and set(r) <= {"s", "p", "o", "sources", "note", "interpretation"}:
            add_edge(str(r["s"]), str(r["p"]), str(r["o"]), where, r.get("sources") or [], str(r.get("note") or ""),
                     bool(r.get("interpretation")))
        else:
            issues.append({"level": "error", "where": where, "message": "관계 형식이 틀림"})
    for c in concepts.values():
        for p in ("is_a", "part_of"):
            if c[p]:
                add_edge(c["id"], p, str(c[p]), f"{c['category']} · {c['id']} · {p}")  # 근거는 개념의 sources 와 같다

    uncited = [s for s in sections if s not in cited]
    for cat in categories.values():
        mine = [s for s, v in sections.items() if v["category"] == cat["id"]]
        cat["sections"] = len(mine)
        cat["cited"] = sum(1 for s in mine if s in cited)
        cat["concepts"] = sum(1 for c in concepts.values() if c["category"] == cat["id"])
    return {"types": types, "predicates": predicates, "categories": list(categories.values()),
            "concepts": list(concepts.values()), "edges": edges, "sections": sections, "uncited": uncited, "issues": issues}


def main() -> int:
    data = build()
    print(f"개념 {len(data['concepts'])}개 · 관계 {len(data['edges'])}개 · "
          f"문서 섹션 {len(data['sections'])}개 중 {len(data['sections']) - len(data['uncited'])}개 연결")
    for c in data["categories"]:
        print(f"  {c['id']:<16} 개념 {c['concepts']:>3} · 섹션 {c['cited']}/{c['sections']} · 문서에 없는 정보 {len(c['unknowns'])}")
    if data["uncited"]:
        print("온톨로지가 아직 근거로 쓰지 않은 섹션:", ", ".join(data["uncited"]))
    for i in data["issues"]:
        print(f"[{i['level']}] {i['where']}: {i['message']}")
    return 1 if data["issues"] else 0


if __name__ == "__main__":
    sys.exit(main())
