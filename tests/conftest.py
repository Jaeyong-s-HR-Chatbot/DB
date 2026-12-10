"""시험에서 scripts/ 아래 모듈을 바로 부를 수 있게 함"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for d in ("hr", "rag", "db"):
    sys.path.insert(0, str(ROOT / "scripts" / d))
