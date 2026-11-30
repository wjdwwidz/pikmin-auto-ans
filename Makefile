# 명령어 모음 (package.json의 scripts 역할). 사용법: make <이름>
PY  := .venv/bin/python
UV  := .venv/bin/uvicorn
PORT ?= 8000

.PHONY: help setup start dev models reset-db eval eval-import fetch-news news-schedule news-unschedule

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

eval:            ## 모델 평가(기본 2회 = 한 묶음). 예) make eval MODELS=gpt-4.1-mini NOTE="무엇을 바꿨는지" (REPEAT=1 EFFORT=low LIMIT=3 JUDGE=...)
	$(PY) -m eval.run --models "$(MODELS)" --judge "$(JUDGE)" --note "$(NOTE)" --repeat $(or $(REPEAT),2) $(if $(LIMIT),--limit $(LIMIT),) $(if $(EFFORT),--effort $(EFFORT),)

eval-import:     ## eval/results의 결과 파일을 평가 DB(data/eval.db)로 가져오기 (이미 있는 건 건너뜀)
	$(PY) -m eval.import_results

fetch-news:      ## 공지 최신 5개를 확인해 새 글·바뀐 글을 data/raw에 저장 (LIMIT=10 처럼 개수 변경)
	$(PY) scripts/fetch_news.py --limit $(or $(LIMIT),5)

NEWS_PLIST := $(HOME)/Library/LaunchAgents/com.pikmin-auto-ans.fetch-news.plist
NEWS_LOG   := $(HOME)/Library/Logs/pikmin-fetch-news.log

news-schedule:   ## (macOS) 매일 오전 10시에 fetch-news 자동 실행 등록 + 새 공지면 알림. 로그: ~/Library/Logs/pikmin-fetch-news.log
	@mkdir -p $(dir $(NEWS_PLIST))
	@printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>' \
	'<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">' \
	'<plist version="1.0"><dict>' \
	'<key>Label</key><string>com.pikmin-auto-ans.fetch-news</string>' \
	'<key>ProgramArguments</key><array><string>$(CURDIR)/$(PY)</string><string>$(CURDIR)/scripts/fetch_news.py</string><string>--notify</string></array>' \
	'<key>WorkingDirectory</key><string>$(CURDIR)</string>' \
	'<key>StartCalendarInterval</key><dict><key>Hour</key><integer>10</integer><key>Minute</key><integer>0</integer></dict>' \
	'<key>StandardOutPath</key><string>$(NEWS_LOG)</string>' \
	'<key>StandardErrorPath</key><string>$(NEWS_LOG)</string>' \
	'</dict></plist>' > "$(NEWS_PLIST)"
	@launchctl bootout gui/$$(id -u) "$(NEWS_PLIST)" 2>/dev/null || true
	launchctl bootstrap gui/$$(id -u) "$(NEWS_PLIST)"
	@echo "등록됨: 매일 오전 10:00 (꺼져 있던 시간은 깨어난 뒤 실행). 지금 한 번 돌리기: launchctl kickstart gui/$$(id -u)/com.pikmin-auto-ans.fetch-news"

news-unschedule: ## (macOS) 자동 실행 해제
	-launchctl bootout gui/$$(id -u) "$(NEWS_PLIST)"
	rm -f "$(NEWS_PLIST)"
