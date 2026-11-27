# 🌱 Pikmin Bloom QnA 챗봇 

#### Pikmin Bloom 누구나 쉽게 즐기자 ! 🎵

지역 오프라인 활동 기반으로 플레이하는 Pikmin Bloom은 닌텐도의 Pikmin 시리즈에서 출발했습니다. 

신규 이벤트는 어플 내 공지사항, Pikmin Bloom 공식 뉴스 페이지와 Pikmin Bloom Help Center 등에서 정보를 찾을 수 있는데요,
이렇게 각자 다른 사이트로 하이퍼링크를 타고 들어가야 하는 경우가 많았습니다. 

<table>
<tr>
<th>보고 있던 페이지</th>
<th>다른 페이지로 넘어가야 하는 링크 예시</th>
</tr>
<tr>
<td>공식 뉴스<br><sub>비밀 동굴 업데이트 공지</sub></td>
<td><img src="docs/images/link-news-to-faq.png" width="560"><br><sub>→ '여기'를 눌러 도움말 FAQ로 이동</sub></td>
</tr>
<tr>
<td>도움말 FAQ<br><sub>비밀 동굴</sub></td>
<td><img src="docs/images/link-faq-to-faq.png" width="560"><br><sub>→ '연동 특전 안내 글'을 눌러 또 다른 FAQ로 이동</sub></td>
</tr>
</table>


그래서 흩어져있는 공식 공지들과 FAQ를 근거로 문의에 답해주는 챗봇을 만들었습니다 !



> Nintendo, Niantic의 공식 서비스와 관계가 없습니다.

## 구성
### 1. 고객 화면
#### < 채팅 화면 > 
문의할 카테고리를 고르고 질문하면 답변을 받습니다.

<img src="docs/images/chat-flow.png" height="442">


초기 진입시 카테고리 선택 → 질문 → 답변 순서로 진행됩니다.


#### < 카테고리 선택 >
카테고리는 공식 [뉴스 및 이벤트 소개](https://pikminbloom.com/ko/news) 목록의 공지를 기준으로 만듭니다. 공지 하나가 카테고리 하나가 되고, 그 공지와 관련 FAQ가 해당 카테고리의 근거 문서가 됩니다.

<table>
<tr>
<th>공식 <a href="https://pikminbloom.com/ko/news">뉴스 및 이벤트 소개</a> 목록</th>
<th></th>
<th>챗봇의 카테고리 선택 화면</th>
</tr>
<tr>
<td align="center"><img src="docs/images/news-list.png" height="420"></td>
<td align="center"><b>→</b></td>
<td align="center"><img src="docs/images/category-picker.png" height="420"></td>
</tr>
</table>


AI의 내부 판단(상태, 근거 번호)은 고객에게 보이지 않습니다.

### 2. 관리자 화면
관리자 화면에서 문의마다 AI 판단 상태, 근거 문서, 고객에게 보낸 답변, 토큰 사용량을 볼 수 있습니다.

- 답변 모드: 
  - `auto`모드는 AI 답변을 바로 보내고 관리자 화면에서 답변을 검증할 수 있습니다.
  - `review`모드는 관리자가 AI답변을 검토, 승인한 뒤에 고객에게 전송합니다.


- AI 초안과 판단(`status`), 근거 섹션과 원문 링크를 확인하고, 답변을 고쳐 승인하거나 초안을 다시 만듭니다.


<img src="docs/images/admin.png" width="800">

## 구조

<img src="docs/images/architecture.png" width="900">

코드 단위의 상세 구조는 [architecture-detail.png](docs/images/architecture-detail.png) 에 있습니다.

## 동작 방식

```
고객이 카테고리 선택 + 질문
  → 선택한 카테고리의 정책 문서만 모델에 전달 (근거 범위를 좁힘)
  → 모델이 JSON으로 답변 생성: status, 근거 섹션 번호, 추천 카테고리, 답변
  → 서버가 후처리
       · 근거 번호: 실제 문서 섹션 목록(enum)에서만 고르게 함
       · 고른 문서에 답이 없으면 → 다른 카테고리 문서에서 한 번 더 찾음
       · 그래도 없으면 → 어느 문서에도 없는 문의로 보고 out_of_scope(범위 밖)로 처리, 정해진 안내 문구로 응답
       · 공식 링크와 추천 카테고리 안내는 서버가 붙임 (모델이 URL을 지어내지 않도록)
  → auto일 때: 유저에게 바로 전송 / review일 때: 관리자 승인 후 전송 
```


**기술 스택**: `Python 3.13`, `FastAPI`, `OpenAI API` (gpt-4.1-mini), `PostgreSQL`, `JS`
- DB: 배포 환경은 PostgreSQL을 씁니다. `DATABASE_URL`이 없으면 로컬 개발·테스트용 SQLite 파일로 동작합니다.

## 실행 방법

```bash
make setup        # 가상환경 생성, 의존성 설치, .env.example을 .env로 복사
# .env에 OPENAI_API_KEY, OPENAI_MODEL, ADMIN_PASSWORD를 입력
make start        # http://127.0.0.1:8000 (포트 변경: make start PORT=8001)
```
명령어 전체 목록은 `make help`에서 볼 수 있습니다.


## 답변 평가

5개 카테고리의 예상 문의 48개와 각 문의의 기대 처리 방식·답변 요지·근거 섹션을 미리 정해 둔 **정답 세트**(`eval/questions.md`)를 만들고, AI 답변을 이것과 비교해 채점합니다. 정답 세트는 공지 요약 문서를 기준으로 작성한 뒤 사람이 검토해 확정했습니다.

```bash
make eval MODELS=gpt-4.1-mini,gpt-5-mini   # 답변 생성 + 스크립트 채점
```

- 상태·근거실재·정답근거·해석표시는 스크립트가 정답 세트와 값을 비교해 자동 채점합니다.
- 내용은 OpenAI 모델에 맡기지 않고, 평가 대상과 다른 계열인 Claude Opus 5.5가 1차 판정한 뒤 사람이 최종 판정합니다 (같은 계열 모델이 채점하면 후하게 나올 수 있어서).
- 결과는 QA Google 시트의 '모델 평가' 탭에 기록합니다. AI 답변은 실행마다 달라지므로 모델마다 2회씩 실행합니다.

| 항목   | 무엇을 보나                                         |
| ---- | ---------------------------------------------- |
| 상태   | 바로 답변 / 관리자 검토 / 되묻기 / 관련 없음 중 기대한 처리 방식을 골랐는가 |
| 근거실재 | 근거로 든 문서 섹션 번호가 실제로 있는 번호인가 (지어내지 않았는가)        |
| 정답근거 | 정답 세트에 적힌 근거 섹션을 빠뜨리지 않았는가                     |
| 해석표시 | 원문이 아닌 운영 해석 섹션을 썼을 때 "원문 해석에 근거"라고 밝혔는가       |
| 내용   | 답변 요지와 사실이 기대 답변과 맞는가 (Claude Opus 5.5 1차 판정 → 사람 확정)   |

### 결과 요약


**1) 모델 비교 (48문항 × 2회)**

| 모델 | 상태 | 근거실재 | 정답근거 | 내용 오답 (X / 애매 △) | 평균 응답 |
|---|---|---|---|---|---|
| gpt-4.1-mini | 43–44/48 | 48/48 | 43–44/46 | 8 / 24 | **약 2.7초** |
| gpt-5-mini | 43–44/48 | 48/48 | 43/46 | 0 / 9 | 약 18초 |
| gpt-5-mini (reasoning low) | 42–43/48 | 48/48 | 42–43/46 | 2 / 8 | 약 7초 |

- 상태·근거실재·정답근거는 스크립트 채점, 1–2회 범위. 내용은 2회 답변 96개 중 Claude Opus 5.5 1차 판정 기준이며 사람 최종 판정 전입니다.
- 현재 서비스는 **gpt-4.1-mini**를 씁니다. 내용 정확도는 gpt-5-mini 계열이 높았지만, 고객 응답 속도를 우선해 유지하기로 했습니다.
- gpt-4.1-mini의 약점(필수 정보 누락, 환불·변경 요청 처리)은 프롬프트 공통 규칙과 요약 문서 보완으로 줄이고 있습니다.

**2) QA 케이스 (실제 화면에서 실행)**

카테고리, 답변 품질, 안전, 승인 흐름, 관리자 접근, 근거 표시의 6개 영역으로 테스트 케이스를 만들었습니다.
