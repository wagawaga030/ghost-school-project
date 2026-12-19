"""檢查 data/scenes.json 的台詞，是否逐字出自 docs/source/story_original.md。

用法：python3 tools/check_scenes.py [scenes.json 路徑] [story_original.md 路徑]
規則：唯一允許與原文不同的，是日記相關段落的「他」→「那個人」。
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
scenes_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "scenes.json"
story_path = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs" / "source" / "story_original.md"


def norm(s: str) -> str:
    return re.sub(r"[\s「」『』\"“”]", "", s)


story = story_path.read_text(encoding="utf-8")
# 只取第二部分（第 9～13 節）
start = story.index("## 9. 最終證據整理")
end = story.index("## 14. 故事最終流程")
body = norm(story[start:end])

scenes = json.loads(scenes_path.read_text(encoding="utf-8"))["scenes"]
bad, total = 0, 0
for sc in scenes:
    for i, beat in enumerate(sc["beats"]):
        total += 1
        text = beat["text"]
        if beat["type"] == "system" and text == "簡以安日記・第三部分":
            continue  # 我們加的標示，不是台詞
        candidate = norm(text)
        if candidate in body:
            continue
        # 日記：把「那個人」還原成「他」再比對
        if norm(text.replace("那個人", "他")) in body:
            continue
        bad += 1
        print(f"✗ 與原文不符：[{sc['id']} 第 {i+1} 句] {text}")

# 反向檢查：原文每一行台詞，是不是都有被收進場景
all_scene_text = norm("".join(
    b["text"].replace("那個人", "他") for sc in scenes for b in sc["beats"]))
missing = 0
for line in story[start:end].splitlines():
    line = line.strip().lstrip("-").strip()
    if not line or line.startswith(("#", ">", "**", "---", "（", "(")):
        continue
    key = norm(line)
    if len(key) < 4:
        continue
    for part in re.split(r"(?<=[。？！…])", line):
        p = norm(part)
        if len(p) >= 4 and p not in all_scene_text:
            missing += 1
            print(f"△ 原文有、場景裡找不到：{part.strip()}")

print(f"\n檢查 {total} 句，與原文不符 {bad} 句；原文可能漏掉 {missing} 處。")
sys.exit(1 if bad else 0)
