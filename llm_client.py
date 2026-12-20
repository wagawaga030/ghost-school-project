"""連接真正的 LLM（Google Gemini）。API key 只從環境變數讀取，絕對不要寫進程式碼或 docs。

設定方式（在終端機，每開一個新視窗要重設一次）：
    export GEMINI_API_KEY="你的 key"
可選：換模型
    export GEMINI_MODEL="模型名稱"

沒有設定 key、或沒有安裝套件時，get_llm() 會回傳 None，遊戲仍可使用選單提問。
安裝套件：pip3 install google-genai
"""

from __future__ import annotations

import os
from typing import Callable

DEFAULT_MODEL = "gemini-3.5-flash-lite"


def get_llm() -> Callable[..., str] | None:
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        return None
    try:
        from google import genai
        from google.genai import types
    except ImportError:
        return None

    client = genai.Client(api_key=api_key)
    model = os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)

    def call(system: str, user: str, temperature: float = 0.8, max_tokens: int = 400, **_ignored) -> str:
        def _config(with_thinking_off: bool):
            kwargs = dict(system_instruction=system, temperature=temperature, max_output_tokens=max_tokens)
            if with_thinking_off:
                kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
            return types.GenerateContentConfig(**kwargs)

        try:
            response = client.models.generate_content(model=model, contents=user, config=_config(True))
        except Exception:
            # 有些模型不支援關閉思考，退回一般設定再試一次
            response = client.models.generate_content(model=model, contents=user, config=_config(False))
        return (response.text or "").strip()

    return call
