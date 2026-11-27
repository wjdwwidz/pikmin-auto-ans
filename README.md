# 🌱 Pikmin Bloom QnA 챗봇 

#### Pikmin bloom 누구나 쉽게 즐기자 ! 🎵

지역 오프라인 활동 기반으로 플레이하는 pikmin bloom 은 닌텐도의 Pikmin 시리즈에서 출발했습니다. 

신규 이벤트는 어플 내 공지사항, Pikmin bloom 공식 뉴스 페이지와 Pikmin Bloom Help Center 등에서 정보를 찾을 수 있는데요,
이렇게 각자 다른 사이트로 하이퍼링크를 타고 들어가야 하는 경우가 많았습니다. 

![alt text](image.png)
![alt text](image-1.png)


그래서 흩어져있는 공식 공지들과 FAQ를 근거로 문의에 답해주는 챗봇을 만들었습니다 !



> Nintendo, Niantic의 공식 서비스와 관계가 없습니다.

## 구성
### 1. 고객 화면
문의할 카테고리를 고르고 질문하면 답변을 받는 화면입니다. 

초기 진입시 카테고리 선택 → 질문 → 답변 순서로 진행됩니다.

<table>
<tr>
<td align="center"><img src="docs/images/news-list.png" width="420"></td>
<td align="center"><img src="docs/images/chat-flow.png" width="360"></td>
</tr>
<tr>
<td align="center">공식 <a href="https://pikminbloom.com/ko/news">뉴스 및 이벤트 소개</a> 목록</td>
<td align="center">챗봇의 카테고리 선택 화면</td>
</tr>
</table>

카테고리는 공식 [뉴스 및 이벤트 소개](https://pikminbloom.com/ko/news) 목록의 공지를 기준으로 만듭니다. 공지 하나가 카테고리 하나가 되고, 그 공지와 관련 FAQ가 해당 카테고리의 근거 문서가 됩니다.

AI의 내부 판단(상태, 근거 번호)은 고객에게 보이지 않습니다.

### 2. 관리자 화면 (review 모드)
관리자 화면에서 문의마다 AI 판단 상태, 근거 문서, 고객에게 보낸 답변, 토큰 사용량을 볼 수 있습니다.

- 답변 모드(`ANSWER_MODE`): 
  - `auto`모드는 AI 답변을 바로 보내고 관리자 화면에서 답변을 검증할 수 있습니다.
  - `review`모드는 관리자가 AI답변을 검토, 승인한 뒤에 고객에게 전송합니다.


- AI 초안과 판단(`status`), 근거 섹션과 원문 링크를 확인하고, 답변을 고쳐 승인하거나 초안을 다시 만듭니다.


<img src="docs/images/admin.png" width="800">

## 구조

<img src="docs/images/architecture.png" width="900">

코드 단위의 상세 구조는 [architecture-detail.png](docs/images/architecture-detail.png)에 있습니다.

## 동작 방식

```
고객이 카테고리 선택 + 질문
  → 선택한 카테고리의 정책 문서만 모델에 전달 (근거 범위를 좁힘)
  → 모델이 JSON으로 답변 생성: status, 근거 섹션 번호, 추천 카테고리, 답변
  → 서버가 후처리
       · 근거 번호: 실제 문서 섹션 목록(enum)에서만 고르게 함
       · 고른 문서에 답이 없으면 → 다른 카테고리 문서에서 한 번 더 찾음
       · 그래도 없으면 → out_of_scope 관련 없는 문의로 판단하여 상태로 처리하고 정해진 안내 문구로 응답
       · 공식 링크와 추천 카테고리 안내는 서버가 붙임 (모델이 URL을 지어내지 않도록)
  → auto: 바로 전송 모드 / review: 관리자 승인 후 전송 모드
```

| status | 의미 |
|---|---|
| `ok` | 문서를 근거로 바로 답할 수 있음 |
| `needs_review` | 주제는 문서에 있지만 사람 판단이 필요함 (환불, 불만, 버그 등) |
| `ask_clarify` | 고객 상황을 알아야 답이 정해짐 |
| `out_of_scope` | 어느 카테고리 문서에도 없는 주제 |

**기술 스택**: Python 3.13, FastAPI, OpenAI API (gpt-4.1-mini), PostgreSQL (Railway 배포), 프론트엔드는 HTML과 JS만 사용
- DB: 배포 환경은 PostgreSQL을 씁니다. `DATABASE_URL`이 없으면 로컬 개발·테스트용 SQLite 파일로 동작합니다.

## 실행 방법

```bash
make setup        # 가상환경 생성, 의존성 설치, .env.example을 .env로 복사
# .env에 OPENAI_API_KEY, OPENAI_MODEL, ADMIN_PASSWORD를 입력
make start        # http://127.0.0.1:8000 (포트 변경: make start PORT=8001)
```

- 고객 화면: `http://127.0.0.1:8000/`
- 관리자 화면: `http://127.0.0.1:8000/admin` (`.env`의 `ADMIN_PASSWORD`로 로그인)

| 환경 변수 | 설명 |
|---|---|
| `OPENAI_API_KEY` | OpenAI API 키 |
| `OPENAI_MODEL` | 사용할 모델 (예: `gpt-4.1-mini`) |
| `ADMIN_PASSWORD` | 관리자 화면 비밀번호 |
| `ANSWER_MODE` | `auto` 또는 `review` (기본값 `review`) |
| `DATABASE_URL` | 비워 두면 SQLite(`data/app.db`)를 쓰고, 값을 넣으면 PostgreSQL을 씁니다 |
| `APP_DB` | SQLite 파일 경로. 테스트할 때 임시 경로를 지정합니다 |

명령어 전체 목록은 `make help`에서 볼 수 있습니다.

## 평가

예상 문의 케이스와 각 문의의 기대 답변·근거로 정답 세트(`eval/questions.md`)를 만들고, 스크립트로 자동 채점합니다.

```bash
make eval MODELS=gpt-4.1-mini,gpt-5-mini JUDGE=gpt-4.1
```

| 항목 | 채점 기준 |
|---|---|
| 상태 | 기대 status와 일치하는가 |
| 근거실재 | 존재하지 않는 근거 번호를 쓰지 않았는가 |
| 정답근거 | 정답 근거 섹션을 포함했는가 |
| 해석표시 | '원문 해석' 표시를 맞게 썼는가 |
| 내용 | 기대 답변의 요지와 사실관계가 맞는가 (LLM judge: gpt-4.1) |

### 결과 요약

**1) 근거를 지어내는 문제 개선 (gpt-4.1-mini)**

근거를 달라고 프롬프트로 지시하기만 했을 때는 존재하지 않는 섹션 번호가 자주 나왔습니다. 근거 번호를 실제 섹션 목록(enum)으로 제한하고, 해석 표시는 서버가 판정하도록 바꿨습니다.

| | 근거실재 | 정답근거 | 해석표시 | 내용 |
|---|---|---|---|---|
| 개선 전 (11/25) | 14/30 | 14/27 | 6/30 | 25/28 |
| 개선 후 (11/26) | **30/30** | **26/29** | **30/30** | 26/30 |

**2) 모델 비교 (개선 후, 30문항)**

| 모델 | 상태 | 근거실재 | 정답근거 | 내용 | 평균 응답 |
|---|---|---|---|---|---|
| gpt-4.1-mini | 27–29/30 | 30/30 | 26/29 | 26/30 | **약 2초** |
| gpt-5-mini | 27–29/30 | 30/30 | 28/29 | 29/30 | 약 16초 |
| gpt-5-mini (reasoning low) | 28–29/30 | 30/30 | 27–28/29 | 27–29/30 | 약 6초 |

- 현재 서비스는 **gpt-4.1-mini**를 씁니다. 근거 번호 제한(enum)과 서버 판정을 넣은 뒤로는 근거실재·해석표시에서 두 모델의 차이가 없어졌고, 응답은 약 2초로 가장 빠릅니다.
- 답변 내용 정확도는 gpt-5-mini가 일관되게 높았지만 응답이 약 16초 걸렸습니다. 추론 강도를 low로 낮추면 약 6초로 줄어 교체 후보로 검토 중입니다.
- 같은 설정으로 2회씩 실행했고, 범위로 적은 값은 실행마다 결과가 달랐던 항목입니다.

**3) QA 케이스 (실제 화면에서 실행)**

카테고리, 답변 품질, 안전, 승인 흐름, 관리자 접근, 근거 표시의 6개 영역으로 테스트 케이스를 만들었습니다. 

| 문제 | 대응 | 결과 |
|---|---|---|
| 카테고리를 잘못 고르면 답을 못 함 | 다른 카테고리 문서에서 다시 찾고, 추천 카테고리를 안내 | 0/2 → **3/3** |
| 범위 밖 질문(비밀번호, 드롭률)과 환불 요구가 모두 `needs_review`로 묶임 | `out_of_scope` status 추가 | 범위 밖 **6/6**, 환불 **2/2** |
