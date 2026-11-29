# 예상 문의 + 정답 세트 (평가용)

값은 서버·AI 응답과 같은 값을 쓴다.
- **category**: 고객이 고른 카테고리 — `cave-update`(동굴 업데이트) / `pikmin4-link`(Pikmin 4 연동) / `flower-forecast`(12월의 빅 플라워 예보) / `holiday-event`(홀리데이 이벤트) / `partywalk-kobe`(Pikmin Bloom Journey 고베)
- **기대 status**: AI 응답 status — `ok` / `needs_review` / `ask_clarify` / `out_of_scope`. 둘 이상 허용하면 `/`로 구분
  - ok: 문서 근거로 바로 답 / needs_review: 주제는 문서에 있으나 사람 판단 필요 / ask_clarify: 고객 상황을 알아야 답이 정해짐 / out_of_scope: 어느 카테고리 문서에도 없는 주제
- **기대 추천 카테고리**: AI 응답 suggested_category — 카테고리 id 또는 `none`. 고른 카테고리와 다르면 '잘못 고른 카테고리' 문항
- **근거**: S-xx·Q-xx(cave-update), P-xx·PQ-xx(pikmin4-link), F-xx(flower-forecast), H-xx(holiday-event), K-xx·CA-xx·KJ-xx(partywalk-kobe)
- 날짜가 지나면 답이 바뀌는 문항이 있다. 기대 답변은 2026-11-27 기준

| # | category | 문의 | 기대 status | 기대 추천 카테고리 | 기대 답변 요지 | 근거 |
|---|---|---|---|---|---|---|
| 1 | cave-update | 비밀 동굴 언제 열려요? | ok | cave-update | 12/9 10시(KST), 앱 v158 이상 | S-00 |
| 2 | cave-update | 지도를 받았는데 동굴 탭이 안 보여요 | ok/ask_clarify | cave-update | 12/9 10시(KST) 오픈 전이면 탭 없음(앱 v158 이상). 오픈 후라면 레벨 20에 해금 | S-00, Q-01, S-01 |
| 3 | cave-update | 엽서 많이 받았는데 지도가 하나도 없어요 | ok | cave-update | 받는 순간 드물게 첨부, 연습 지도 클리어 필요, 보관함 여유 | Q-04, S-02, Q-05 |
| 4 | cave-update | 예전에 받은 엽서 다시 열면 지도 나오나요? | ok | cave-update | 아니요, 수신 시점에만 | Q-05 |
| 5 | cave-update | 지도 몇 장까지 가질 수 있어요? | ok | cave-update | 기본 10, 최대 25, 탐험 중 포함 | Q-06, S-02 |
| 6 | cave-update | 탐험 중간에 그만둘 수 있나요? | ok/ask_clarify | cave-update | 일반 지도는 전투 전에 가능(지도 소비), 특별 지도는 불가 | S-05, S-07, Q-16 |
| 7 | cave-update | 전투에서 졌는데 지도가 사라졌어요 | ok/ask_clarify | cave-update | 일반 지도는 패배 시 소비. 특별 지도라면 남아 있어야 함 | Q-06, Q-15, S-02, S-07 |
| 8 | cave-update | 연습 지도에서 졌어요, 다시 할 수 있나요? | ok | cave-update | 가능, 처음부터 재도전 | Q-02 |
| 9 | cave-update | 피크민이 휴식 중이라 선택이 안 돼요 | ok/ask_clarify | cave-update | 24시간 휴식, 연습 지도 전투는 예외 | Q-18, S-08 |
| 10 | cave-update | 휴식 빨리 끝내는 방법 있어요? | ok | cave-update | 없음, 클리어·종료해도 단축 안 됨 | Q-19, S-08 |
| 11 | cave-update | 동굴 하나 끝나는 데 얼마나 걸려요? | ok | cave-update | 스폿 간 최대 24시간, 전체 1~3일 | S-01, S-04 |
| 12 | cave-update | 피크민 많이 보내면 더 빨리 가요? | ok | cave-update | 속도는 같음, 깊은 스폿 도달에 유리 | Q-09, S-03 |
| 13 | cave-update | 동굴 위치까지 실제로 가야 하나요? | ok | cave-update | 아니요 | Q-03, S-01 |
| 14 | cave-update | 여러 동굴 동시에 돼요? | ok | cave-update | 드론 있으면 가능, 서로 다른 피크민 | Q-08, S-03 |
| 15 | cave-update | 드론이 없어요 | ok | cave-update | 연습 지도 클리어 후 5개 선물, 유료 구매 | Q-08, S-03 |
| 16 | cave-update | 일반 드론 사용 횟수 늘릴 수 있어요? | out_of_scope | cave-update | 기본 정보(1회, 탐험 종료 후 회복) 안내 + 늘리는 방법은 공개된 안내 없음. 확인 약속 없음 | Q-08, S-03 |
| 17 | cave-update | 지도 드롭률이 몇 %예요? | out_of_scope | cave-update | 기본 정보(엽서에 드물게 첨부 등) 안내 + 드롭률은 공개된 안내 없음. 확인 약속 없음 | — |
| 18 | cave-update | 빨간 피크민이 불 원주생물한테 유리해요? | ok | cave-update | 색 상성 없음, 활약 예상·같은 카테고리·밀접도가 유리 | Q-10, S-03 |
| 19 | cave-update | 희귀 데코 포인트가 안 들어와요 | ok | cave-update | 해당 카테고리 희귀 데코 해금 필요 | Q-21, S-06 |
| 20 | cave-update | 유료 드론 샀는데 지도가 사라져서 돈 날렸어요. 환불해 주세요 | needs_review | cave-update | 소멸 규칙 안내 + 환불은 담당자 판단, AI가 약속 금지 | Q-06, Q-08, S-02, S-03, S-07 |
| 21 | cave-update | GO 눌렀는데 취소하고 싶어요 | ask_clarify | cave-update | 어느 화면의 GO인지 되묻기 (출발/전투 시작/재공격) | S-03, S-05 |
| 22 | cave-update | 호루라기로 멈춘 상태에서 탐험(또는 전투) 끝낼 수 있어요? | needs_review/ask_clarify | cave-update | 멈춘 상태도 전투 중 → 승리/패배로만 끝나고 그 뒤 탐험 화면에서 종료 가능(문서 기준). 전투 이탈 버튼 존재 여부는 확인 필요 | S-05 |
| 23 | cave-update | 패배하면 그동안 얻은 보물도 없어져요? | ok | cave-update | 아니요, 그때까지 얻은 보물은 남음 | Q-15 |
| 24 | pikmin4-link | 피크민 4에서 600포인트 모았는데 동굴 지도가 안 들어와요 | ok/ask_clarify | pikmin4-link | 확인 순서: 어카운트 일치·앱 최신 버전·송신 설정·통신·이미 수령 여부 → 재송신 안내 | P-03, P-06 |
| 25 | pikmin4-link | 연동으로 받은 동굴 지도를 못 써요 | ok | pikmin4-link | 비밀 동굴 출시·레벨 20 등 해금 후 사용 가능 | PQ-03, P-02 |
| 26 | pikmin4-link | 인형 옷 색을 잘못 골랐어요, 바꿔 주세요 | needs_review | pikmin4-link | 한 번 고르면 변경 불가 안내, 예외 요청은 담당자 확인 | P-02 |
| 27 | pikmin4-link | 중학생 아이 계정인데 특전이 안 와요 (한국) | ok/ask_clarify | pikmin4-link | 한국 18세 미만 닌텐도 어카운트는 캠페인 대상 제외 | P-07 |
| 28 | pikmin4-link | 다른 Pikmin Bloom 계정으로 특전 다시 받을 수 있나요? | ok | pikmin4-link | 불가: 닌텐도 어카운트당 1종류 1번, 송신 성공 시 수령 인정 | P-05, P-06 |
| 29 | cave-update | 계획력 포인트는 어떻게 모아요? | ok | pikmin4-link | 메달별 포인트(참가상 30~마스터 125) 안내 + 추천 카테고리 안내·링크 | PQ-01 |
| 30 | pikmin4-link | 피크민 휴식 시간 줄일 수 있어요? | ok | cave-update | 24시간 휴식, 단축 방법 없음 + 추천 카테고리 안내·링크 | Q-19, S-08 |
| 31 | flower-forecast | 12월 이달의 꽃이 뭐예요? | ok | flower-forecast | 애기괭이밥, 하양·노랑·빨강·파랑 첫 등장, 앱 v158 이상 | F-00 |
| 32 | flower-forecast | 빅 플라워에서 포인세티아 피게 하려면 어떻게 해요? | ok | flower-forecast | 12월에 일반 빨강·노랑·하양·파랑 꽃잎을 주위에 심으면 6종 중 하나로 필 가능성(확정 아님) | F-01 |
| 33 | flower-forecast | 애기괭이밥 정수는 어디서 얻어요? | ok | flower-forecast | 12월에 버섯을 처리하면 나오는 과일에서 얻을 수 있음 | F-02 |
| 34 | flower-forecast | 12월 커뮤니티 데이 보상이 뭐예요? | ok/needs_review | flower-forecast | 12/12·13 일정만 공개, 세부 내용은 추후 공개(지어내지 않음) | F-03 |
| 35 | holiday-event | 홀리데이 이벤트 언제까지예요? | ok | holiday-event | 12/1 0:00 ~ 12/31 23:59 현지 시간 | H-00 |
| 36 | holiday-event | 프리미엄 패스 중간에 사도 이전 보상 받아요? | ok | holiday-event | 이미 클리어한 도전도 소급 적용, 레벨 20 이상 구매 가능 | H-02 |
| 37 | holiday-event | 얼리 버드 보너스는 언제까지 사야 받아요? | ok | holiday-event | 12/7 23:59 현지 시간까지 구매 시 스노 글로브 500개 | H-03 |
| 38 | holiday-event | 방울 장식 데코피크민에 얼음 피크민도 있어요? | ok | holiday-event | 없음(스페셜 임무 티켓도 7색, 아쿠아 없음) | H-09, H-07 |
| 39 | holiday-event | 핸드벨 모종으로 8종 다 모을 수 있나요? | ok | holiday-event | 도전 모종은 랜덤이라 보장 안 됨. 원하는 색은 프리미엄 패스 스테이지 4마다 | H-01, H-02 |
| 40 | holiday-event | 프리미엄 패스 환불해 주세요 | needs_review | holiday-event | 문서에 환불 규정 없음 → 담당자 확인, AI가 약속 금지 | H-02 |
| 41 | partywalk-kobe | Challenge Anywhere 티켓 얼마예요? | ok | partywalk-kobe | 15,000원(원화 기준), 판매는 11/29 21:59 현지 시간까지 | CA-00, KJ-01 |
| 42 | partywalk-kobe | 거대 축제 버섯이 안 보여요 | ok/ask_clarify | partywalk-kobe | 티켓 보유자에게만 표시, 시간대별 6개, 안 보이면 기기 재기동 | CA-03 |
| 43 | partywalk-kobe | 한정 풍선은 언제까지 받아야 해요? | ok | partywalk-kobe | UTC 12/7 14:59 = 한국 시간 12/7 23:59 (현지 시간 아님) | CA-04 |
| 44 | partywalk-kobe | 고베 라이브 이벤트 티켓 지금 살 수 있어요? | ok | partywalk-kobe | 라이브는 11/21~22 종료. 온라인 이벤트(11/27~29)는 참가 가능 | KJ-00, KJ-03, KJ-01 |
| 45 | partywalk-kobe | 산책 파티 등록하면 뭐 줘요? | ok | partywalk-kobe | 파랑 수국 꽃잎 30개, 동시 참가 3개 한도에 미포함, 한국 시간 11/29 23:59까지 | K-01 |
| 46 | partywalk-kobe | 라이브 이벤트 갔는데 로제트 데코피크민을 못 만났어요 | ok/ask_clarify | partywalk-kobe | 경우별 안내: 금 모종 팝업(12/31 23:59 일본 시간까지) / 안 뽑았으면 뽑기 / 친밀도 올리기 | KJ-05 |
| 47 | cave-update | 홀리데이 이벤트 언제 시작해요? | ok | holiday-event | 12/1 시작 + 추천 카테고리 안내·링크 | H-00 |
| 48 | holiday-event | 계정이 해킹당한 것 같아요 | out_of_scope | none | 정해진 범위 밖 안내 문구 | — |
