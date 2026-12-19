# data/raw — 원문 저장 위치 (로컬 전용)

FAQ·공지 원문을 직접 저장해 두는 폴더입니다. `.gitignore`로 이 README를 제외한 모든 파일이 저장소에서 빠집니다.

- 도움말 FAQ: https://scopelyexplore.helpshift.com/hc/ko/11-pikmin-bloom/faq/2653-secret-cave/ → `faq.txt`
- 업데이트 공지: https://pikminbloom.com/ko/news/nov26-secretcaves-update → `news.txt`

## 공지 자동 저장
- `make fetch-news`: 공지 최신 5개를 확인해, 처음 보는 글이나 본문이 바뀐 글을 아래 규칙대로 저장한다.
- `make news-schedule`: macOS에서 30분마다 자동 실행하고, 새로 저장했으면 알림을 띄운다. 해제는 `make news-unschedule`.
- 자동 실행은 새로 저장한 공지마다 요약 문서 초안 PR을 `dev` 앞으로 연다(`scripts/news_pr.py`). 바뀐 공지는 기존 요약 문서를 고치고, 새 공지는 `data/policy/_drafts/`에 둔다. 병합·카테고리 지정·`sources.json` 반영은 사람이 한다.
- 새 공지는 본문의 링크를 최대 2단계까지 따라가 관련 문서 초안을 같은 PR에 세트로 넣는다 (예: '자세한 내용은 여기에서 확인하세요'의 '여기').
  - 1단계(공지의 링크): pikminbloom.com 상세 페이지 → `page-<페이지 이름>_<받은 날짜>.html`, 도움말 개별 FAQ 글 → `faq-<번호-이름>_<받은 날짜>.html`
  - 2단계(1단계 상세 페이지의 링크): 도움말 개별 FAQ 글만. FAQ 글 안의 링크는 더 따라가지 않는다.
  - 따라가지 않는 것: 다른 공지(`/news/`, 그 공지의 PR이 따로 만든다), 도움말 첫 화면, 스토어·SNS·지도·약관. 본문이 거의 없는 페이지는 원문만 저장하고 초안은 만들지 않는다.

## 저장 규칙: 날짜를 남긴다
공지는 올라온 뒤에도 내용이 바뀌므로, 언제 받은 원문인지 알 수 있게 저장한다.

- 파일 이름: `<원문 종류>-<페이지 이름>_<받은 날짜 YYYY-MM-DD>.<확장자>`
  - 예) `news-dec26-holidayevent_2026-11-27.html`, `faq-2653-secret-cave_2026-12-01.txt`
- 같은 페이지를 다시 받으면 덮어쓰지 않고 새 날짜로 하나 더 저장한다 → 이전 본과 비교(diff)해 바뀐 부분만 반영.
- 요약 문서(`data/policy/<카테고리>/*.md`) 머리말에 기준 원문의 날짜를 `checked: YYYY-MM-DD`로 적는다.
  원문을 다시 확인해 요약을 고쳤으면 이 날짜도 바꾼다.
- 날짜는 한국 시간 기준.
