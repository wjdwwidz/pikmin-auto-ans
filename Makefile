# 명령어 모음 (package.json의 scripts 역할). 사용법: make <이름>
PY  := .venv/bin/python
UV  := .venv/bin/uvicorn
PORT ?= 8000

.PHONY: help setup start dev models reset-db eval eval-import

help:            ## 명령어 목록 보기
	@grep -E "^[a-z-]+:.*##" Makefile | sed "s/:.*##/\t/"

setup:           ## 가상환경 만들고 의존성 설치, .env 없으면 예시에서 복사
	python3 -m venv .venv
	.venv/bin/pip install -q -r requirements.txt
	@test -f .env || (cp .env.example .env && echo ".env 생성됨: 키와 모델을 입력하세요")

start:           ## 서버 실행 (기본 http://127.0.0.1:8000, 포트 변경: make start PORT=8001)
	$(UV) app.server:app --port $(PORT)

dev:             ## 서버 실행 + 코드 바뀌면 자동 재시작 (개발용)
	$(UV) app.server:app --port $(PORT) --reload

models:          ## OpenAI 계정에서 쓸 수 있는 GPT 모델 목록
	@$(PY) -c "from dotenv import load_dotenv; load_dotenv(); import openai; print(\"\\n\".join(sorted(m.id for m in openai.OpenAI().models.list() if m.id.startswith(\"gpt\"))))"

reset-db:        ## 로컬 문의 전부 삭제 (data/app.db 삭제, 서버 끄고 실행. PostgreSQL은 해당 없음)
	rm -f data/app.db

eval:            ## 모델 평가. 예) make eval MODELS=gpt-4.1-mini,gpt-5-mini JUDGE=gpt-4.1 LIMIT=3 EFFORT=low
	$(PY) -m eval.run --models "$(MODELS)" --judge "$(JUDGE)" $(if $(LIMIT),--limit $(LIMIT),) $(if $(EFFORT),--effort $(EFFORT),)

eval-import:     ## eval/results의 결과 파일을 평가 DB(data/eval.db)로 가져오기 (이미 있는 건 건너뜀)
	$(PY) -m eval.import_results
