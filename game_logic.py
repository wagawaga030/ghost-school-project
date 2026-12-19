"""《你還記得我嗎？》遊戲規則模組（階段 2a：完整固定對話版，不含介面與 LLM）。

這個檔案只管「遊戲怎麼運作」，不管畫面長什麼樣子：
  - 玩家進入地點會拿到哪些線索
  - 哪些隱藏線索在什麼時候自動出現
  - 六位角色什麼時候可以升階、現在能問哪些問題

所有文字（線索、台詞、場景描述）都放在 data/ 資料夾的 JSON 檔裡，
想改文字就改那裡，不要改這個檔案。

重要觀念：每個函式都「不修改傳進來的 state」，而是回傳一份新的 state，
所以不同玩家（不同 gr.State）的進度不會互相影響。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent / "data"

CHARACTER_ORDER = [
    "lao_chen", "lin_yawen", "zhou_yuqian", "xu_jiayun", "xu_chenghao", "jian_ruoqing",
]

# 遊戲狀態中的「旗標」。前三個階段 3（證據整理、主角反轉、結局）才會用到，
# 階段 2a 只先留好欄位，預設都是 False。
FLAG_NAMES = (
    "final_evidence_completed",
    "protagonist_reveal_completed",
    "ruoqing_reveal_completed",
    "ending_completed",
)


# ───────────────────────── 讀取資料 ─────────────────────────
def _load_json(filename: str) -> Any:
    with (DATA_DIR / filename).open("r", encoding="utf-8") as f:
        return json.load(f)


CLUES_DATA: list[dict[str, Any]] = _load_json("clues.json")
CLUES_BY_ID: dict[str, dict[str, Any]] = {c["id"]: c for c in CLUES_DATA}
TOTAL_CLUES: int = len(CLUES_DATA)

_LOCATION_LIST: list[dict[str, Any]] = _load_json("locations.json")
LOCATIONS: dict[str, dict[str, Any]] = {loc["name"]: loc for loc in _LOCATION_LIST}

CHARACTERS: dict[str, dict[str, Any]] = {cid: _load_json(f"{cid}.json") for cid in CHARACTER_ORDER}

# 階段 3 資料：場景劇本、證據整理主題、開場
SCENES: dict[str, dict[str, Any]] = {s["id"]: s for s in _load_json("scenes.json")["scenes"]}
THEMES: list[dict[str, Any]] = _load_json("evidence_themes.json")["themes"]
THEMES_BY_ID: dict[str, dict[str, Any]] = {th["id"]: th for th in THEMES}
OPENING: dict[str, Any] = _load_json("opening.json")

# 兩段會連續播放的劇情：證據整理完成後的反轉，以及終章（簡若晴揭露＋結局 A）
SEQUENCES: dict[str, list[str]] = {
    "evidence": ["evidence_intro", "zhou_confession", "protagonist_memory"],
    "finale": ["ruoqing_reveal", "ending_a_1", "ending_a_2", "ending_a_3"],
}
for _seq in SEQUENCES.values():
    for _sid in _seq:
        assert _sid in SCENES, f"scenes.json 缺少場景 {_sid}"

# 舊版（階段 1）介面使用的名稱，保留以維持相容
LAO_CHEN_DATA: dict[str, Any] = CHARACTERS["lao_chen"]


# ───────────────────────── 遊戲狀態 ─────────────────────────
def create_initial_state() -> dict[str, Any]:
    """建立一位新玩家的初始遊戲狀態（供 gr.State 使用；「重新開始」也用它）。"""
    return {
        "current_location": None,
        "current_character": None,      # 介面目前選中的對話角色（None＝還沒選）
        "visited_locations": [],
        "collected_clues": [],          # 已取得的線索 ID（依取得順序）
        "unlocked_hidden_clues": [],    # 其中屬於「隱藏線索」、被自動解鎖的 ID
        "character_stages": {cid: 1 for cid in CHARACTER_ORDER},
        "asked_questions": {cid: [] for cid in CHARACTER_ORDER},
        "chat_histories": {cid: [] for cid in CHARACTER_ORDER},
        # 以下三個是方便程式判斷的狀態，會由規則自動更新
        "msn_identity_unlocked": False,
        "diary_page_3_unlocked": False,
        "zhou_2026_entry_confirmed": False,
        # 以下四個旗標留給階段 3
        "final_evidence_completed": False,
        "protagonist_reveal_completed": False,
        "ruoqing_reveal_completed": False,
        "ending_completed": False,
        # 階段 3：畫面、劇情播放、證據整理
        "screen": "start",              # start（開始）/ opening（開場）/ explore（調查）/ scene（劇情）/ end（結束）
        "active_scene": None,           # 正在播放的劇情：{"sequence", "queue", "scene_index", "beat_index"}
        "completed_scenes": [],
        "evidence_done": [],            # 已整理完成的主題 id
        "evidence_theme": None,         # 介面目前選中的整理主題
        "evidence_feedback": "",
        # AI 自由質問：最近的檢查紀錄（給介面的「評論員檢查紀錄」使用）與提示訊息
        "ai_log": [],
        "ai_notice": "",
        # 最近一次動作的提示訊息（給介面顯示用）
        "unlock_hint": "",
        "new_clue_ids": [],
        "stage_ups": [],
        "last_location_message": "請從上方選擇一個地點開始調查。",
    }


# ───────────────────────── 地點 ─────────────────────────
def get_location_names() -> list[str]:
    """回傳可探索的地點名稱（依遊戲順序）。"""
    return list(LOCATIONS.keys())


def get_location_description(location_name: str | None) -> str:
    """回傳地點的場景描述（含停電說明與可對話角色的提示）。"""
    if not location_name or location_name not in LOCATIONS:
        return "你站在舊校舍入口，外頭風雨交加。請選擇一個地點開始調查。"
    loc = LOCATIONS[location_name]
    parts = [loc["description"]]
    if loc.get("entry_note"):
        parts.append(loc["entry_note"])
    if loc.get("npc_hint"):
        parts.append(loc["npc_hint"])
    return "\n\n".join(parts)


def get_location_actions(location_name: str | None) -> list[dict[str, str]]:
    """回傳該地點的特殊按鈕（目前只有廣播室的「查看展覽用筆記型電腦」）。"""
    if not location_name or location_name not in LOCATIONS:
        return []
    return list(LOCATIONS[location_name].get("actions", []))


# ───────────────────────── 角色與問題 ─────────────────────────
def get_character_ids() -> list[str]:
    return list(CHARACTER_ORDER)


def get_character_name(cid: str) -> str:
    return CHARACTERS[cid]["name"]


def get_stage_title(cid: str, stage: int) -> str:
    return CHARACTERS[cid]["stages"][str(stage)]["title"]


def get_all_questions(cid: str) -> list[dict[str, Any]]:
    """依序取得某角色三個階段的全部 9 個問題。"""
    questions: list[dict[str, Any]] = []
    for stage_num in (1, 2, 3):
        questions.extend(CHARACTERS[cid]["stages"][str(stage_num)]["questions"])
    return questions


def get_available_questions(state: dict[str, Any], cid: str) -> list[dict[str, Any]]:
    """某角色目前階段可問的所有固定選單問題（保留前面階段的問題）。"""
    current_stage = state["character_stages"][cid]
    questions: list[dict[str, Any]] = []
    for stage_num in range(1, current_stage + 1):
        questions.extend(CHARACTERS[cid]["stages"][str(stage_num)]["questions"])
    return questions


def is_stage_completed(state: dict[str, Any], cid: str, stage: int) -> bool:
    """「完成某角色第 N 階段質問」＝該角色階段 N 的 3 題都已點選過。"""
    asked = set(state["asked_questions"][cid])
    needed = {q["id"] for q in CHARACTERS[cid]["stages"][str(stage)]["questions"]}
    return needed.issubset(asked)


# ───────────────────────── 條件判斷 ─────────────────────────
def _requirements_met(state: dict[str, Any], req: dict[str, Any]) -> bool:
    """檢查一組條件（線索、任一線索、他人階段完成、旗標）是否全部達成。"""
    collected = set(state["collected_clues"])
    if not set(req.get("clues", [])).issubset(collected):
        return False
    any_of = req.get("any_of_clues")
    if any_of and not (set(any_of) & collected):
        return False
    for other_cid, stage in req.get("completed_stages", []):
        if not is_stage_completed(state, other_cid, stage):
            return False
    for flag in req.get("flags", []):
        if not state.get(flag, False):
            return False
    return True


def _can_upgrade(state: dict[str, Any], cid: str) -> bool:
    """這位角色現在能不能升一階？"""
    stage = state["character_stages"][cid]
    if stage >= 3:
        return False
    req = CHARACTERS[cid]["stages"][str(stage + 1)]["unlock"]
    if not _requirements_met(state, req):
        return False
    # 通用規則：要從階段 2 升到階段 3，必須先問完同一角色階段 2 的全部問題
    if stage >= 2 and not is_stage_completed(state, cid, stage):
        return False
    return True


def _collect_clue(state: dict[str, Any], clue_id: str) -> bool:
    """把線索放進調查紀錄；已經有了就不重複加入。回傳是否真的新增。"""
    if clue_id in state["collected_clues"]:
        return False
    state["collected_clues"].append(clue_id)
    return True


def _add_ruoqing_after_reveal_line(state: dict[str, Any]) -> None:
    """簡若晴升到階段 3（一定發生在主角反轉之後）時，她會先說出那句專屬台詞。"""
    quotes = CHARACTERS["jian_ruoqing"].get("extras", {}).get("after_protagonist_reveal", [])
    if quotes:
        state["chat_histories"]["jian_ruoqing"].append(
            {"question_id": 0, "stage": 3, "question": None, "answer": quotes[0]})


def _refresh(state: dict[str, Any]) -> None:
    """每次玩家動作後，統一檢查：隱藏線索該不該自動出現、角色該不該升階。

    直接修改傳進來的 state（只在函式內部對「複製品」使用）。
    保證：同一次檢查中，每位角色最多只升一階。
    """
    upgraded: set[str] = set()
    changed = True
    while changed:
        changed = False

        # 1) 自動解鎖的線索
        for clue in CLUES_DATA:
            rule = clue["acquire"]
            if rule["type"] != "auto" or clue["id"] in state["collected_clues"]:
                continue
            if _requirements_met(state, rule):
                _collect_clue(state, clue["id"])
                state["new_clue_ids"].append(clue["id"])
                if clue["hidden"]:
                    state["unlocked_hidden_clues"].append(clue["id"])
                changed = True

        # 2) 角色升階（一次檢查最多升一階）
        for cid in CHARACTER_ORDER:
            if cid in upgraded:
                continue
            if _can_upgrade(state, cid):
                state["character_stages"][cid] += 1
                upgraded.add(cid)
                state["stage_ups"].append({"character": cid, "stage": state["character_stages"][cid]})
                if cid == "jian_ruoqing" and state["character_stages"][cid] == 3:
                    _add_ruoqing_after_reveal_line(state)
                changed = True

    # 3) 同步方便判斷用的狀態欄位
    collected = set(state["collected_clues"])
    state["msn_identity_unlocked"] = "CLUE_MSN_IDENTITY_2006" in collected
    state["diary_page_3_unlocked"] = "CLUE_DIARY_3_2006" in collected
    state["zhou_2026_entry_confirmed"] = (
        "CLUE_KEY_LOG_2026" in collected and is_stage_completed(state, "zhou_yuqian", 2)
    )

    # 4) 整理要顯示給玩家的提示文字
    hints = [f"你覺得{get_character_name(u['character'])}還有事沒說，可以追問了。" for u in state["stage_ups"]]
    state["unlock_hint"] = "\n".join(hints)


def _begin_action(state: dict[str, Any]) -> dict[str, Any]:
    """每次玩家動作開始時：複製一份 state，並清掉上一次動作的提示。"""
    new_state = copy.deepcopy(state)
    new_state["unlock_hint"] = ""
    new_state["new_clue_ids"] = []
    new_state["stage_ups"] = []
    return new_state


def _clue_line(clue: dict[str, Any]) -> str:
    return f"- **[{clue['display_year']}] {clue['name']}**：{clue['text']}"


def _compose_found_message(location_name: str, direct_ids: list[str], extra_prefix: str = "") -> str:
    """組合「你發現了新線索」的訊息文字（包含自動解鎖的隱藏線索）。"""
    lines: list[str] = []
    for cid in direct_ids:
        lines.append(_clue_line(CLUES_BY_ID[cid]))
    return f"你在「{location_name}」{extra_prefix}發現了新線索：\n" + "\n".join(lines)


def _append_auto_unlock_message(message: str, state: dict[str, Any], direct_ids: list[str]) -> str:
    """把「剛剛自動解鎖」的線索（不是直接拿到的）加在訊息後面，標成新發現。"""
    auto_ids = [cid for cid in state["new_clue_ids"] if cid not in direct_ids]
    if not auto_ids:
        return message
    blocks = []
    for cid in auto_ids:
        clue = CLUES_BY_ID[cid]
        notice = clue.get("unlock_notice")
        head = f"{notice}\n" if notice else ""
        blocks.append(f"{head}{_clue_line(clue)}")
    return message + "\n\n**【新發現】**\n" + "\n".join(blocks)


# ───────────────────────── 玩家動作 ─────────────────────────
def enter_location(state: dict[str, Any], location_name: str) -> dict[str, Any]:
    """進入地點：一次取得該地點的一般線索，之後自動檢查隱藏線索與角色升階。"""
    if location_name not in LOCATIONS:
        raise ValueError(f"未知的地點名稱：{location_name}")

    new_state = _begin_action(state)
    new_state["current_location"] = location_name
    if location_name not in new_state["visited_locations"]:
        new_state["visited_locations"].append(location_name)

    direct_ids: list[str] = []
    for clue in CLUES_DATA:
        if clue["acquire"]["type"] == "enter_location" and clue["location"] == location_name:
            if _collect_clue(new_state, clue["id"]):
                direct_ids.append(clue["id"])
                new_state["new_clue_ids"].append(clue["id"])

    _refresh(new_state)

    if direct_ids:
        message = _compose_found_message(location_name, direct_ids)
    else:
        message = f"你再次查看了「{location_name}」，這裡沒有新的線索了。"
    new_state["last_location_message"] = _append_auto_unlock_message(message, new_state, direct_ids)
    return new_state


def use_laptop(state: dict[str, Any]) -> dict[str, Any]:
    """在廣播室按下「查看展覽用筆記型電腦」，取得廣播備份音檔。"""
    new_state = _begin_action(state)
    if new_state["current_location"] != "廣播室":
        new_state["last_location_message"] = "你不在廣播室，沒有辦法查看展覽用的筆記型電腦。"
        return new_state

    action = LOCATIONS["廣播室"]["actions"][0]
    clue_id = action["clue"]
    if _collect_clue(new_state, clue_id):
        new_state["new_clue_ids"].append(clue_id)
        direct_ids = [clue_id]
        message = _compose_found_message("廣播室", direct_ids, extra_prefix="的筆記型電腦裡")
    else:
        direct_ids = []
        message = "你又翻了一遍筆記型電腦裡的備份資料，沒有新的發現。"

    _refresh(new_state)
    new_state["last_location_message"] = _append_auto_unlock_message(message, new_state, direct_ids)
    return new_state


def answer_question(state: dict[str, Any], cid: str, question_id: int) -> dict[str, Any]:
    """回答某角色的固定選單問題，記錄已問過，並在回答後檢查隱藏線索與升階。"""
    available = get_available_questions(state, cid)
    target = next((q for q in available if q["id"] == question_id), None)
    if target is None:
        raise ValueError(f"{get_character_name(cid)} 的問題編號 {question_id} 尚未解鎖或不存在。")

    new_state = _begin_action(state)
    if question_id not in new_state["asked_questions"][cid]:
        new_state["asked_questions"][cid].append(question_id)

    # 重複點選已問過的問題：把舊的那筆移到最後，不重複出現
    history = [h for h in new_state["chat_histories"][cid] if h["question_id"] != question_id]
    history.append({
        "question_id": target["id"],
        "stage": target["stage"],
        "question": target["question"],
        "answer": target["answer"],
    })
    new_state["chat_histories"][cid] = history

    _refresh(new_state)

    auto_ids = [c for c in new_state["new_clue_ids"]]
    if auto_ids:
        new_state["last_location_message"] = _append_auto_unlock_message(
            "你和對方談完之後，想起了一些事。", new_state, [])
    return new_state


def select_character(state: dict[str, Any], cid: str | None) -> dict[str, Any]:
    """選擇要對話的角色。這不算「遊戲動作」，所以不會清掉目前的解鎖提示。"""
    if cid is not None and cid not in CHARACTERS:
        raise ValueError(f"未知的角色：{cid}")
    new_state = copy.deepcopy(state)
    new_state["current_character"] = cid
    return new_state


def has_unasked_questions(state: dict[str, Any], cid: str) -> bool:
    """這位角色目前可問的問題中，還有沒有沒問過的？（介面用來顯示「還有話沒問」的小記號）"""
    asked = set(state["asked_questions"][cid])
    return any(q["id"] not in asked for q in get_available_questions(state, cid))


def add_system_notice(state: dict[str, Any], message: str) -> dict[str, Any]:
    """AI 自由質問無法進行時（條件不足、沒有 key、輸入不合格），顯示一則提示，不改動其他進度。"""
    new_state = copy.deepcopy(state)
    new_state["ai_notice"] = message
    return new_state


def add_free_ask_exchange(
    state: dict[str, Any], cid: str, question: str, answer: str, log: list[str], used_fallback: bool
) -> dict[str, Any]:
    """把一則自由質問與回答放進該角色的對話紀錄，並記下評論員的檢查紀錄。"""
    new_state = _begin_action(state)
    new_state["ai_notice"] = ""
    history = new_state["chat_histories"][cid]
    ai_count = sum(1 for h in history if h.get("ai"))
    history.append({
        "question_id": -(ai_count + 1),     # 負數：和選單問題（1～9）區分
        "stage": new_state["character_stages"][cid],
        "question": question,
        "answer": answer,
        "ai": True,
    })
    new_state["ai_log"].append({
        "character": cid,
        "stage": new_state["character_stages"][cid],
        "question": question,
        "answer": answer,
        "used_fallback": used_fallback,
        "lines": list(log),
    })
    new_state["ai_log"] = new_state["ai_log"][-10:]       # 只留最近 10 筆
    return new_state


def set_flag(state: dict[str, Any], flag: str, value: bool = True) -> dict[str, Any]:
    """設定旗標（階段 3 會用，例如主角反轉完成），並重新檢查升階。"""
    if flag not in FLAG_NAMES:
        raise ValueError(f"未知的旗標：{flag}")
    new_state = _begin_action(state)
    new_state[flag] = value
    _refresh(new_state)
    return new_state



# ═════════════════════════ 階段 3：開場、證據整理、劇情、結局 ═════════════════════════
def begin_game(state: dict[str, Any]) -> dict[str, Any]:
    """按下「開始調查」：先看開場信與開場事件。"""
    new_state = copy.deepcopy(state)
    new_state["screen"] = "opening"
    return new_state


def start_investigation(state: dict[str, Any]) -> dict[str, Any]:
    """看完開場，進入舊校舍開始調查。"""
    new_state = copy.deepcopy(state)
    new_state["screen"] = "explore"
    return new_state


# ── 證據整理 ──
def get_visible_themes(state: dict[str, Any]) -> list[dict[str, Any]]:
    """目前畫面上看得到的整理主題。需要先完成前面主題的主題（主角的記憶）要等前面都完成才會出現，避免提早劇透。"""
    return [th for th in THEMES if set(th["requires_themes"]).issubset(state["evidence_done"])]


def theme_status(state: dict[str, Any], theme_id: str) -> tuple[str, str]:
    """回傳 (狀態, 說明)。狀態：done 已完成 / available 可整理 / locked 還不能整理。"""
    if theme_id in state["evidence_done"]:
        return "done", ""
    theme = THEMES_BY_ID[theme_id]
    if not set(theme["requires_themes"]).issubset(state["evidence_done"]):
        return "locked", "要先整理完前面的主題。"
    for tm in theme["required_testimonies"]:
        if not is_stage_completed(state, tm["character"], tm["stage"]):
            return "locked", "還缺少相關人物的證詞，請繼續追問他們。"
    return "available", ""


def get_evidence_choices(state: dict[str, Any]) -> list[tuple[str, str]]:
    """整理證據時可以勾選的項目：玩家目前已取得的所有線索。"""
    choices: list[tuple[str, str]] = []
    for clue in get_collected_clue_details(state):
        year = clue["display_year"]
        label_year = f"{year} 年" if isinstance(year, int) else "年份不明"
        choices.append((f"[{label_year}] {clue['name']}", clue["id"]))
    return choices


def select_evidence_theme(state: dict[str, Any], theme_id: str | None) -> dict[str, Any]:
    new_state = copy.deepcopy(state)
    if theme_id is not None and theme_id not in THEMES_BY_ID:
        raise ValueError(f"未知的主題：{theme_id}")
    new_state["evidence_theme"] = theme_id
    new_state["evidence_feedback"] = ""
    return new_state


def submit_evidence(state: dict[str, Any], theme_id: str, selected: list[str]) -> dict[str, Any]:
    """提交一個主題的整理結果。勾選必須包含全部關鍵線索，而且不能勾到與主題無關的線索。"""
    if theme_id not in THEMES_BY_ID:
        raise ValueError(f"未知的主題：{theme_id}")
    new_state = _begin_action(state)
    new_state["evidence_theme"] = theme_id
    theme = THEMES_BY_ID[theme_id]

    status, reason = theme_status(new_state, theme_id)
    if status == "done":
        new_state["evidence_feedback"] = f"「{theme['name']}」已經整理完成了。"
        return new_state
    if status == "locked":
        new_state["evidence_feedback"] = reason
        return new_state

    chosen = set(selected)
    required = set(theme["required_clues"])
    allowed = required | set(theme["allowed_extra_clues"])
    missing = required - chosen
    wrong = chosen - allowed

    if not missing and not wrong:
        new_state["evidence_done"].append(theme_id)
        new_state["evidence_feedback"] = f"「{theme['name']}」整理完成。這些證據拼在一起，已經足夠說明一件事。"
        if len(new_state["evidence_done"]) == len(THEMES):
            new_state["final_evidence_completed"] = True
            _start_sequence(new_state, "evidence")
    else:
        parts = []
        if wrong:
            parts.append(f"其中有 {len(wrong)} 項和「{theme['name']}」沒有關係")
        if missing:
            parts.append(f"還缺少 {len(missing)} 項關鍵證據")
        new_state["evidence_feedback"] = "再想一想：" + "，".join(parts) + "。"
    return new_state


# ── 劇情播放 ──
def _start_sequence(state: dict[str, Any], sequence: str) -> None:
    state["active_scene"] = {
        "sequence": sequence, "queue": list(SEQUENCES[sequence]), "scene_index": 0, "beat_index": 0,
    }
    state["screen"] = "scene"


def get_scene_view(state: dict[str, Any]) -> dict[str, Any] | None:
    """目前播放到哪裡：回傳場景標題、已出現的句子、以及「繼續」按鈕該寫什麼。"""
    active = state.get("active_scene")
    if not active:
        return None
    scene = SCENES[active["queue"][active["scene_index"]]]
    shown = scene["beats"][: active["beat_index"] + 1]
    last_beat = active["beat_index"] >= len(scene["beats"]) - 1
    last_scene = active["scene_index"] >= len(active["queue"]) - 1
    if not last_beat:
        label = "繼續"
    elif not last_scene:
        label = "下一幕"
    else:
        label = "結束" if active["sequence"] == "finale" else "繼續調查"
    return {"id": scene["id"], "title": scene["title"], "beats": shown, "button_label": label}


def advance_scene(state: dict[str, Any]) -> dict[str, Any]:
    """按下「繼續」：播放下一句；一幕播完換下一幕；整段播完就回到調查（或結局）。"""
    new_state = _begin_action(state)
    active = new_state.get("active_scene")
    if not active:
        return new_state
    scene = SCENES[active["queue"][active["scene_index"]]]
    if active["beat_index"] < len(scene["beats"]) - 1:
        active["beat_index"] += 1
        return new_state

    # 這一幕播完了
    if scene["id"] not in new_state["completed_scenes"]:
        new_state["completed_scenes"].append(scene["id"])
    if scene["id"] == "ruoqing_reveal":
        new_state["ruoqing_reveal_completed"] = True

    if active["scene_index"] < len(active["queue"]) - 1:
        active["scene_index"] += 1
        active["beat_index"] = 0
        return new_state

    # 整段播完
    sequence = active["sequence"]
    new_state["active_scene"] = None
    if sequence == "evidence":
        new_state["protagonist_reveal_completed"] = True
        new_state["screen"] = "explore"
        _refresh(new_state)
        new_state["last_location_message"] = "你終於想起來了。廣播室裡的人，似乎還有話沒說完。"
    else:
        new_state["ending_completed"] = True
        new_state["screen"] = "end"
    return new_state


def finale_ready(state: dict[str, Any]) -> bool:
    """主角反轉完成，而且簡若晴階段 3 的三題都問完了，就可以進入終章。"""
    return (
        state["protagonist_reveal_completed"]
        and not state["ending_completed"]
        and state["screen"] == "explore"
        and is_stage_completed(state, "jian_ruoqing", 3)
    )


def start_finale(state: dict[str, Any]) -> dict[str, Any]:
    new_state = _begin_action(state)
    if finale_ready(new_state):
        _start_sequence(new_state, "finale")
    return new_state


def dev_play_sequence(state: dict[str, Any], sequence: str) -> dict[str, Any]:
    """【測試用】直接播放某一段劇情（不需要先達成條件），方便檢查畫面。"""
    if sequence not in SEQUENCES:
        raise ValueError(f"未知的劇情：{sequence}")
    new_state = _begin_action(state)
    _start_sequence(new_state, sequence)
    return new_state


# ───────────────────────── 查詢（給介面使用）─────────────────────────
def get_collected_clue_details(state: dict[str, Any]) -> list[dict[str, Any]]:
    """依取得順序回傳玩家目前已收集線索的完整資料（未解鎖的隱藏線索不會出現）。"""
    return [CLUES_BY_ID[cid] for cid in state["collected_clues"] if cid in CLUES_BY_ID]


# ───────────────────────── 舊版相容（階段 1 的名稱）─────────────────────────
def get_all_lao_chen_questions() -> list[dict[str, Any]]:
    return get_all_questions("lao_chen")


def get_lao_chen_available_questions(state: dict[str, Any]) -> list[dict[str, Any]]:
    return get_available_questions(state, "lao_chen")


def answer_lao_chen_question(state: dict[str, Any], question_id: int) -> dict[str, Any]:
    return answer_question(state, "lao_chen", question_id)
