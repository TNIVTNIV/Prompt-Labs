"""Run the real submission lookup on synthetic data, without hooks or a live database."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
import prefetch

if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) or "После импорта CSV проверь заголовки таблицы"
    print(prefetch.lookup(HERE / "lessons.md", query))
