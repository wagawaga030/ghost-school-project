"""錄影用啟動：讓老陳一開始就在階段 3（可使用自由質問），其餘角色維持正常。
用法：python3 tools/run_demo.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app  # noqa: E402

_orig = app.create_initial_state


def _demo_state():
    state = _orig()
    state["character_stages"]["lao_chen"] = 3
    return state


app.create_initial_state = _demo_state

if __name__ == "__main__":
    app.build_app().launch()
