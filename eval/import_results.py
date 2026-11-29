"""eval/results/eval-*.json을 평가 DB(data/eval.db)로 가져온다. 이미 있는 (실행, 모델)은 건너뛴다.
  .venv/bin/python -m eval.import_results            # 전체
  .venv/bin/python -m eval.import_results <파일> ...  # 일부
"""
import sys
from pathlib import Path

from app import evaldb

HERE = Path(__file__).resolve().parent


def main():
    files = [Path(p) for p in sys.argv[1:]] or sorted((HERE / "results").glob("eval-*.json"))
    total = 0
    for f in files:
        for line in evaldb.import_file(f):
            print("가져옴:", line); total += 1
    print(f"새로 가져온 실행 {total}개 → {evaldb.DB_PATH}")


if __name__ == "__main__":
    main()
