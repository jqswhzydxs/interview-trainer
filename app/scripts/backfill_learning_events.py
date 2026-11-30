"""Resume stopped 1A application backfill. Always specify the target database."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.db import make_engine
from backend.review.events import backfill


def main():
    parser = argparse.ArgumentParser(description="停写后，恢复学习事件回填；不自动选择正式数据库")
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--batch-size", type=int, default=500)
    args = parser.parse_args()
    path = args.database.resolve(strict=True)
    engine = make_engine("sqlite:///" + path.as_posix())
    try:
        print(dict(database=str(path), appended=backfill(engine, args.batch_size)))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
