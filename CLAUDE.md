# CLAUDE.md

피크민 블룸 '비밀 동굴' 고객 문의 챗봇 (FastAPI + OpenAI). 실행·평가 명령은 `make help`.

## Git 작업 규칙
- 브랜치: `main`(제출·시연용) ← `dev`(통합) ← `feat/<기능>`(작업). feat은 항상 최신 `dev`에서 만든다.
- **기능(브랜치) 하나 = PR 하나.** 여러 기능을 한 PR로 합치지 않는다.
- 병합은 GitHub PR로 `feat/* → dev` **스쿼시 병합**, 병합 후 원격 feat 브랜치 삭제. 로컬에서 dev에 직접 merge·commit 하지 않는다.
- 브랜치를 이어서 쌓지 않는다. 앞 PR이 병합되면 최신 dev에서 다음 브랜치를 만든다.
- PR 제목은 타입 접두어로 시작: `feat:` / `fix:` / `refactor:` / `docs:` 등 (스쿼시 병합 시 dev 커밋 제목이 됨).
- PR 설명은 간결하게: `## 변경 사항`(불릿) + `## 확인`(무엇을 어떻게 확인했는지).
- `dev → main` 병합은 시연·제출 직전에 사용자가 요청할 때만.
- `dev → main`은 **merge commit("Create a merge commit")으로 병합한다. 스쿼시 금지.** 스쿼시하면 main·dev 기록이 끊겨 다음 dev → main PR이 충돌한다(#20, #31 때 발생 → #32, #36으로 복구).
- main에는 항상 dev를 거쳐서만 반영한다. feat 브랜치나 cherry-pick 브랜치를 main에 직접 PR하지 않는다.
- 커밋·푸시·PR·병합은 사용자가 요청한 범위에서만 한다.

## 저장소에 올리지 않는 것 (.gitignore)
`.env`(API 키·관리자 비밀번호), `notes/`(개인 작업 노트), `data/raw/`(원문), `data/app.db`, `data/eval.db`, `eval/results/`, `qa/`.
- 평가(`make eval`) 결과의 기준은 평가 DB `data/eval.db`다. 판정(O/△/X)은 로컬 관리자 화면 '평가 결과' 탭에서 한다. Google 시트 '모델 평가' 탭은 레거시 기록.
- 수동 QA 케이스(화면에서 직접 하는 테스트)는 Google 시트 'QA 케이스' 탭이 기준이다. 로컬 엑셀은 쓰지 않는다.

## 작업 시 주의
- 테스트는 실제 `data/app.db`가 아니라 `APP_DB=<임시경로>`, 다른 포트(예: 8765)의 테스트 서버에서 한다.
- 파일을 지울 때는 이번 작업에서 만든 파일 이름을 정확히 지정한다 (최신 파일 기준 삭제 금지).
- AI 응답은 실행마다 달라진다. 한 번의 결과로 Pass를 확정하지 않는다.
- 의사결정·진행 기록은 `notes/`(summary, tech-decisions, process-log)에 남긴다.
