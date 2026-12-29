"""AI 초안 생성: 카테고리별 정책 문서를 근거로 답변 초안 + 상태 + 근거를 JSON으로 받는다."""
import json
import os
import re
from difflib import SequenceMatcher
from datetime import datetime, timedelta, timezone
from pathlib import Path

import openai
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

MODEL = os.environ.get("OPENAI_MODEL", "")
SOURCES = json.loads((ROOT / "data" / "sources.json").read_text(encoding="utf-8"))
NEWS_URL = "https://pikminbloom.com/ko/news"
# 출처 질문 판별: 모델 판단이 흔들려서, 이런 단어가 있으면 서버가 출처 질문으로 본다
SOURCE_RE = r"주소|링크|url|원문|출처|홈페이지|사이트"
# 어느 카테고리 문서에도 없는 문의에 보내는 고정 안내 (다른 창구를 안내하지 않는다)
OUT_OF_SCOPE_REPLY = ("문의하신 내용은 이 챗봇이 안내하는 Pikmin Bloom 공식 공지·도움말 범위에 포함되어 있지 않아 "
                      "이 창구에서는 안내해 드리기 어려워요. 양해 부탁드립니다.")

CATEGORIES = {
    "cave-update": {
        "added": "2026-11-26",  # 카테고리를 넣은 날 (챗봇 목록의 최신순 기준)
        "label": "동굴 업데이트",
        "thumbnail": "https://lh3.googleusercontent.com/tWWfDmQwZIkMDbd1C55n5hSGdiFpCQOBu9oS7J0ZmwimkI5-IF5X1eLzIyxGbUwMTMJlYVaPhUinIn7PRXCY7C51S3Fe4g8JWcpd3VQWZRUa=w800-e365",  # 공지 썸네일: 카테고리를 고를 때만 표시
        "scope": "신규 기능 '비밀 동굴'의 이용 방법·규칙, 출시 기념 모종 보너스 이벤트",
        "topics": "오픈 일정, 해금 조건, 동굴 지도 획득·보관·소멸, 동굴 드론, 피크민 파견, 탐험·이동 시간, 원주생물 전투·호루라기, "
                  "평가·보물·보물 도감, 탐험 종료, 전투 후 피크민 휴식(24시간)·밀접도, 알림, "
                  "동굴 출시 기념 모종 보너스 이벤트(모종 서치 2개 확정·성장 속도 10%, ~2027-01-19)",
        "guide": {"title": "비밀 동굴 도움말",
                  "url": "https://scopelyexplore.helpshift.com/hc/ko/11-pikmin-bloom/faq/2653-secret-cave/"},
        "rules": """- (일반)/(특별)/(연습) 표시가 붙은 규칙은 지도 종류에 따라 답이 다르다. 문의에서 지도 종류를 알 수 없으면
  경우를 나눠 답하거나, 그것만으로 답이 정해지지 않으면 status를 "ask_clarify"로 두고 되물을 질문을 쓴다.
- 'GO' 버튼은 세 가지(파견 출발 / 전투 시작 / 호루라기 후 재공격)다. 'GO를 취소'하고 싶다는 문의처럼 어느 GO인지에 따라 답이 다르면
  답을 단정하지 말고 status를 "ask_clarify"로 두고 어느 GO를 눌렀는지 되묻는다(경우별 차이는 짧게 덧붙여도 된다).""",
    },
    "pikmin4-link": {
        "added": "2026-11-26",
        "label": "Pikmin 4 연동",
        "topics": "피크민 4 Nintendo Switch 2 Edition 연동 특전(엽서·인형 옷·동굴 지도) 수령, 계획력 포인트, 닌텐도 어카운트 확인·변경, "
                  "정보 재송신, 국가·연령 제한",
        "guide": {"title": "\"피크민 4\" 연동 특전 받는 방법 도움말",
                  "url": "https://scopelyexplore.helpshift.com/hc/ko/11-pikmin-bloom/faq/2629-how-to-receive-the-nintendo-switch-2-edition-dandori-academy-linked-gifts-in-pikmin-bloom/"},
        "scope": "\"피크민 4 Nintendo Switch 2 Edition\" 연동 특전(엽서·인형 옷·동굴 지도) 수령",
        "rules": """- 특전을 못 받았다는 문의는 원인이 여러 가지다(어카운트 불일치, 앱 버전, 송신 설정, 통신, 이미 수령).
  문의만으로 원인을 알 수 없으면 확인 순서를 안내하고, 필요하면 status를 "ask_clarify"로 둔다.
- 한국 18세 미만 닌텐도 어카운트는 캠페인 대상이 아니다. 나이·국가가 관련될 수 있으면 이를 안내한다.
- 이미 받은 특전의 재지급, 어카운트 이전·복구 요청은 status를 "needs_review"로 둔다.""",
    },
    "flower-forecast": {
        "added": "2026-11-27",
        "label": "12월의 빅 플라워 예보",
        "thumbnail": "https://lh3.googleusercontent.com/WiG314D_6EewR4Dd8cr12Pqu8REhfgdh2_vofgv_4JX5WTlI4mrfVU2-I7-ZSbEsJOBnPHt5hX8gWvbmBuR1ze_s2KV9qNopLmj04XB-8fI",
        "scope": "12월 이달의 꽃(애기괭이밥)·빅 플라워 예보·정수·커뮤니티 데이 일정",
        "topics": "이달의 꽃 애기괭이밥(하양·노랑·빨강·파랑), 애기괭이밥 피크민 버섯 전투 강화, 빅 플라워로 필 수 있는 꽃 "
                  "(포인세티아·설강화·샐비어·프림로즈·제라늄·애기괭이밥), 버섯 과일에서 얻는 정수, 12월 커뮤니티 데이(12/12~13)",
        "guide": {"title": "12월의 빅 플라워 예보 공지",
                  "url": "https://pikminbloom.com/ko/news/dec26-flowerforecast"},
        "rules": """- 이 공지에는 커뮤니티 데이 날짜(12/12~13)만 있다. 세부 내용(보너스·배지·티켓 등)은 별도 '12월 커뮤니티 데이' 공지에 있으므로
  그 주제는 suggested_category를 "community-day"로 둔다. 이 공지만 보고 세부 내용이 공개되지 않았다고 답하지 않는다.
- 빅 플라워가 어떤 꽃으로 필지는 '가능성'이다. 확정이나 확률을 말하지 않는다.""",
    },
    "community-day": {
        "added": "2026-11-30",
        "listed": False,  # 끝난 이벤트라 첫 화면 목록에서 뺌 (12/12~13 종료)
        "label": "12월 커뮤니티 데이",
        "thumbnail": "https://lh3.googleusercontent.com/97-lwsp1isBfVkAJJLflXbxKP8iko1MlBzLfnyY_CjoTeYT0k36pkPaeOaG_5hOjlXxRhfDrnflz0IccjoRqih0EbEoeoSd9UkfCFI_DNPY=w800-e365",
        "scope": "12월 커뮤니티 데이(12/12~13) 일정·빅 플라워 보너스·꽃 배지·모종 보너스·번들 팩·스페셜 임무 티켓",
        "topics": "커뮤니티 데이 일시(현지 시간 12/12 0:00~12/13 23:59), 애기괭이밥 빅 플라워(3시간 만개), "
                  "10,000걸음 애기괭이밥 꽃 배지(진행도 초기화·늦게 반영된 걸음·앱 실행 필요), 모종 1.5배 성장, "
                  "커뮤니티 데이 번들 팩, 스페셜 임무 티켓(구매 기간·임무 완료 기한 12/14 23:59), 앱 v159 이상",
        "guide": {"title": "12월 커뮤니티 데이 공지",
                  "url": "https://pikminbloom.com/ko/news/dec26-communityday"},
        "rules": """- 시각은 모두 현지 시간 기준이다. 시각을 안내할 때 '현지 시간'을 붙인다.
- 배지는 하루(12일 또는 13일) 안에 10,000걸음을 채워야 한다. 이틀 합산이 된다고 말하지 않는다.
- 걸음 수가 늦게 반영되어 배지를 못 받았다는 문의, 배지·임무 보상 미지급, 티켓 환불 요청은 status를 "needs_review"로 둔다.""",
    },
    "partywalk-kobe": {
        "added": "2026-11-27",
        "listed": False,  # 끝난 이벤트라 첫 화면 목록에서 뺌 (라이브 11/21~22, 온라인 11/27~29 종료)
        "label": "Pikmin Bloom Journey 고베",
        "thumbnail": "https://lh3.googleusercontent.com/rCrjLRHKq22hlqQzHPEGZwTQxqGleVtfnQzvpWfotqNBA-z2mx-mhSvkFs9p1JwRKXe4hq0-2JAXuth1rV53ddfvvrrIwg6fd0JPviq50UM=w800-e365",
        "scope": "Pikmin Bloom Journey 2026 고베(라이브 이벤트·온라인 Challenge Anywhere)와 사전 이벤트(공식 산책 파티·큰 축제 버섯) 일정·티켓·보상",
        "topics": "공식 산책 파티 기간·등록 방법·보상(파랑 수국 꽃잎 30개)·동시 참가 한도 제외, "
                  "큰 축제 버섯 미리 체험(기간·무료 전투 차감·재충전 티켓·참가자 수 표시), 이벤트 한정 풍선, 피크민 바이저, "
                  "라이브 이벤트와 온라인 이벤트 차이, 티켓 가격·구매 방법·판매 기간·환불·일시 변경, 임무 보상(배지·로제트·선물 스티커), "
                  "스페셜 스폿·축제 버섯·티켓 효과, 메리켄 파크 굿즈, 종료 후 못 받은 엽서·로제트 받기",
        "guide": {"title": "Pikmin Bloom Journey 2026 고베 참가 안내",
                  "url": "https://pikminbloom.com/ko/pikmin-journey-2026-kobe"},
        "rules": """- 산책 파티 기간은 UTC 기준(한국 시간 11/26 10:00~11/29 23:59), 큰 축제 버섯은 한국 시간 기준(11/25 9:00~11/26 23:59)이다. 시간대를 밝혀 답한다.
- 큰 축제 버섯 미리 체험은 11/26에 끝났다. 오늘 날짜가 지났으면 종료됐다고 답한다.
- 문서는 세 개다: 산책 파티 공지(K-), 참가 안내 페이지(KJ-), Challenge Anywhere 공지(CA-). 온라인 이벤트 세부(축제 버섯 출현 방식·시간대, 엽서 종류, 풍선 수령 기한)는 CA-로 답한다.
- 이벤트 날짜를 한국 시간이라고 바꿔 말하지 않는다. 원문 기준(현지 시간/UTC)을 그대로 쓰고, UTC는 문서에 적힌 한국 시간 환산을 덧붙인다.
- "어떻게"를 물으면 문의 문장을 되풀이하지 말고 방법·조건(필요한 티켓, 시간대, 표시되는 곳)을 답한다.
- 라이브 이벤트(현장, 11/21~22)와 온라인 이벤트(Challenge Anywhere, 11/27~29)를 섞지 않는다. 어느 쪽인지 모호하면 둘을 구분해 안내하거나 status를 "ask_clarify"로 둔다.
- 라이브 이벤트는 종료됐다. 지금 할 수 있는 것은 종료 후 보상 받기(KJ-05)뿐이다.
- 보상 미지급, 결제·환불 요청은 status를 "needs_review"로 둔다.""",
    },
    "holiday-event": {
        "added": "2026-11-27",
        "label": "12월 신규 데코피크민",
        "thumbnail": "https://lh3.googleusercontent.com/gSUglfgOMqw8FW08AqPS-ozCcqIQCQifRir43-xaoEjfY1rFuicjHlXrJvS1Ip5TkQxVnY5wFFZVT9tkFi2eXkIKtu8XCiU4cJA7sBQ5BA=w800-e365",
        "scope": "2026년 12월 홀리데이 이벤트(핸드벨 데코피크민) 일정·보상",
        "topics": "이벤트 기간, 도전 임무·핸드벨 데코피크민 모종, 프리미엄 이벤트 패스, 얼리 버드 보너스, 스노 글로브 임무·Mii 코스튬, "
                  "2025 장식·방울 장식 데코피크민, 특이 버섯·미스터리 상자·버섯 배틀 메가폰, 숍 아이템, 스페셜 임무 티켓, 친구 초대 모종",
        "guide": {"title": "홀리데이 이벤트 공지",
                  "url": "https://pikminbloom.com/ko/news/dec26-holidayevent"},
        "rules": """- 날짜·시간은 모두 현지 시간 기준이다. 판매·적용 기간이 항목마다 다르니(12/1~31, 12/16~1/7, 2/28 마감) 해당 항목의 기간으로 답한다.
- 공지에 없는 확률(랜덤 보상·모종 색 확률), 결제·환불 요청은 status를 "needs_review"로 둔다.""",
    },
    "journey-taipei": {
        "added": "2026-12-20",
        "label": "Pikmin Bloom Journey 타이베이",
        "thumbnail": "https://lh3.googleusercontent.com/gdG_pFqRTOtFoiY_jKOTsNfYClvqnOn4ShAyCV31SVz79G4nrBaaSZSXj0YEXZrfa3DCY4LSnXfYSa8xywms6APuGtvA2lG_TwhK1oYYIA",
        "scope": "Pikmin Bloom Journey 2027 타이베이(라이브 이벤트·온라인 Challenge Anywhere) 일정·티켓·보상",
        "topics": "타이베이 라이브 이벤트 일정·장소·입장 시간대·티켓 가격·구매 방법·판매 기간·일시 변경·환불·친구 티켓 구매, "
                  "참가 기념 굿즈, 스페셜 스폿·엽서, '로제트'·'선물 스티커'·'사진 배지' 데코피크민, 한정 풍선 Mii 코스튬, 거대 축제 버섯, "
                  "라이브와 온라인 이벤트 차이, 온라인 이벤트(Challenge Anywhere 타이베이) 일정·가격·판매 기간·임무·보상, "
                  "참가하지 못했을 때 금 모종·엽서 받기, 이벤트 티켓 구매 페이지 접속·404 오류",
        "guide": {"title": "Pikmin Bloom Journey 2027 타이베이 참가 안내",
                  "url": "https://pikminbloom.com/ko/pikmin-journey-2027-taipei"},
        "rules": """- 라이브 이벤트(현장, 2027/1/30~31)와 온라인 이벤트(Challenge Anywhere, 2027/2/19~21)를 섞지 않는다. 어느 쪽인지 모호하면 둘을 구분해 안내하거나 status를 "ask_clarify"로 둔다.
- 시간은 문서에 적힌 기준(대만 시간/현지 시간/한국 시간)을 그대로 밝혀 답한다. 한국 시간이라고 바꿔 말하지 않는다.
- 문서는 네 개다: 공지(J-), 참가 안내 페이지(PJ-), 온라인 이벤트 공지(TC-), 유료 라이브 이벤트 등록 방법 도움말(LE-). 온라인 이벤트 세부는 TC-로, 티켓 구매 절차는 LE-로 답한다.
- 보상 미지급, 결제·환불·일시 변경 요청은 status를 "needs_review"로 둔다.""",
    },
    "flower-forecast-jan27": {
        "added": "2026-12-29",
        "label": "1월의 빅 플라워 예보",
        "thumbnail": "https://lh3.googleusercontent.com/-WafWvMdhqfdo4Ue0XCooicf_EG5hqxzWt9MyWNwNR6xflO_7ojvF9MqKQ-l8VBtQUOonzSI7nyawZPJaomltUqnv2fLK0Rx-o6SUfWYow",
        "scope": "1월 이달의 꽃(크로커스)·빅 플라워 예보·정수·커뮤니티 데이 일정",
        "topics": "1월 이달의 꽃 크로커스(하양·노랑·파랑), 크로커스 피크민 버섯 전투 강화, 1월에 빅 플라워로 필 수 있는 꽃 "
                  "(매화꽃·수선화·포인세티아·호접란·애기괭이밥·크로커스), 1월에 버섯 과일에서 얻는 정수, 1월 커뮤니티 데이(1/9~10), 앱 v159.5 이상",
        "guide": {"title": "1월의 빅 플라워 예보 공지",
                  "url": "https://pikminbloom.com/ko/news/jan27-flowerforecast"},
        "rules": """- 1월 커뮤니티 데이는 날짜(1/9~10)만 공개됐다. 세부 내용(보너스·배지·티켓 등)은 추후 공개라고 답하고 지어내지 않는다.
  12월 커뮤니티 데이의 내용을 1월 것처럼 답하지 않는다.
- 빅 플라워가 어떤 꽃으로 필지는 '가능성'이다. 확정이나 확률을 말하지 않는다.
  심는 것은 일반 꽃잎(하양·노랑·빨강·파랑)이다. 특정 꽃의 꽃잎을 심으면 그 꽃이 핀다고 말하지 않는다.""",
    },
    "wagashi-event": {
        "added": "2026-12-29",
        "label": "1월 신규 데코피크민",
        "thumbnail": "https://lh3.googleusercontent.com/fhXIt5bdcpfAP98AKjHgsLIquRBzrAtrdPIa4yrJ1hvFYEOmYaui-P3onQH1uq5T7eWIZjDCgGbVNy4sMWG4jw9inXKQOl_O2YQ0GcYfuWuZ=w800-e365",
        "scope": "2027년 1월 화과자 이벤트(화과자 데코피크민) 일정·보상",
        "topics": "화과자 이벤트 기간, 도전 임무·화과자 데코피크민 모종, 프리미엄 이벤트 패스, 얼리 버드 보너스, 매화꽃 매듭 임무·Mii 코스튬, "
                  "오세치·2025 폭죽 데코피크민, 화려한 버섯·미스터리 상자·버섯 전투 메가폰, 숍 아이템(꽃 팩·선물 팩), 스페셜 임무 티켓, 친구 초대 모종",
        "guide": {"title": "화과자 이벤트 공지",
                  "url": "https://pikminbloom.com/ko/news/jan27-wagashi"},
        "rules": """- 날짜·시간은 모두 현지 시간 기준이다. 판매·적용 기간이 항목마다 다르니(1/1~31, 1/7 얼리 버드 마감, 1/13~2/7, 3/31 임무 마감) 해당 항목의 기간으로 답한다.
- 이벤트 도전 임무의 상세(임무 내용·스테이지 수)는 이벤트 시작일에 공개된다. 아직 공개 전이라고 답하고 지어내지 않는다.
- 2025 폭죽 데코피크민에는 얼음피크민(물빛)이 없다. 화과자·오세치 데코피크민에는 있다.
- 공지에 없는 확률(무작위 보상·모종 색 확률)·가격, 결제·환불 요청은 status를 "needs_review"로 둔다.""",
    },
}


# 챗봇 첫 화면의 카테고리 목록: 최근에 넣은 것부터(넣은 날이 같으면 아래에 적힌 것이 더 최신) MAX_LISTED개까지.
# 끝난 이벤트는 사람이 그 카테고리에 "listed": False를 적어 목록에서 뺀다. 날짜로 자동 판단하지 않는다
# (이벤트가 끝나도 보상 수령 기한이 남는 등 '끝났다'의 기준이 공지마다 달라서).
# 목록에서 빠진 카테고리도 문서는 그대로 쓴다: 다른 카테고리 문의의 2차 찾기·추천 대상이고, 이전 대화의 이름 표시에도 쓰인다.
MAX_LISTED = 6
_newest = sorted(enumerate(CATEGORIES), key=lambda x: (CATEGORIES[x[1]]["added"], x[0]), reverse=True)
CATEGORY_ORDER = [cid for _, cid in _newest]  # 최신순
LISTED = set([cid for cid in CATEGORY_ORDER if CATEGORIES[cid].get("listed", True)][:MAX_LISTED])  # 챗봇에서 고를 수 있는 카테고리

IMAGE_RE = r"^!\[([^\]]*)\]\((https://[^)\s]+)\)[ \t]*\n?"  # 문서 속 이미지 줄: ![설명](https://...)
# {섹션 번호: [{"alt", "url"}]} — 답변 근거 섹션의 본문 이미지(정보성)를 채팅 화면에 붙일 때 쓴다.
# 공지 썸네일은 여기 넣지 않고 CATEGORIES의 "thumbnail"로 둔다 (카테고리를 고를 때만 표시).
IMAGES = {}

SECTION_RE = r"^#{2,3} ([A-Z]{1,2}-\d{2}) (.+)$"  # "## S-05 제목" / "### Q-16 제목" / "## P-03" / "### PQ-01" / "## H-00" (영문 대문자 1~2자 + 두 자리)


def load_category(cat: str):
    """카테고리 문서 전체, {섹션 번호: 제목}, [해석] 표시가 있는 섹션 번호 집합."""
    return load_docs(sorted((ROOT / "data" / "policy" / cat).glob("*.md")))


def load_docs(files: list[Path], images: dict | None = None):
    """요약 문서 파일들 → (문서 전체, {섹션 번호: 제목}, [해석] 섹션 번호 집합). 본문 이미지는 images(기본 IMAGES)에 모은다."""
    images = IMAGES if images is None else images
    docs, titles, interp = [], {}, set()
    for f in files:
        text = f.read_text(encoding="utf-8")
        docs.append(f'<page file="{f.name}">\n{re.sub(IMAGE_RE, "", text, flags=re.M)}\n</page>')  # 이미지 주소는 AI에게 보내지 않는다
        titles.update(re.findall(SECTION_RE, text, flags=re.M))
        parts = re.split(r"^#{2,3} ([A-Z]{1,2}-\d{2}) ", text, flags=re.M)
        for sec_id, body in zip(parts[1::2], parts[2::2]):
            body = re.split(r"^# ", body, flags=re.M)[0]  # 다음 큰 제목(# ...) 전까지만
            if "[해석]" in body:
                interp.add(sec_id)
            imgs = [{"alt": a, "url": u} for a, u in re.findall(IMAGE_RE, body, flags=re.M)]
            if imgs:
                images[sec_id] = imgs
    return "\n\n".join(docs), titles, interp


def build_system(cat: str, policy: str, cats: dict | None = None) -> str:
    """cats: 카테고리 목록 (기본 CATEGORIES). 초안 실험은 여기에 임시 카테고리를 더해 넘긴다."""
    cats = cats or CATEGORIES
    if cat == ALL:
        c = {"label": "전체 카테고리", "scope": "모든 카테고리 문서를 함께 보고 다시 찾기",
             "rules": "\n".join(v["rules"] for v in cats.values())}
    else:
        c = cats[cat]
    cat_list = "\n".join(f'   - {k}: {v["label"]} — 다루는 주제: {v["topics"]}' for k, v in cats.items())
    return f"""너는 모바일 게임 '피크민 블룸'의 고객센터 상담원을 돕는 답변 초안 작성기다.
상담원이 고른 카테고리는 '{c["label"]}'({c["scope"]})이다.
아래 <policy>만 근거로 답변 초안을 쓴다. 상담원이 검토 후 발송한다.

공통 규칙
1. <policy>에 있는 내용만 쓴다. 없는 내용은 추측하지 않는다.
   - 문의 주제 자체가 어느 카테고리 문서에도 없으면(예: 계정 비밀번호, 계정 해킹) status를 "out_of_scope"로 두고,
     초안에는 이 창구에서 안내할 수 없는 내용이라고만 정중하게 쓴다. 다른 창구·방법을 지어내 안내하지 않는다.
   - 주제는 문서에 있는데 묻는 세부만 문서에 없을 때(예: 동굴 지도 드롭률, 일반 드론 사용 횟수 늘리기)도 status는 "out_of_scope"다.
     다만 "안내할 수 없다"로만 끝내지 말고, 문서에 있는 관련 기본 정보(예: 지도는 엽서에 드물게 첨부, 일반 드론은 1회·탐험 종료 후 회복)를
     먼저 안내한 뒤, 묻는 세부는 공개된 안내가 없다고 쓴다. 확인 후 다시 안내하겠다는 약속은 하지 않는다.
   - 주제는 문서에 있지만 사람의 판단이 필요하면(아래 3번) status를 "needs_review"로 둔다.
   - 문의가 단어나 짧은 구뿐이면(예: "동굴업뎃", "비밀동굴?") 특정 질문(일정, 조건 등)으로 좁혀 해석하지 않는다.
     그 주제가 무엇인지 개요를 먼저 설명하고 핵심 정보(일정·조건 등) 2~3가지를 덧붙인 뒤,
     (업데이트·신규 기능이면 오픈 일정을 핵심 정보에 꼭 포함한다)
     더 궁금한 점이 있으면 물어봐 달라고 마무리한다. 이 경우 status는 "ok"로 둔다.
     이전 대화에 같은 문의와 다른 형태의 답이 있어도 그 답을 따라 쓰지 말고 이 규칙대로 답한다.
2. 초안을 쓰기 전에 먼저 문의 주제가 아래 카테고리 중 어디에 속하는지 판단해 suggested_category에 넣는다.
   고객이 고른 카테고리와 상관없이 주제 목록만 보고 판단한다. 지금 받은 <policy>에 없는 주제라도
   다른 카테고리의 주제 목록에 있으면 그 카테고리 id를 넣는다. 어디에도 없으면 'none'. 카테고리 목록:
{cat_list}
   문의가 이 카테고리와 맞지 않으면 답을 지어내지 말고 status를 "needs_review"로 두고, reasons에
   "카테고리 확인 필요"를 적는다. 초안에는 다른 카테고리의 내용을 추측해 쓰지 말고 링크·URL도 쓰지 않는다
   (안내 페이지 링크는 시스템이 붙인다). 목록에 없는 카테고리를 안내하지 않는다.
3. 고객이 환불·보상·재지급·변경·계정 조치를 요구하거나, 강한 불만·버그 의심·정책 밖 예외를 요청하면 status를 "needs_review"로 두고
   초안에서 어떤 약속도 하지 않는다. 다만 거절만 하고 끝내지 않는다. 초안은 이 순서로 쓴다.
   - 문서에 있는 관련 규칙을 먼저 안내한다(예: 일회용 드론은 사용하면 회복되지 않음, 일반 지도는 패배·중간 종료 시 사라짐, 인형 옷 색은 변경 불가).
   - 이 창구에서는 처리나 결과를 약속드릴 수 없다고 마무리한다.
     "요청을 기록했다", "전달했다", "담당자가 확인 후 연락·안내드리겠다"처럼 후속 처리를 암시하는 말은 쓰지 않고,
     "다른 창구로 문의하라"고 넘기지도 않는다.
   - 규칙을 묻기만 하는 질문(예: "다시 받을 수 있나요?", "줄일 수 있나요?")은 요청이 아니다. 문서로 답이 정해지면 status는 "ok"다.
4. citations에는 답의 근거로 실제로 쓴 섹션 번호만 넣는다. 근거가 없으면 빈 배열.
   <policy>의 "[연결] ... (섹션 번호)" 줄은 다른 섹션의 원문 사실을 옮겨 둔 것이다. 관련 있으면 답에 반영하고 그 섹션 번호를 citations에 넣는다.
5. reasons에는 status가 "needs_review"·"ask_clarify"·"out_of_scope"인 이유만 적는다. status가 "ok"면 빈 배열.
6. 초안은 고객에게 보내는 존댓말 문장으로, 간결하게 쓴다. 단, 간결함보다 빠뜨리지 않는 것이 우선이다.
   - 답을 바꾸는 조건·예외(지도 종류 표시 (일반)/(특별)/(연습), 기능 오픈 전 여부, 대상 제외 조건)는 꼭 쓴다.
   - 문서에 확인 순서·방법이 여러 단계로 있으면 단계를 빠짐없이 쓴다.
   - "할 수 없다", "보장되지 않는다", "랜덤이다", "확정이 아니다"처럼 고객이 원하는 것을 바로 얻을 수 없다고 답할 때,
     그것을 얻는 다른 방법(원하는 것을 고를 수 있는 보상, 다른 판매·지급 경로 등)이 문서에 있으면 함께 안내한다.
   - 단, 고객 상황에 해당하지 않는 조건·절차(다른 국가 규칙, 다른 지도 종류의 절차 등)는 덧붙이지 않는다.
   채팅 화면에서 읽기 쉽게, 3문장이 넘으면 내용별로 문단을 나누고 문단 사이에 빈 줄을 하나 넣는다.
   순서나 여러 항목을 나열할 때는 한 줄에 하나씩 "- "로 시작한다. 마크다운 기호(#, **, 표)는 쓰지 않는다.
   내부 표현(<policy>, '문서', '정책 문서', 섹션 번호 S-05 같은 것)은 초안에 쓰지 않는다. "공지·도움말에 안내된 내용이 없습니다"처럼 쓴다.
7. 문의에 붙은 <today>(한국 시간 오늘 날짜)와 비교해 시제를 정한다. 아직 오지 않은 일정은
   "~에 오픈될 예정입니다"처럼 예정으로, 지난 일정은 "~에 오픈되었습니다"처럼 쓴다. 날짜가 오늘이면 시각까지 비교한다.
   날짜·시각은 문서에 적힌 기준(현지 시간/UTC/한국 시간/일본 시간)을 그대로 밝힌다. 한 시각에 두 기준을 섞지 않는다
   (UTC 시각을 '현지 시간'이라고 쓰지 않는다). UTC 시각은 "UTC 기준 ○○(한국 시간 ○○)" 형식으로 쓴다.
   날짜를 말할 때는 그 날짜가 무엇인지(판매 시작·판매 마감·이벤트 기간·수령 기한·완료 기한 등)를 함께 쓴다.
   기간은 문서에 있는 시작과 마감을 모두, 시각과 시간 기준까지 쓴다. "○월 ○일 기준으로 제한된다"처럼
   무엇의 날짜인지 알 수 없는 표현은 쓰지 않는다. 문서에 시작이나 마감 중 하나만 있으면 있는 것만 쓰고 지어내지 않는다.
8. 고객이 답변의 원문·공지·출처·링크·주소를 물으면 asks_source를 true로 둔다. 출처 안내 문장과 주소는
   시스템이 붙이므로 초안에는 주소를 쓰지 않는다(필요하면 짧은 인사만). 그 밖에는 asks_source를 false로 둔다.

이 카테고리 규칙
{c["rules"]}

<policy>
{policy}
</policy>"""


def build_schema(section_ids: list[str], cats: dict | None = None) -> dict:
    return {
        "type": "object",
        "properties": {
            "suggested_category": {"type": "string", "enum": [*(cats or CATEGORIES), "none"]},
            "found_in_policy": {"type": "boolean",
                                "description": "<policy> 안에서 문의에 답할 근거를 찾았으면 true"},
            "draft": {"type": "string", "description": "고객에게 보낼 답변 초안"},
            "status": {"type": "string", "enum": ["ok", "needs_review", "ask_clarify", "out_of_scope"]},
            # 근거 번호는 이 카테고리 문서에 실제로 있는 번호 중에서만 고를 수 있다
            "citations": {"type": "array", "items": {"type": "string", "enum": section_ids}},
            "reasons": {"type": "array", "items": {"type": "string"},
                        "description": "needs_review·ask_clarify·out_of_scope인 이유. ok면 빈 배열"},
            "clarify_question": {"type": "string", "description": "되물을 질문. 없으면 빈 문자열"},
            "asks_source": {"type": "boolean",
                            "description": "고객이 공지·원문·출처의 주소나 링크를 달라고 했으면 true (예: '공지 주소 줘', '원문 링크', '어디서 보고 알려줘')"},
        },
        "required": ["suggested_category", "found_in_policy", "draft", "status", "citations", "reasons", "clarify_question", "asks_source"],
        "additionalProperties": False,
    }


# 카테고리별 시스템 프롬프트·스키마를 미리 만들어 둔다 (같은 앞부분 → 캐시 재사용)
ALL = "_all"  # 다른 카테고리까지 함께 찾아볼 때 쓰는 '전체 문서' 컨텍스트

LOADED = {}
for _cat in CATEGORIES:
    _policy, _titles, _interp = load_category(_cat)
    LOADED[_cat] = {"system": build_system(_cat, _policy), "titles": _titles, "interp": _interp,
                    "schema": build_schema(sorted(_titles))}

_all_docs, _all_titles, _all_interp = [], {}, set()
for _cat in CATEGORIES:
    _policy, _titles, _interp = load_category(_cat)
    _all_docs.append(f'<category id="{_cat}">\n{_policy}\n</category>')
    _all_titles.update(_titles); _all_interp |= _interp
LOADED[ALL] = {"system": build_system(ALL, "\n\n".join(_all_docs)), "titles": _all_titles,
               "interp": _all_interp, "schema": build_schema(sorted(_all_titles))}

INTERP_NOTE = "원문 해석에 근거"


def page_urls(cat: str) -> list[str]:
    """카테고리 문서 머리말의 원문 url 목록 (출처를 물으면 서버가 이 주소를 붙인다)."""
    out = []
    for f in sorted((ROOT / "data" / "policy" / cat).glob("*.md")):
        m = re.search(r"^url: (https://\S+)", f.read_text(encoding="utf-8"), flags=re.M)
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out


PAGES = {_cat: page_urls(_cat) for _cat in CATEGORIES}


def category_guide(cat: str) -> str:
    """카테고리를 잘못 골랐을 때 초안 끝에 서버가 붙이는 고정 안내 문구."""
    c = CATEGORIES[cat]
    if cat not in LISTED:  # 첫 화면 목록에 없는 카테고리는 '선택해 달라'고 하지 않고 안내 페이지만 알려 준다
        return (f'관련 안내: "{c["label"]}"\n'
                f'아래 안내 페이지를 확인해 주세요.\n'
                f'{c["guide"]["title"]}: {c["guide"]["url"]}')
    return (f'추천 질문 카테고리: "{c["label"]}"\n'
            f'처음 화면에서 "{c["label"]}"을(를) 선택해 다시 문의해 주시거나, 아래 안내 페이지를 확인해 주세요.\n'
            f'{c["guide"]["title"]}: {c["guide"]["url"]}')

client = openai.OpenAI()  # OPENAI_API_KEY를 .env에서 읽음


class DraftError(Exception):
    """초안 생성 실패 (관리자 화면에 사유 표시)."""


def _call(ctx: dict, messages: list, model: str, effort: str | None = None):
    extra = {"reasoning_effort": effort} if effort else {}  # 추론 모델(gpt-5 계열)만
    try:
        resp = client.chat.completions.create(
            model=model, **extra,
            messages=[{"role": "system", "content": ctx["system"]}, *messages],
            response_format={"type": "json_schema",
                             "json_schema": {"name": "cs_draft", "strict": True, "schema": ctx["schema"]}},
        )
    except openai.AuthenticationError:
        raise DraftError("API 인증 실패: .env의 OPENAI_API_KEY를 확인하세요.")
    except openai.RateLimitError:
        raise DraftError("요청이 많거나 크레딧이 부족합니다.")
    except openai.APIStatusError as e:
        raise DraftError(f"API 오류 ({e.status_code})")
    except openai.APIConnectionError:
        raise DraftError("API에 연결할 수 없습니다.")
    msg = resp.choices[0].message
    if getattr(msg, "refusal", None):
        raise DraftError("모델이 답변을 거절했습니다. 직접 작성해 주세요.")
    try:
        return json.loads(msg.content or ""), resp.usage
    except json.JSONDecodeError:
        raise DraftError("응답 형식을 해석하지 못했습니다.")


def today_kst() -> str:
    """한국 시간 기준 지금 (예: 2026-11-26 (목) 19:30 KST)."""
    now = datetime.now(timezone(timedelta(hours=9)))
    return now.strftime("%Y-%m-%d") + f" ({'월화수목금토일'[now.weekday()]}) " + now.strftime("%H:%M KST")


def paragraphize(text: str, per: int = 2) -> str:
    """줄바꿈이 하나도 없는 3문장 이상 답변을 per문장씩 문단으로 나눈다. 이미 줄을 나눴으면 그대로 둔다."""
    text = text.strip()
    if "\n" in text:
        return text
    sentences = re.split(r"(?<=[.!?])\s+", text)
    if len(sentences) < 3:
        return text
    return "\n\n".join(" ".join(sentences[i:i + per]) for i in range(0, len(sentences), per))


def draft_answer(category: str, question: str, history: list[tuple[str, str]],
                 model: str | None = None, effort: str | None = None) -> dict:
    """history: 같은 고객의 이전 (문의, 최종 답변) 목록. 대화 맥락으로만 쓴다."""
    model = model or MODEL
    if not model:
        raise DraftError(".env에 OPENAI_MODEL을 설정하세요.")
    messages = []
    for q, a in history[-5:]:
        messages += [{"role": "user", "content": f"<inquiry>\n{q}\n</inquiry>"},
                     {"role": "assistant", "content": a}]
    # 오늘 날짜는 시스템 프롬프트가 아니라 마지막 문의에 붙인다 (시스템 프롬프트 캐시 유지)
    messages.append({"role": "user", "content": f"<today>{today_kst()}</today>\n<inquiry>\n{question}\n</inquiry>"})

    # 1차: 고객이 고른 카테고리 문서만
    ctx = LOADED[category]
    result, usage = _call(ctx, messages, model, effort)
    usages = [usage]
    first_sug = result.get("suggested_category")
    # 출처(원문 주소) 질문은 내용 질문이 아니므로 다른 카테고리로 넘기거나 전체 문서를 다시 찾지 않는다
    asks_source = bool(result.get("asks_source") or re.search(SOURCE_RE, question, flags=re.I))
    result["asks_source"] = asks_source
    if asks_source:
        result["suggested_category"] = first_sug = category
        result["found_in_policy"] = True

    # 2차: 다른 카테고리 주제이거나, 고른 문서에서 답을 못 찾았으면 전체 문서로 다시 찾기
    result["fallback"] = None
    other_topic = first_sug in CATEGORIES and first_sug != category
    if other_topic or not result.get("found_in_policy", True):
        second, usage2 = _call(LOADED[ALL], messages, model, effort)
        usages.append(usage2)
        reason = "다른 카테고리 주제" if other_topic else "고른 카테고리 문서에 답 없음"
        if second.get("found_in_policy"):
            result, ctx = second, LOADED[ALL]
            result["fallback"] = {"used": True, "reason": reason}
        else:
            result["fallback"] = {"used": False, "reason": reason + " → 전체 문서에서도 못 찾음"}
            if not other_topic:  # 어느 문서에도 없는 주제 → 서버가 범위 밖으로 확정
                result["status"] = "out_of_scope"

    # 추천 카테고리: 1차·2차 중 고른 카테고리와 다르다고 본 판단이 있으면 그것을 쓴다
    sug = result.get("suggested_category")
    if not (sug in CATEGORIES and sug != category) and other_topic:
        sug = first_sug
    result["suggested_category"] = sug

    # 어느 카테고리에도 없는 문의는 모델 초안 대신 정해진 안내 문구로 답한다.
    # (모델이 '다른 지원 창구를 이용하라'처럼 문서에 없는 창구를 지어내는 것을 막는다)
    # 주제는 문서에 있고 세부만 없는 out_of_scope(추천 카테고리가 있음)는 기본 정보 안내가 필요해 모델 초안을 쓴다.
    if result["status"] == "out_of_scope" and sug not in CATEGORIES:
        result["draft"] = OUT_OF_SCOPE_REPLY
        result["citations"] = []

    # 모델이 문단을 나누지 않고 한 덩어리로 쓴 경우, 서버가 2문장씩 문단으로 나눈다.
    result["draft"] = paragraphize(result["draft"])

    # 다른 카테고리가 맞다고 판단하면, 그 카테고리의 공식 안내 페이지 링크를 서버가 초안에 붙인다.
    # (URL을 모델이 쓰지 않게 해서 존재하지 않는 주소를 막는다)
    result["redirect"] = None
    if sug in CATEGORIES and sug != category:
        g = CATEGORIES[sug]["guide"]
        result["redirect"] = {"from": category, "to": sug, "label": CATEGORIES[sug]["label"], **g}
        result["draft"] = (result["draft"].rstrip() + "\n\n" + category_guide(sug))

    # 출처를 물으면 안내 문장과 이 카테고리 문서의 원문 주소를 서버가 붙인다 (모델이 주소를 쓰지 않게)
    if asks_source:
        result["citations"] = []
        urls = PAGES.get(category) or [u for v in PAGES.values() for u in v]
        result["draft"] = (f"이 챗봇은 Pikmin Bloom 공식 공지({NEWS_URL})와 도움말을 바탕으로 답변해요.\n"
                           "이 카테고리의 원문은 아래에서 확인하실 수 있어요.\n" + "\n".join(urls))

    # '원문 해석' 표시는 모델이 아니라 서버가 판정한다:
    # 인용한 섹션 중 [해석] 표시가 있는 섹션이 있을 때만 붙인다.
    result["reasons"] = [x for x in result["reasons"] if "해석" not in x]
    result["interpretation"] = [c for c in result["citations"] if c in ctx["interp"]]
    if result["interpretation"]:
        result["reasons"].append(f"{INTERP_NOTE} ({', '.join(result['interpretation'])})")

    # enum으로 막았지만, 혹시 모를 형식 오류에 대비해 근거 번호 실재 여부를 표시
    result["sources"] = [
        {"id": c, "title": ctx["titles"].get(c, ""), "url": SOURCES.get(c, ""),
         "valid": c in ctx["titles"]}
        for c in result.get("citations", [])
    ]
    result["usage"] = {  # 2차 호출이 있으면 합산
        "input": sum(u.prompt_tokens for u in usages),
        "cache_read": sum(getattr(u.prompt_tokens_details, "cached_tokens", 0) or 0 for u in usages),
        "output": sum(u.completion_tokens for u in usages),
        "calls": len(usages),
    }
    result["model"] = model
    # 이전 답변과 거의 같은 답이 또 나오면, 새 대화를 시작해 보라는 안내를 서버가 붙인다
    result["repeated"] = any(a and SequenceMatcher(None, _norm(a), _norm(result["draft"])).ratio() >= REPEAT_RATIO
                             for _, a in history[-3:])
    if result["repeated"]:
        result["draft"] = result["draft"].rstrip() + "\n\n" + REPEAT_NOTE
    return result


# ---------- 초안 검토 (관리자 화면 '초안 검토' 탭, app/experiments.py) ----------
EXPERIMENT = "experiment"  # 실험용 임시 카테고리 id (CATEGORIES에는 넣지 않는다)


def experiment_context(doc_dir: Path, label: str) -> dict:
    """아직 카테고리가 아닌 요약 초안 폴더를 임시 카테고리로 삼아 답변용 컨텍스트를 만든다.
    주제 목록은 초안의 섹션 제목으로 대신한다. 서비스 카테고리(LOADED)·IMAGES는 건드리지 않는다."""
    policy, titles, interp = load_docs(sorted(doc_dir.glob("*.md")), images={})
    cats = {**CATEGORIES, EXPERIMENT: {"label": label, "scope": label, "topics": ", ".join(titles.values()), "rules": ""}}
    return {"system": build_system(EXPERIMENT, policy, cats), "titles": titles, "interp": interp,
            "schema": build_schema(sorted(titles), cats)}


def experiment_answer(ctx: dict, question: str, model: str | None = None) -> dict:
    """실험용 답변: 초안 세트만 근거로 1차 호출 한 번 (전체 문서로 다시 찾기·다른 카테고리 안내는 하지 않는다)."""
    model = model or MODEL
    if not model:
        raise DraftError(".env에 OPENAI_MODEL을 설정하세요.")
    result, usage = _call(ctx, [{"role": "user", "content": f"<today>{today_kst()}</today>\n<inquiry>\n{question}\n</inquiry>"}], model)
    return {"draft": paragraphize(result["draft"]), "status": result["status"], "reasons": result["reasons"],
            "suggested_category": result.get("suggested_category"), "found_in_policy": result.get("found_in_policy"),
            "sources": [{"id": c, "title": ctx["titles"].get(c, "")} for c in result.get("citations", [])],
            "usage": {"input": usage.prompt_tokens, "output": usage.completion_tokens}, "model": model}


REPEAT_RATIO = 0.65  # 이전 답변과 이 이상 비슷하면 '반복'으로 본다
REPEAT_NOTE = "같은 답변이 반복된다면 위쪽의 '새 대화' 버튼을 눌러 새 대화를 시작해 보세요."


def _norm(s: str) -> str:
    """비교용: 이미 붙은 반복 안내를 빼고 공백을 없앤다."""
    return re.sub(r"\s+", "", s.replace(REPEAT_NOTE, ""))
