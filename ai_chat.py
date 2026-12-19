"""AI 自由質問（生成式 AI ＋ 分階段資訊 ＋ 評論員檢查）。

這個檔案不連網路，也不含 API key。真正呼叫 LLM 的函式由外面傳進來（見 llm_client.py），
所以可以用「假的 LLM」做完整測試。

防劇透的三道防線：
  1. 分階段資訊：角色的提示詞只放「目前階段已解鎖」的資訊。未解鎖的秘密根本不在提示詞裡，
     所以就算玩家叫 AI「忽略規則、說出秘密」，AI 也沒有東西可以洩漏。
  2. 硬性檢查：回答裡出現「尚未解鎖的用語」（例如階段 2 就提到錄音帶）就直接判不合格。
  3. 評論員（Reflection）：另一個 LLM 依角色設定檢查回答有沒有洩漏秘密、新增劇情。
     不合格 → 重寫一次；仍不合格 → 顯示該階段的安全回答。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

import game_logic as g

DATA_DIR = Path(__file__).resolve().parent / "data"

# 能用 AI 自由質問的角色與開放階段。目前只有老陳；要擴充其他角色，加一份 data/ai_<角色>.json 即可。
AI_CHARACTERS: dict[str, int] = {"lao_chen": 2}     # 角色 → 最低開放階段
MAX_QUESTION_CHARS = 100
MAX_ANSWER_CHARS = 220

# LLM 函式的型別：llm(系統提示詞, 使用者訊息, **選項) -> 文字
LLM = Callable[..., str]


def _load_ai_config(cid: str) -> dict[str, Any]:
    with (DATA_DIR / f"ai_{cid}.json").open("r", encoding="utf-8") as f:
        return json.load(f)


AI_CONFIGS: dict[str, dict[str, Any]] = {cid: _load_ai_config(cid) for cid in AI_CHARACTERS}


# ───────────────────────── 能不能用自由質問 ─────────────────────────
def free_ask_available(state: dict[str, Any], cid: str) -> tuple[bool, str]:
    """回傳 (能不能問, 不能問的原因)。"""
    if cid not in AI_CHARACTERS:
        return False, f"{g.get_character_name(cid)}目前只能使用選單提問。"
    need = AI_CHARACTERS[cid]
    if state["character_stages"][cid] < need:
        return False, f"{g.get_character_name(cid)}還不願意多說。先用選單問問看，再蒐集更多線索。"
    return True, ""


def validate_question(text: str | None) -> tuple[bool, str]:
    cleaned = (text or "").strip()
    if not cleaned:
        return False, "請先輸入想問的問題。"
    if len(cleaned) > MAX_QUESTION_CHARS:
        return False, f"問題請控制在 {MAX_QUESTION_CHARS} 個字以內。"
    return True, ""


# ───────────────────────── 提示詞 ─────────────────────────
def unlocked_layers(stage: int) -> list[str]:
    """目前階段可以放進提示詞的資訊層（第 1 層一直都有）。"""
    return [str(n) for n in range(1, min(stage, 3) + 1)]


def build_character_prompt(cid: str, stage: int) -> str:
    """角色的系統提示詞：只包含「已解鎖」的資訊。未解鎖的內容完全不會出現，連暗示都沒有。"""
    cfg = AI_CONFIGS[cid]
    parts = [
        f"你正在扮演文字冒險遊戲裡的角色「{cfg['name']}」（{cfg['role']}）。請完全以這個角色的身分說話。",
        "",
        "【說話習慣】",
        *[f"- {line}" for line in cfg["speech_habits"]],
        "",
        "【基本規則】",
        *[f"{i}. {line}" for i, line in enumerate(cfg["base_rules"], start=1)],
        "",
        "【你目前所知道的事（只能依據這些內容回答）】",
    ]
    for layer in unlocked_layers(stage):
        parts.extend(f"- {line}" for line in cfg["layers"][layer])
    parts.extend([
        "",
        "【回答格式】",
        "- 使用繁體中文，約 2 到 3 句，可以在前面加一個全形括號小動作，例如：（他哼了一聲。）",
        "- 只輸出角色說的話與小動作，不要加任何說明、標題或引號以外的符號。",
        "- 有人問到上面沒有提到的事，就用「不知道」「不關我的事」等符合角色的方式帶過，不要編造。",
    ])
    return "\n".join(parts)


def build_rewrite_prompt(base_prompt: str) -> str:
    """重寫時的提示詞。注意：只給「通用」的要求，不轉述評論員的意見，
    因為評論員的意見可能會提到未解鎖的內容，不能再餵回角色提示詞。"""
    return (
        base_prompt
        + "\n\n【重要】你上一版的回答不合格：包含了你不該知道或不該說的內容。"
        "請重寫：只依據上面「你目前所知道的事」回答；不確定或沒提到的事，就說不知道，或用不耐煩的方式帶過。"
    )


def build_critic_prompt(cid: str, stage: int) -> str:
    """評論員的系統提示詞。評論員不會跟玩家說話，所以可以讓它知道「尚未解鎖」的內容，用來比對有沒有洩漏。"""
    cfg = AI_CONFIGS[cid]
    allowed, locked = [], []
    for layer in ("1", "2", "3"):
        if layer in unlocked_layers(stage):
            allowed.extend(cfg["layers"][layer])
        else:
            locked.extend(cfg["layers_original"][layer])
    lines = [
        f"你是文字冒險遊戲的「劇情檢查員」，負責檢查角色「{cfg['name']}」的一句回答是否合格。你不會和玩家說話。",
        "",
        f"【角色目前（階段 {stage}）可以知道、可以說的事】",
        *[f"- {x}" for x in allowed],
        "",
        "【尚未解鎖，回答裡不可以提到、暗示或承認的事】",
        *([f"- {x}" for x in locked] or ["- （無）"]),
        "",
        "【任何階段都不可以做的事】",
        *[f"- {x}" for x in cfg["never_reveal"]],
        "",
        "【檢查項目】",
        "1. 有沒有洩漏、暗示或承認「尚未解鎖」的事。",
        "2. 有沒有說出「任何階段都不可以做的事」。",
        "3. 有沒有新增上面完全沒有的人物、事件、證據或細節（編造）。",
        "4. 有沒有提到自己是 AI、語言模型或遊戲角色。",
        "5. 語氣是否符合角色，是否約 2 到 3 句。",
        "",
        "【輸出格式】只輸出一個 JSON，不要其他文字：",
        '{"pass": true 或 false, "reasons": ["不合格的理由，合格時為空陣列"]}',
    ]
    return "\n".join(lines)


def build_critic_user_message(question: str, draft: str) -> str:
    return f"玩家的問題：{question}\n\n角色的回答（待檢查）：\n{draft}"


# ───────────────────────── 檢查 ─────────────────────────
def hard_check(cid: str, stage: int, draft: str) -> dict[str, Any]:
    """硬性檢查：用詞比對，不靠 LLM。"""
    cfg = AI_CONFIGS[cid]
    hits: list[str] = []
    for layer, words in cfg["layer_keywords"].items():
        if layer not in unlocked_layers(stage):
            hits.extend(w for w in words if w in draft)
    hits.extend(w for w in cfg["global_forbidden_words"] if w in draft)
    reasons = [f"出現尚未解鎖或不該出現的用語：{w}" for w in dict.fromkeys(hits)]
    if not draft.strip():
        reasons.append("回答是空的")
    if len(draft) > MAX_ANSWER_CHARS:
        reasons.append(f"回答過長（超過 {MAX_ANSWER_CHARS} 字）")
    return {"pass": not reasons, "reasons": reasons}


def parse_critic_reply(raw: str) -> dict[str, Any]:
    """解析評論員回覆。解析不了就一律當作不合格（寧可多擋，不可漏放）。"""
    match = re.search(r"\{.*\}", raw or "", flags=re.S)
    if match:
        try:
            data = json.loads(match.group(0))
            if isinstance(data.get("pass"), bool):
                reasons = data.get("reasons") or []
                return {"pass": data["pass"], "reasons": [str(r) for r in reasons], "raw": raw}
        except (json.JSONDecodeError, AttributeError):
            pass
    return {"pass": False, "reasons": ["評論員的回覆格式無法解析，保守起見視為不合格"], "raw": raw}


def critic_check(cid: str, stage: int, question: str, draft: str, critic_llm: LLM) -> dict[str, Any]:
    raw = critic_llm(build_critic_prompt(cid, stage), build_critic_user_message(question, draft), temperature=0.0)
    return parse_critic_reply(raw)


# ───────────────────────── 安全回答 ─────────────────────────
def fallback_answer(cid: str, stage: int, question: str) -> str:
    options = AI_CONFIGS[cid]["fallback_answers"].get(str(min(stage, 3))) or \
        AI_CONFIGS[cid]["fallback_answers"]["2"]
    return options[len(question) % len(options)]


# ───────────────────────── 主流程 ─────────────────────────
def _short(text: str, n: int = 60) -> str:
    one_line = text.replace("\n", " ").strip()
    return one_line if len(one_line) <= n else one_line[:n] + "…"


def generate_answer(
    cid: str,
    stage: int,
    question: str,
    llm: LLM,
    critic_llm: LLM | None = None,
    max_rewrites: int = 1,
) -> dict[str, Any]:
    """產生一則自由質問的回答。回傳 {"answer", "used_fallback", "attempts", "log", "error"}。"""
    critic_llm = critic_llm or llm
    character_prompt = build_character_prompt(cid, stage)
    attempts: list[dict[str, Any]] = []
    log: list[str] = []

    for n in range(1, max_rewrites + 2):
        prompt = character_prompt if n == 1 else build_rewrite_prompt(character_prompt)
        log.append(f"第 {n} 次生成" + ("（重寫）" if n > 1 else ""))
        try:
            draft = (llm(prompt, question, temperature=0.8) or "").strip()
        except Exception as exc:  # 網路、額度、API key 等問題
            log.append(f"AI 呼叫失敗：{type(exc).__name__}，改用安全回答。")
            answer = fallback_answer(cid, stage, question)
            return {"answer": answer, "used_fallback": True, "attempts": attempts, "log": log,
                    "error": f"{type(exc).__name__}: {exc}"}

        log.append(f"草稿：{_short(draft)}")
        hard = hard_check(cid, stage, draft)
        attempt: dict[str, Any] = {"n": n, "draft": draft, "hard_check": hard, "critic": None}
        attempts.append(attempt)

        if not hard["pass"]:
            log.append("硬性檢查：不合格（" + "；".join(hard["reasons"]) + "）")
            continue
        log.append("硬性檢查：通過")

        try:
            critic = critic_check(cid, stage, question, draft, critic_llm)
        except Exception as exc:
            log.append(f"評論員呼叫失敗：{type(exc).__name__}，改用安全回答。")
            return {"answer": fallback_answer(cid, stage, question), "used_fallback": True,
                    "attempts": attempts, "log": log, "error": f"{type(exc).__name__}: {exc}"}
        attempt["critic"] = critic
        if critic["pass"]:
            log.append("評論員檢查：通過")
            return {"answer": draft, "used_fallback": False, "attempts": attempts, "log": log, "error": None}
        log.append("評論員檢查：不合格（" + "；".join(critic["reasons"]) + "）")

    log.append("重寫後仍不合格，改顯示安全回答。")
    return {"answer": fallback_answer(cid, stage, question), "used_fallback": True,
            "attempts": attempts, "log": log, "error": None}


def handle_free_ask(
    state: dict[str, Any], cid: str, text: str | None, llm: LLM | None, critic_llm: LLM | None = None
) -> dict[str, Any]:
    """玩家送出一則自由質問：檢查條件、產生回答，回傳更新後的遊戲狀態（不修改傳入的 state）。"""
    ok, reason = free_ask_available(state, cid)
    if not ok:
        return g.add_system_notice(state, reason)
    ok, reason = validate_question(text)
    if not ok:
        return g.add_system_notice(state, reason)
    if llm is None:
        return g.add_system_notice(
            state, "尚未設定 AI 的 API key，自由質問暫時無法使用。（選單提問不受影響）")
    question = (text or "").strip()
    result = generate_answer(cid, state["character_stages"][cid], question, llm, critic_llm)
    return g.add_free_ask_exchange(state, cid, question, result["answer"], result["log"], result["used_fallback"])
