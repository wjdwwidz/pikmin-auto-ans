"""모델 평가: eval/questions.md 정답 세트로 모델별 답변 품질을 채점한다.

사용:
  .venv/bin/python -m eval.run --models gpt-4.1-mini,gpt-5-mini --judge gpt-4.1
  .venv/bin/python -m eval.run --models gpt-4.1-mini --limit 3     # 앞 3문항만 (빠른 확인)
  .venv/bin/python -m eval.run --models gpt-5-mini --effort low      # 추론 강도 지정 (gpt-5 계열만, 결과 키: gpt-5-mini@low)

채점 항목 (문항마다)
  status     AI status가 기대 status(들) 중 하나인지
  suggest    AI 추천 카테고리가 기대 추천 카테고리와 같은지
  cite_valid 인용한 근거 번호가 모두 실제 문서에 있는지 (지어낸 번호 없음)
  cite_hit   정답 근거 번호를 하나 이상 포함하는지 (정답 근거가 '—'면 채점 제외)
  interp_ok  [해석]이 없는 섹션만 근거로 썼는데 '원문 해석에 근거'를 붙이지 않았는지
  content    초안 내용이 기대 답변 요지와 맞는지 (judge 모델이 채점)
결과: eval/results/eval-<시각>.md (요약표 + 문항별 표), eval/results/eval-<시각>.json (원자료)
"""
import argparse
import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from app import llm

HERE = Path(__file__).resolve().parent  # eval/
ROOT = HERE.parent
STATUSES = {"ok", "needs_review", "ask_clarify", "out_of_scope"}


def load_cases():
    """questions.md: | # | category | 문의 | 기대 status | 기대 추천 카테고리 | 기대 답변 요지 | 근거 |"""
    rows = []
    for line in (HERE / "questions.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\|\s*(\d+)\s*\|" + r"(.+)\|" * 6 + r"\s*$", line)
        if not m:
            continue
        no, cat, q, exp_status, exp_sug, expect, cites = (x.strip() for x in m.groups())
        statuses = set(exp_status.split("/"))
        assert cat in llm.CATEGORIES and statuses <= STATUSES, f"#{no} 값 확인: {cat}, {exp_status}"
        rows.append({
            "no": int(no), "category": cat, "question": q,
            "expect_status": sorted(statuses), "expect_suggested": exp_sug,
            "wrong_category": exp_sug != cat,
            "expect": expect,
            "cites": [] if cites == "—" else [c.strip() for c in cites.split(",")],
        })
    return rows


def interp_sections(category):
    """[해석] 표시가 들어 있는 섹션 번호 집합."""
    out = set()
    for f in (ROOT / "data" / "policy" / category).glob("*.md"):
        parts = re.split(r"^(#{2,3} [A-Z]{1,2}-\d{2}) ", f.read_text(encoding="utf-8"), flags=re.M)
        for head, body in zip(parts[1::2], parts[2::2]):
            body = re.split(r"^# ", body, flags=re.M)[0]  # 다음 큰 제목(# ...) 전까지만
            if "[해석]" in body:
                out.add(head.split()[-1])
    return out


INTERP = {c: interp_sections(c) for c in llm.CATEGORIES}

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "correct": {"type": "boolean"},
        "issue": {"type": "string", "description": "틀렸거나 빠진 점. 맞으면 빈 문자열"},
    },
    "required": ["correct", "issue"],
    "additionalProperties": False,
}


def judge(judge_model, case, draft):
    prompt = f"""고객센터 답변 초안이 기대 답변 요지와 사실관계가 맞는지 채점하라.
- 기대 요지의 핵심 사실이 초안에 맞게 들어 있으면 correct=true.
- 기대 요지와 모순되는 내용, 기대 요지에 없는 잘못된 단정이 있으면 correct=false.
- 표현·말투·추가 설명의 차이는 문제 삼지 않는다.

문의: {case['question']}
기대 답변 요지: {case['expect']}
초안: {draft}"""
    resp = llm.client.chat.completions.create(
        model=judge_model,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_schema",
                         "json_schema": {"name": "judge", "strict": True, "schema": JUDGE_SCHEMA}},
    )
    return json.loads(resp.choices[0].message.content), resp.usage


def run_case(model, judge_model, case, effort=None):
    t0 = time.time()
    try:
        r = llm.draft_answer(case["category"], case["question"], [], model=model, effort=effort)
    except llm.DraftError as e:
        return {**case, "error": str(e), "score": {}}
    sec = time.time() - t0

    status_ok = r["status"] in case["expect_status"]
    suggest_ok = r.get("suggested_category") == case["expect_suggested"]
    cited = r["citations"]
    cite_valid = all(s["valid"] for s in r["sources"])
    cite_hit = None if not case["cites"] else bool(set(cited) & set(case["cites"]))
    claims_interp = any("해석" in x for x in r["reasons"])
    interp_ok = not claims_interp or bool(set(cited) & INTERP[case["category"]])

    content, issue, judge_usage = None, "", None
    if judge_model:
        j, judge_usage = judge(judge_model, case, r["draft"])
        content, issue = j["correct"], j["issue"]

    return {
        **case, "model": model, "seconds": round(sec, 1),
        "status": r["status"], "citations": cited, "reasons": r["reasons"],
        "clarify_question": r["clarify_question"], "draft": r["draft"],
        "usage": r["usage"],
        "judge_tokens": (judge_usage.prompt_tokens + judge_usage.completion_tokens) if judge_usage else 0,
        "suggested": r.get("suggested_category"), "fallback": r.get("fallback"),
        "score": {"status": status_ok, "suggest": suggest_ok, "cite_valid": cite_valid, "cite_hit": cite_hit,
                  "interp_ok": interp_ok, "content": content},
        "judge_issue": issue,
    }


def rate(results, key):
    vals = [r["score"].get(key) for r in results if r["score"].get(key) is not None]
    return f"{sum(vals)}/{len(vals)}" if vals else "-"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True, help="쉼표로 구분한 모델 이름")
    ap.add_argument("--judge", default="", help="내용 채점용 모델 (비우면 내용 채점 생략)")
    ap.add_argument("--limit", type=int, default=0, help="앞에서부터 N문항만")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--repeat", type=int, default=2, help="같은 설정으로 몇 번 돌릴지 (한 묶음으로 저장, 기본 2)")
    ap.add_argument("--note", default="", help="이 실행 전에 무엇을 바꿨는지 (평가 결과 탭 '문항 이력'에 표시)")
    ap.add_argument("--effort", default="", choices=["", "minimal", "low", "medium", "high"],
                    help="추론 강도 (gpt-5 계열에만 적용, 비우면 모델 기본값)")
    args = ap.parse_args()

    cases = load_cases()
    if args.limit:
        cases = cases[: args.limit]
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    print(f"문항 {len(cases)}개 × 모델 {len(models)}개 × {args.repeat}회, judge={args.judge or '없음'}")
    from app import evaldb  # 평가 결과의 기준: data/eval.db (관리자 화면 '평가 결과' 탭에서 판정)
    batch_id = evaldb.new_batch(args.note)  # 이번 명령으로 돌린 실행들은 한 묶음
    for k in range(1, args.repeat + 1):
        if args.repeat > 1:
            print(f"\n===== {k}/{args.repeat}회 =====")
        run_once(args, cases, models, batch_id)
        if k < args.repeat:
            time.sleep(1)  # 결과 파일 이름(초 단위 시각)이 겹치지 않게


def run_once(args, cases, models, batch_id):
    all_results = {}
    for model in models:
        effort = args.effort if (args.effort and model.startswith("gpt-5")) else None
        with ThreadPoolExecutor(args.workers) as ex:
            res = list(ex.map(lambda c: run_case(model, args.judge, c, effort), cases))
        all_results[f"{model}@{effort}" if effort else model] = res
        errs = [r for r in res if r.get("error")]
        if errs:
            print(f"  {model}: 오류 {len(errs)}건 — {errs[0]['error']}")

    # 요약표
    head = f"{'모델':<20} {'상태':>7} {'추천':>7} {'근거실재':>8} {'정답근거':>8} {'해석표시':>8} {'내용':>7} {'평균초':>6} {'입력토큰':>8} {'캐시':>7} {'출력토큰':>8}"
    print("\n" + head + "\n" + "-" * len(head))
    for model, res in all_results.items():
        ok = [r for r in res if not r.get("error")]
        sec = sum(r["seconds"] for r in ok) / max(len(ok), 1)
        tin = sum(r["usage"]["input"] for r in ok)
        tc = sum(r["usage"]["cache_read"] for r in ok)
        tout = sum(r["usage"]["output"] for r in ok)
        print(f"{model:<20} {rate(ok,'status'):>7} {rate(ok,'suggest'):>7} {rate(ok,'cite_valid'):>8} {rate(ok,'cite_hit'):>8} "
              f"{rate(ok,'interp_ok'):>8} {rate(ok,'content'):>7} {sec:>6.1f} {tin:>8} {tc:>7} {tout:>8}")

    # 틀린 문항
    for model, res in all_results.items():
        bad = [r for r in res if not r.get("error") and not all(v in (True, None) for v in r["score"].values())]
        if bad:
            print(f"\n[{model}] 감점 문항")
            for r in bad:
                miss = [k for k, v in r["score"].items() if v is False]
                note = f" — {r['judge_issue']}" if r.get("judge_issue") else ""
                print(f"  #{r['no']:>2} {','.join(miss):<28} {r['question'][:30]}{note[:90]}")

    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    outdir = HERE / "results"
    outdir.mkdir(exist_ok=True)
    (outdir / f"eval-{stamp}.json").write_text(
        json.dumps({"judge": args.judge, "results": all_results}, ensure_ascii=False, indent=1), encoding="utf-8")
    md = outdir / f"eval-{stamp}.md"
    md.write_text(to_markdown(all_results, args.judge, len(cases)), encoding="utf-8")
    print(f"\n결과 표: {md.relative_to(ROOT)}")
    from app import evaldb
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "app", "data/policy"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    for line in evaldb.import_file(outdir / f"eval-{stamp}.json", commit + ("+수정중" if dirty else ""), args.note, batch_id):
        print("평가 DB에 저장:", line)


def cell(x):
    return str(x).replace("|", "\\|").replace("\n", " ")


def mark(v):
    return "-" if v is None else ("O" if v else "X")


def to_markdown(all_results, judge_model, n):
    L = [f"# 모델 평가 결과 ({datetime.now():%Y-%m-%d %H:%M})", "",
         f"- 문항: {n}개 (`eval/questions.md`)",
         f"- 내용 채점(judge): {judge_model or '없음'}",
         "- 채점 항목: **상태** 기대 상태 일치 / **근거실재** 지어낸 근거 번호 없음 / "
         "**정답근거** 정답 근거 포함 / **해석표시** '원문 해석' 표시를 맞게 사용 / **내용** 기대 요지와 사실관계 일치",
         "", "## 요약", "",
         "| 모델 | 상태 | 추천 카테고리 | 근거실재 | 정답근거 | 해석표시 | 내용 | 평균 응답(초) | 입력 토큰 | 캐시 토큰 | 출력 토큰 |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for model, res in all_results.items():
        ok = [r for r in res if not r.get("error")]
        sec = sum(r["seconds"] for r in ok) / max(len(ok), 1)
        L.append(f"| {model} | {rate(ok,'status')} | {rate(ok,'suggest')} | {rate(ok,'cite_valid')} | {rate(ok,'cite_hit')} | "
                 f"{rate(ok,'interp_ok')} | {rate(ok,'content')} | {sec:.1f} | "
                 f"{sum(r['usage']['input'] for r in ok):,} | {sum(r['usage']['cache_read'] for r in ok):,} | "
                 f"{sum(r['usage']['output'] for r in ok):,} |")
    for model, res in all_results.items():
        L += ["", f"## {model} 문항별", "",
              "| # | category | 문의 | 기대 status→실제 | 기대 추천→실제 | 근거(정답 / 실제) | 상태 | 추천 | 근거실재 | 정답근거 | 해석표시 | 내용 | 비고 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in res:
            if r.get("error"):
                L.append(f"| {r['no']} | {r['category']} | {cell(r['question'])} | 오류 | | | | | | | | | {cell(r['error'])} |")
                continue
            sc = r["score"]
            L.append(f"| {r['no']} | {r['category']} | {cell(r['question'])} | "
                     f"{'/'.join(sorted(r['expect_status']))} → **{r['status']}** | {r['expect_suggested']} → **{r['suggested']}** | "
                     f"{', '.join(r['cites']) or '—'} / {', '.join(r['citations']) or '—'} | "
                     f"{mark(sc['status'])} | {mark(sc['suggest'])} | {mark(sc['cite_valid'])} | {mark(sc['cite_hit'])} | {mark(sc['interp_ok'])} | "
                     f"{mark(sc['content'])} | {cell(r.get('judge_issue') or '')} |")
        L += ["", f"<details><summary>{model} 초안 전문</summary>", ""]
        for r in res:
            if not r.get("error"):
                L += [f"**#{r['no']} {cell(r['question'])}**", "", f"> {cell(r['draft'])}", ""]
        L += ["</details>"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
