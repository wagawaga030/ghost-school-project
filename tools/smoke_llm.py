"""快速檢查：API key 有沒有設定好、模型能不能回答、回答要多久。

用法（在專案根目錄）：
    export GEMINI_API_KEY="你的 key"
    python3 tools/smoke_llm.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import llm_client  # noqa: E402
import ai_chat  # noqa: E402

llm = llm_client.get_llm()
if llm is None:
    print("沒有可用的 LLM：請確認 (1) 已執行 export GEMINI_API_KEY=...  (2) 已安裝 pip3 install google-genai")
    sys.exit(1)

question = "你當年到底有沒有看到什麼？"
for stage in (2, 3):
    start = time.time()
    result = ai_chat.generate_answer("lao_chen", stage, question, llm)
    print(f"\n── 階段 {stage}｜花了 {time.time() - start:.1f} 秒｜使用安全回答：{result['used_fallback']}")
    print(result["answer"])
    print("檢查紀錄：")
    for line in result["log"]:
        print("  ·", line)
