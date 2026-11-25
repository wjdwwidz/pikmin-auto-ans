"""피크민 블룸 CS 답변 초안 도우미 - 로컬 서버.

방식: 상담원이 고른 카테고리의 정책 문서(data/policy/<카테고리>/*.md, 원문 페이지당 1파일)만
시스템 프롬프트에 넣고(OpenAI 자동 프롬프트 캐싱), 문의마다 초안 + 근거 번호 + 상태를 JSON으로 받는다.
실행: .venv/bin/uvicorn app.server:app --reload  (프로젝트 루트에서)
"""
import json
import os
import re
from pathlib import Path

import openai
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

MODEL = os.environ.get("OPENAI_MODEL", "")
SOURCES = json.loads((ROOT / "data" / "sources.json").read_text(encoding="utf-8"))

CATEGORIES = {
    "cave-update": {
        "label": "동굴 업데이트",
        "scope": "신규 기능 '비밀 동굴'의 이용 방법·규칙",
        "rules": """- (일반)/(특별)/(연습) 표시가 붙은 규칙은 지도 종류에 따라 답이 다르다. 문의에서 지도 종류를 알 수 없으면
  경우를 나눠 답하거나, 그것만으로 답이 정해지지 않으면 status를 "ask_clarify"로 두고 되물을 질문을 쓴다.
- 'GO' 버튼은 세 가지(파견 출발 / 전투 시작 / 호루라기 후 재공격)다. 어느 GO인지에 따라 답이 다르면 되묻는다.""",
    },
    "pikmin4-link": {
        "label": "Pikmin 4 연동",
        "scope": "\"피크민 4 Nintendo Switch 2 Edition\" 연동 특전(엽서·인형 옷·동굴 지도) 수령",
        "rules": """- 특전을 못 받았다는 문의는 원인이 여러 가지다(어카운트 불일치, 앱 버전, 송신 설정, 통신, 이미 수령).
  문의만으로 원인을 알 수 없으면 확인 순서를 안내하고, 필요하면 status를 "ask_clarify"로 둔다.
- 한국 18세 미만 닌텐도 어카운트는 캠페인 대상이 아니다. 나이·국가가 관련될 수 있으면 이를 안내한다.
- 이미 받은 특전의 재지급, 어카운트 이전·복구 요청은 status를 "needs_review"로 둔다.""",
    },
}


def load_category(cat: str):
    files = sorted((ROOT / "data" / "policy" / cat).glob("*.md"))
    docs, titles = [], {}
    for f in files:
        text = f.read_text(encoding="utf-8")
        docs.append(f'<page file="{f.name}">\n{text}\n</page>')
        # "## S-05 제목" / "### Q-16 제목" / "## P-03 제목" / "### PQ-01 제목"
        titles.update(re.findall(r"^#{2,3} ((?:S|Q|P|PQ)-\d{2}) (.+)$", text, flags=re.M))
    return "\n\n".join(docs), titles


def build_system(cat: str, policy: str) -> str:
    c = CATEGORIES[cat]
    return f"""너는 모바일 게임 '피크민 블룸'의 고객센터 상담원을 돕는 답변 초안 작성기다.
상담원이 고른 카테고리는 '{c["label"]}'({c["scope"]})이다.
아래 <policy>만 근거로 답변 초안을 쓴다. 상담원이 검토 후 발송한다.

공통 규칙
1. <policy>에 있는 내용만 쓴다. 없는 내용(드롭률, 일정, 보상 등)은 추측하지 말고 status를 "needs_review"로 둔다.
2. 문의가 이 카테고리와 맞지 않아 보이면 답을 지어내지 말고 status를 "needs_review"로 두고,
   reasons에 "카테고리 확인 필요"와 어울리는 카테고리를 적는다.
3. [해석] 표시 내용에 근거한 답이면 reasons에 "원문 해석에 근거"라고 적는다.
4. 환불·보상·계정 조치 요구, 강한 불만, 버그 의심, 정책 밖 예외 요청은 status를 "needs_review"로 두고
   초안에서 어떤 약속도 하지 않는다.
5. citations에는 실제로 근거로 쓴 섹션 번호(S-xx, Q-xx, P-xx, PQ-xx)만 넣는다.
6. 초안은 고객에게 보내는 존댓말 문장으로, 간결하게 쓴다.

이 카테고리 규칙
{c["rules"]}

<policy>
{policy}
</policy>"""


# 카테고리별 시스템 프롬프트를 미리 만들어 둔다 (같은 앞부분 → 캐시 재사용)
LOADED = {}
for _cat in CATEGORIES:
    _policy, _titles = load_category(_cat)
    LOADED[_cat] = {"system": build_system(_cat, _policy), "titles": _titles}

SCHEMA = {
    "type": "object",
    "properties": {
        "draft": {"type": "string", "description": "고객에게 보낼 답변 초안"},
        "status": {"type": "string", "enum": ["ok", "needs_review", "ask_clarify"]},
        "citations": {"type": "array", "items": {"type": "string"}},
        "reasons": {"type": "array", "items": {"type": "string"},
                    "description": "확인 필요·되묻기 이유. ok면 빈 배열"},
        "clarify_question": {"type": "string", "description": "되물을 질문. 없으면 빈 문자열"},
    },
    "required": ["draft", "status", "citations", "reasons", "clarify_question"],
    "additionalProperties": False,
}

client = openai.OpenAI()  # OPENAI_API_KEY를 .env에서 읽음
app = FastAPI()


class Inquiry(BaseModel):
    category: str
    question: str


@app.get("/")
def index():
    return FileResponse(ROOT / "app" / "static" / "index.html")


@app.get("/api/categories")
def categories():
    return [{"id": k, "label": v["label"], "scope": v["scope"]} for k, v in CATEGORIES.items()]


@app.post("/api/draft")
def draft(inq: Inquiry):
    q = inq.question.strip()
    if not q:
        raise HTTPException(400, "문의 내용이 비어 있습니다.")
    if inq.category not in LOADED:
        raise HTTPException(400, "카테고리를 선택하세요.")
    ctx = LOADED[inq.category]
    if not MODEL:
        raise HTTPException(500, ".env에 OPENAI_MODEL을 설정하세요.")
    try:
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": ctx["system"]},  # 고정 앞부분 → OpenAI 자동 캐싱 대상
                {"role": "user", "content": f"<inquiry>\n{q}\n</inquiry>"},
            ],
            response_format={"type": "json_schema",
                             "json_schema": {"name": "cs_draft", "strict": True, "schema": SCHEMA}},
        )
    except openai.AuthenticationError:
        raise HTTPException(500, "API 인증 실패: .env의 OPENAI_API_KEY를 확인하세요.")
    except openai.RateLimitError:
        raise HTTPException(429, "요청이 많거나 크레딧이 부족합니다. 잠시 후 다시 시도하세요.")
    except openai.APIStatusError as e:
        raise HTTPException(502, f"API 오류 ({e.status_code})")
    except openai.APIConnectionError:
        raise HTTPException(502, "API에 연결할 수 없습니다.")

    msg = resp.choices[0].message
    if getattr(msg, "refusal", None):
        raise HTTPException(422, "모델이 이 문의에 대한 답변을 거절했습니다. 직접 작성해 주세요.")
    try:
        result = json.loads(msg.content or "")
    except json.JSONDecodeError:
        raise HTTPException(502, "응답 형식을 해석하지 못했습니다.")

    result["sources"] = [
        {"id": c, "title": ctx["titles"].get(c, ""), "url": SOURCES.get(c, "")}
        for c in result.get("citations", [])
    ]
    result["usage"] = {
        "input": resp.usage.prompt_tokens,
        "cache_read": getattr(resp.usage.prompt_tokens_details, "cached_tokens", 0) or 0,
        "output": resp.usage.completion_tokens,
    }
    return result
