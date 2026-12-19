"""《你還記得我嗎？》Gradio 網頁介面（階段 3：開場 → 調查 → 證據整理 → 反轉 → 結局 A）。

這個檔案只負責「畫面」：
  - 把 game_logic.py 算出來的遊戲狀態，轉成畫面上要顯示的文字與按鈕
  - 玩家按按鈕時，呼叫 game_logic.py 的對應功能

遊戲規則（誰什麼時候升階、線索何時出現、證據怎麼算對）都在 game_logic.py，不在這裡。
目前仍是固定對話版本（沒有呼叫 LLM）。
"""

from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import Any

import gradio as gr

import ai_chat
import llm_client
from game_logic import (
    OPENING,
    THEMES,
    TOTAL_CLUES,
    advance_scene,
    answer_question,
    begin_game,
    create_initial_state,
    dev_play_sequence,
    enter_location,
    finale_ready,
    get_all_questions,
    get_available_questions,
    get_character_ids,
    get_character_name,
    get_collected_clue_details,
    get_evidence_choices,
    get_location_actions,
    get_location_description,
    get_location_names,
    get_scene_view,
    get_stage_title,
    get_visible_themes,
    has_unasked_questions,
    select_character,
    select_evidence_theme,
    set_flag,
    start_finale,
    start_investigation,
    submit_evidence,
    theme_status,
    use_laptop,
)

CHARACTER_IDS = get_character_ids()          # 六位角色
LOCATION_NAMES = get_location_names()        # 六個地點
QUESTION_SLOTS = 9                           # 每位角色最多 9 題，用同一組 9 顆按鈕輪流顯示
THEME_SLOTS = len(THEMES)                    # 四個證據主題
LAPTOP_LABEL = get_location_actions("廣播室")[0]["label"]

# 畫面上所有「會隨遊戲狀態改變」的元件，順序必須和 build_app 裡的 game_outputs 完全一致
OUTPUT_NAMES: tuple[str, ...] = (
    "state",
    "start_screen", "opening_screen", "game_screen", "scene_screen", "end_screen",
    "scene_title", "scene_text", "continue_btn",
    "location_display", "clue_notice", "laptop_btn", "unlock_hint", "chat",
    "clues_accordion", "clues_log",
    *(f"char_{i}" for i in range(len(CHARACTER_IDS))),
    *(f"q_{i}" for i in range(QUESTION_SLOTS)),
    *(f"loc_{i}" for i in range(len(LOCATION_NAMES))),
    *(f"theme_{i}" for i in range(THEME_SLOTS)),
    "evidence_header", *(f"evidence_checks_{i}" for i in range(len(LOCATION_NAMES))),
    "evidence_submit", "evidence_feedback",
    "finale_btn",
    "ask_group", "ask_box", "ask_notice", "ai_log_accordion", "ai_log_md",
)

# ───────────────────────── 外觀（暗色復古氣氛）─────────────────────────
# 樣式表獨立放在 assets/style.css，只管顏色與排版，不影響遊戲規則。
CSS_PATH = Path(__file__).resolve().parent / "assets" / "style.css"
CSS = CSS_PATH.read_text(encoding="utf-8")


# ───────────────────────── 文字組合 ─────────────────────────
def _year_label(clue: dict[str, Any]) -> str:
    year = clue["display_year"]
    return f"{year} 年" if isinstance(year, int) else "年份不明"


def _format_opening() -> str:
    letter_ps = "".join(f"<p>{line}</p>" for line in OPENING["letter"])
    event = "\n\n".join(OPENING["event"])
    return f'### 一封信\n\n<div class="letter-card">{letter_ps}</div>\n\n---\n\n{event}'


def _format_beat(beat: dict[str, str]) -> str:
    kind, text = beat["type"], beat["text"]
    speaker = beat.get("speaker", "")
    if speaker == "玩家":
        speaker = "你"
    text = text.replace("玩家", "你")        # 旁白不對「玩家」說話，改成「你」
    if kind == "dialogue":
        return f'<div class="beat-dialogue"><span class="beat-speaker">{speaker}</span>：「{text}」</div>'
    if kind == "inner":
        return f'<div class="beat-inner"><b>{speaker}</b>（內心）：{text}</div>'
    if kind == "system":
        return f'<div class="beat-system">{text}</div>'
    if kind == "diary":
        return f'<div class="beat-diary">{text}</div>'
    return f'<div class="beat-narration">{text}</div>'        # narration


def _format_scene(state: dict[str, Any]) -> tuple[str, str, str]:
    view = get_scene_view(state)
    if not view:
        return "", "", "繼續"
    body = "\n\n".join(_format_beat(b) for b in view["beats"])
    return f"## {view['title']}", body, view["button_label"]


# ───────────────────────── 圖片（缺檔就不顯示，不影響遊戲） ─────────────────────────
IMAGE_DIR = Path(__file__).parent / "assets" / "images"
LOCATION_IMAGE_FILES = {
    "校工工具間": "toolroom", "舊校舍走廊": "corridor", "廣播室": "broadcast",
    "三年二班教室": "classroom", "教室外置物櫃": "locker", "教務處": "office",
}
_IMAGE_CACHE: dict[str, str] = {}


def _image_html(stem: str, css_class: str, alt: str) -> str:
    """把 assets/images/<stem>.jpg 轉成內嵌圖片；找不到檔案就回傳空字串。"""
    if stem not in _IMAGE_CACHE:
        html = ""
        for ext in ("jpg", "jpeg", "png"):
            path = IMAGE_DIR / f"{stem}.{ext}"
            if path.exists():
                mime = "image/png" if ext == "png" else "image/jpeg"
                data = base64.b64encode(path.read_bytes()).decode("ascii")
                html = f'<img class="pic {css_class}" src="data:{mime};base64,{data}" alt="{alt}">\n\n'
                break
        _IMAGE_CACHE[stem] = html
    return _IMAGE_CACHE[stem]


def _format_location_section(state: dict[str, Any]) -> str:
    loc = state["current_location"]
    desc = get_location_description(loc)
    if loc:
        pic = _image_html(LOCATION_IMAGE_FILES.get(loc, ""), "pic-scene", loc) if loc in LOCATION_IMAGE_FILES else ""
        return f"{pic}### 目前地點：{loc}\n\n{desc}"
    return f"### 舊校舍入口\n\n{desc}"


def _format_unlock_hint(state: dict[str, Any]) -> str:
    """剛剛有角色升階時，顯示「可以追問了」的提示；另外顯示目前選中角色的進度。"""
    lines: list[str] = []
    cid = state.get("current_character")
    if cid:
        lines.append(_image_html(cid, "pic-portrait", get_character_name(cid)).strip())
    hint = state.get("unlock_hint", "")
    if hint:
        quoted = "\n>\n".join(f"> <b>【新發現提示】{h}</b>" for h in hint.split("\n"))
        lines.append(quoted)
    if cid:
        stage = state["character_stages"][cid]
        lines.append(
            f"目前與{get_character_name(cid)}的對話進度：{get_stage_title(cid, stage)}（階段 {stage} / 3）"
        )
    else:
        lines.append("請在下方選擇一位角色開始對話。（● 代表這位角色還有問題沒問）")
    return "\n\n".join(lines)


def _format_chat_messages(state: dict[str, Any]) -> list[dict[str, str]]:
    """目前選中角色的對話紀錄（每位角色各自保存）。question 是 None 的，是角色主動說的話。"""
    cid = state.get("current_character")
    if not cid:
        return []
    messages: list[dict[str, str]] = []
    for item in state["chat_histories"][cid]:
        if item["question"] is not None:
            tag = "自由質問" if item.get("ai") else f"階段 {item['stage']}"
            messages.append({"role": "user", "content": f"【{tag}】{item['question']}"})
        messages.append({"role": "assistant", "content": item["answer"]})
    return messages


def _format_clues_accordion_label(state: dict[str, Any]) -> str:
    return f"調查紀錄｜已取得 {len(get_collected_clue_details(state))} / {TOTAL_CLUES} 條線索"


def _format_clues_body(state: dict[str, Any]) -> str:
    """調查紀錄：只顯示線索的「玩家看到的名稱與文字」，不顯示任何內部欄位。"""
    clues = get_collected_clue_details(state)
    if not clues:
        return "（尚未取得任何線索。請前往各個地點調查。）"
    items = [
        f'<details class="clue-card"><summary class="clue-card-title">[{_year_label(clue)}] {clue["name"]}（地點：{clue["location"]}）</summary>'
        f'<div class="clue-card-body">{clue["text"]}</div></details>'
        for clue in clues
    ]
    return "\n".join(items)


def _format_evidence_header(state: dict[str, Any]) -> str:
    visible = get_visible_themes(state)
    done = len([t for t in visible if t["id"] in state["evidence_done"]])
    lines = [f"已整理 {done} / {len(visible)} 個主題。選一個主題，從你已取得的線索中，勾出屬於這個主題的所有證據。"]
    theme_id = state.get("evidence_theme")
    if theme_id:
        status, reason = theme_status(state, theme_id)
        name = next(t["name"] for t in THEMES if t["id"] == theme_id)
        if status == "done":
            lines.append(f"<b>「{name}」已整理完成。</b>")
        elif status == "locked":
            lines.append(f"<b>「{name}」目前還不能整理。</b>{reason}")
        else:
            lines.append(f"<b>正在整理：「{name}」</b>")
    return "\n\n".join(lines)


def _format_ai_log(state: dict[str, Any]) -> str:
    """評論員檢查紀錄：給評分者與開發者看「AI 回答在顯示前被檢查了什麼」。"""
    entries = state.get("ai_log", [])
    if not entries:
        return "（還沒有自由質問紀錄。）"
    blocks = []
    for n, e in enumerate(reversed(entries), start=1):
        result = "改用安全回答" if e["used_fallback"] else "通過檢查後顯示"
        lines = "\n".join(f"- {line}" for line in e["lines"])
        blocks.append(
            f"**第 {len(entries) - n + 1} 筆｜{get_character_name(e['character'])}（階段 {e['stage']}）｜{result}**\n\n"
            f"問：{e['question']}\n\n{lines}")
    return "\n\n---\n\n".join(blocks)


def _ask_group_visible(state: dict[str, Any]) -> bool:
    cid = state.get("current_character")
    return bool(cid) and ai_chat.free_ask_available(state, cid)[0]


_LLM_CACHE: dict[str, Any] = {}


def _get_llm():
    if "llm" not in _LLM_CACHE:
        _LLM_CACHE["llm"] = llm_client.get_llm()
    return _LLM_CACHE["llm"]


# ───────────────────────── 按鈕與元件更新 ─────────────────────────
def _location_button_updates(state: dict[str, Any]) -> list[Any]:
    current = state["current_location"]
    return [gr.update(variant="primary" if name == current else "secondary") for name in LOCATION_NAMES]


def _laptop_button_update(state: dict[str, Any]) -> Any:
    return gr.update(visible=(state["current_location"] == "廣播室"), value=LAPTOP_LABEL)


def _character_button_updates(state: dict[str, Any]) -> list[Any]:
    current = state.get("current_character")
    updates: list[Any] = []
    for cid in CHARACTER_IDS:
        stage = state["character_stages"][cid]
        dot = " ●" if has_unasked_questions(state, cid) else ""
        label = f"{get_character_name(cid)}｜階段 {stage}/3{dot}"
        updates.append(gr.update(value=label, variant="primary" if cid == current else "secondary"))
    return updates


def _question_button_updates(state: dict[str, Any]) -> list[Any]:
    cid = state.get("current_character")
    if not cid:
        return [gr.update(visible=False) for _ in range(QUESTION_SLOTS)]
    all_questions = get_all_questions(cid)
    available_ids = {q["id"] for q in get_available_questions(state, cid)}
    asked_ids = set(state["asked_questions"][cid])
    updates: list[Any] = []
    for slot in range(QUESTION_SLOTS):
        q = all_questions[slot] if slot < len(all_questions) else None
        if q is None or q["id"] not in available_ids:
            updates.append(gr.update(visible=False))
            continue
        mark = "（已問過）" if q["id"] in asked_ids else ""
        updates.append(gr.update(value=f"【階段 {q['stage']}】{q['question']}{mark}", visible=True))
    return updates


def _chat_update(state: dict[str, Any]) -> Any:
    cid = state.get("current_character")
    label = f"與{get_character_name(cid)}的對話紀錄" if cid else "對話紀錄"
    return gr.update(value=_format_chat_messages(state), label=label)


def _theme_button_updates(state: dict[str, Any]) -> list[Any]:
    visible_ids = {t["id"] for t in get_visible_themes(state)}
    updates: list[Any] = []
    for theme in THEMES:
        if theme["id"] not in visible_ids:
            updates.append(gr.update(visible=False))
            continue
        status, _ = theme_status(state, theme["id"])
        suffix = "（已完成）" if status == "done" else ""
        updates.append(gr.update(
            value=f"{theme['name']}{suffix}", visible=True,
            variant="primary" if theme["id"] == state.get("evidence_theme") else "secondary"))
    return updates


def _evidence_choices_by_location(state: dict[str, Any]) -> list[list[tuple[str, str]]]:
    """證據勾選項依「線索所在地點」分組（順序與六個地點按鈕相同）。"""
    groups: list[list[tuple[str, str]]] = [[] for _ in LOCATION_NAMES]
    for clue in get_collected_clue_details(state):
        year = clue["display_year"]
        label_year = f"{year} 年" if isinstance(year, int) else "年份不明"
        loc = clue["location"]
        idx = LOCATION_NAMES.index(loc) if loc in LOCATION_NAMES else len(LOCATION_NAMES) - 1
        groups[idx].append((f"[{label_year}] {clue['name']}", clue["id"]))
    return groups


def _evidence_form_visible(state: dict[str, Any]) -> bool:
    theme_id = state.get("evidence_theme")
    return bool(theme_id) and theme_status(state, theme_id)[0] == "available"


def _render(state: dict[str, Any], reset_accordion: bool = False, reset_checks: bool = False,
            clear_ask: bool = False) -> tuple[Any, ...]:
    """把遊戲狀態轉成畫面所有元件的更新值（順序由 OUTPUT_NAMES 決定）。"""
    screen = state["screen"]
    scene_title, scene_text, continue_label = _format_scene(state)
    label = _format_clues_accordion_label(state)
    form_visible = _evidence_form_visible(state)
    by_loc = _evidence_choices_by_location(state)
    check_updates: list[Any] = []
    for loc_name, choices in zip(LOCATION_NAMES, by_loc):
        upd: dict[str, Any] = {
            "choices": choices,
            "label": f"{loc_name}（{len(choices)} 條線索）",
            "visible": form_visible and bool(choices),
        }
        if reset_checks:
            upd["value"] = []
        check_updates.append(gr.update(**upd))

    values: dict[str, Any] = {
        "state": state,
        "start_screen": gr.update(visible=screen == "start"),
        "opening_screen": gr.update(visible=screen == "opening"),
        "game_screen": gr.update(visible=screen == "explore"),
        "scene_screen": gr.update(visible=screen == "scene"),
        "end_screen": gr.update(visible=screen == "end"),
        "scene_title": scene_title,
        "scene_text": scene_text,
        "continue_btn": gr.update(value=continue_label),
        "location_display": _format_location_section(state),
        "clue_notice": state["last_location_message"],
        "laptop_btn": _laptop_button_update(state),
        "unlock_hint": _format_unlock_hint(state),
        "chat": _chat_update(state),
        "clues_accordion": gr.update(label=label, open=False) if reset_accordion else gr.update(label=label),
        "clues_log": _format_clues_body(state),
        "evidence_header": _format_evidence_header(state),
        "evidence_submit": gr.update(visible=form_visible),
        "evidence_feedback": state.get("evidence_feedback", ""),
        "finale_btn": gr.update(visible=finale_ready(state)),
        "ask_group": gr.update(visible=_ask_group_visible(state)),
        "ask_box": gr.update(value="") if clear_ask else gr.update(),
        "ask_notice": state.get("ai_notice", ""),
        "ai_log_accordion": gr.update(visible=bool(state.get("ai_log"))),
        "ai_log_md": _format_ai_log(state),
    }
    for i, upd in enumerate(check_updates):
        values[f"evidence_checks_{i}"] = upd
    for i, upd in enumerate(_character_button_updates(state)):
        values[f"char_{i}"] = upd
    for i, upd in enumerate(_question_button_updates(state)):
        values[f"q_{i}"] = upd
    for i, upd in enumerate(_location_button_updates(state)):
        values[f"loc_{i}"] = upd
    for i, upd in enumerate(_theme_button_updates(state)):
        values[f"theme_{i}"] = upd
    return tuple(values[name] for name in OUTPUT_NAMES)


# ───────────────────────── 按鈕事件 ─────────────────────────
def on_start_game() -> tuple[Any, ...]:
    return _render(begin_game(create_initial_state()), reset_accordion=True, reset_checks=True)


def on_enter_school(state: dict[str, Any]) -> tuple[Any, ...]:
    return _render(start_investigation(state))


def on_reset_game() -> tuple[Any, ...]:
    return _render(create_initial_state(), reset_accordion=True, reset_checks=True)


def on_enter_location(state: dict[str, Any], location_name: str) -> tuple[Any, ...]:
    return _render(enter_location(state, location_name))


def on_use_laptop(state: dict[str, Any]) -> tuple[Any, ...]:
    return _render(use_laptop(state))


def on_select_character(state: dict[str, Any], cid: str) -> tuple[Any, ...]:
    return _render(select_character(state, cid))


def on_ask_question(state: dict[str, Any], slot: int) -> tuple[Any, ...]:
    """slot 是第幾顆問題按鈕（0～8）。對應到目前選中角色的第 slot+1 題。"""
    cid = state.get("current_character")
    if not cid:
        return _render(state)
    all_questions = get_all_questions(cid)
    if slot >= len(all_questions):
        return _render(state)
    question_id = all_questions[slot]["id"]
    available_ids = {q["id"] for q in get_available_questions(state, cid)}
    if question_id not in available_ids:
        return _render(state)
    return _render(answer_question(state, cid, question_id))


def on_free_ask(state: dict[str, Any], text: str | None) -> tuple[Any, ...]:
    """玩家在輸入框送出自由質問（目前只有老陳、階段 2 之後）。"""
    cid = state.get("current_character")
    if not cid:
        return _render(state)
    llm = _get_llm()
    new_state = ai_chat.handle_free_ask(state, cid, text, llm, llm)
    return _render(new_state, clear_ask=not new_state.get("ai_notice"))


def on_select_theme(state: dict[str, Any], slot: int) -> tuple[Any, ...]:
    visible_ids = [t["id"] for t in get_visible_themes(state)]
    theme_id = THEMES[slot]["id"]
    if theme_id not in visible_ids:
        return _render(state)
    return _render(select_evidence_theme(state, theme_id), reset_checks=True)


def on_submit_evidence(state: dict[str, Any], *selected_groups: list[str] | None) -> tuple[Any, ...]:
    """六個地點的勾選結果合併成一份，再交給 game_logic 判斷。"""
    theme_id = state.get("evidence_theme")
    if not theme_id:
        return _render(state)
    selected = [cid for group in selected_groups for cid in (group or [])]
    new_state = submit_evidence(state, theme_id, selected)
    passed = theme_id in new_state["evidence_done"]
    # 答錯時保留玩家剛才勾的內容，方便修改；答對才清空
    return _render(new_state, reset_checks=passed)


def on_continue(state: dict[str, Any]) -> tuple[Any, ...]:
    return _render(advance_scene(state))


def on_finale(state: dict[str, Any]) -> tuple[Any, ...]:
    return _render(start_finale(state))


def on_dev_set_reveal(state: dict[str, Any]) -> tuple[Any, ...]:
    """【測試用】手動把「主角反轉完成」打開，方便測試簡若晴的階段 3。"""
    return _render(set_flag(state, "protagonist_reveal_completed", True))


def on_dev_play_evidence(state: dict[str, Any]) -> tuple[Any, ...]:
    """【測試用】直接播放「周予謙坦白 → 主角想起」劇情。"""
    return _render(dev_play_sequence(state, "evidence"))


def on_dev_play_finale(state: dict[str, Any]) -> tuple[Any, ...]:
    """【測試用】直接播放「簡若晴揭露 → 結局 A」劇情。"""
    return _render(dev_play_sequence(state, "finale"))


# ───────────────────────── 建立畫面 ─────────────────────────
def build_app() -> gr.Blocks:
    initial = create_initial_state()

    with gr.Blocks(title="《你還記得我嗎？》") as demo:
        game_state = gr.State(create_initial_state)
        gr.HTML(f"<style>{CSS}</style>", elem_classes=["hidden-style-block"])

        # ── 開始畫面 ──
        with gr.Group(visible=True, elem_classes=["reading-page", "game-title-flicker"]) as start_screen:
            gr.Markdown(
                "# 《你還記得我嗎？》\n\n"
                "颱風夜裡，你收到一封署名為「簡以安」的信，回到即將拆除的舊校舍。\n\n"
                "在六個地點收集線索，向六位角色追問，找出二十年前真正發生的事。"
            )
            start_btn = gr.Button("開始調查", variant="primary", size="lg",
                                  elem_classes=["continue-wide"], elem_id="btn-start")

        # ── 開場畫面：開場信與開場事件 ──
        with gr.Group(visible=False, elem_classes=["reading-page"]) as opening_screen:
            gr.Markdown(_format_opening(), elem_classes=["scene-box"])
            enter_school_btn = gr.Button("進入舊校舍", variant="primary", size="lg",
                                         elem_classes=["continue-wide"], elem_id="btn-enter-school")

        # ── 調查畫面 ──
        with gr.Group(visible=False) as game_screen:
            with gr.Row(elem_classes=["top-bar"]):
                gr.Markdown("## 《你還記得我嗎？》｜舊校舍調查", elem_classes=["game-title-flicker"])
                reset_btn = gr.Button("重新開始遊戲", variant="secondary", size="sm", elem_id="btn-reset")

            finale_btn = gr.Button("走進廣播室，面對簡若晴", variant="primary", size="lg",
                                   visible=False, elem_id="btn-finale")

            with gr.Row(elem_classes=["main-row"]):
                # 左側大區塊（約 65%）：舞台（場景描述、對話區、問題按鈕）
                with gr.Column(scale=13, min_width=320, elem_classes=["stage-col"]):
                    chat_display = gr.Chatbot(
                        value=[],
                        label="對話紀錄",
                        height="30vh",
                        autoscroll=True,
                        placeholder="（請先在右側「角色」分頁選擇一位角色，再選擇要問的問題。）",
                        buttons=[],
                    )
                    with gr.Column(elem_classes=["q-area"]):
                        gr.Markdown("### 選擇要問的問題")
                        question_buttons = [
                            gr.Button("問題", visible=False, size="sm", elem_classes=["q-btn"], elem_id=f"btn-q-{i}")
                            for i in range(QUESTION_SLOTS)
                        ]
                        with gr.Group(visible=False, elem_classes=["ask-section"]) as ask_group:
                            gr.Markdown("### 自由詢問")
                            ask_box = gr.Textbox(
                                label="直接問他（最多 100 字）", lines=2, max_lines=3,
                                placeholder="例：那天晚上你真的什麼都沒看到嗎？",
                                elem_id="ask-box")
                            ask_btn = gr.Button("送出", variant="primary", size="sm", elem_id="btn-ask")
                            ask_notice_display = gr.Markdown("")


                # 右側窄欄（約 35%）：分頁側欄（地點、角色、線索、證據）
                _Tabs = getattr(gr, "Tabs", None)
                _Tab = getattr(gr, "Tab", None)
                with gr.Column(scale=7, min_width=280, elem_classes=["sidebar-col"]):
                    with (_Tabs() if _Tabs else gr.Group()):
                        with (_Tab("地點") if _Tab else gr.Group()):
                            gr.Markdown("### 選擇探索地點")
                            location_buttons = []
                            for row_start in range(0, len(LOCATION_NAMES), 3):
                                with gr.Row():
                                    for i in range(row_start, min(row_start + 3, len(LOCATION_NAMES))):
                                        location_buttons.append(gr.Button(
                                            LOCATION_NAMES[i], variant="secondary", size="sm",
                                            elem_classes=["loc-btn"], elem_id=f"btn-loc-{i}"))
                            laptop_btn = gr.Button(LAPTOP_LABEL, variant="primary", size="sm",
                                                   visible=False, elem_id="btn-laptop")
                            with gr.Group(elem_classes=["scene-card"]):
                                location_display = gr.Markdown(_format_location_section(initial))
                            clue_notice_display = gr.Markdown(initial["last_location_message"], elem_classes=["notice-card"])

                        with (_Tab("角色") if _Tab else gr.Group()):
                            gr.Markdown("### 選擇對話角色")
                            unlock_hint_display = gr.Markdown(_format_unlock_hint(initial), elem_classes=["hint-card"])
                            character_buttons = []
                            for row_start in range(0, len(CHARACTER_IDS), 2):
                                with gr.Row():
                                    for i in range(row_start, min(row_start + 2, len(CHARACTER_IDS))):
                                        character_buttons.append(gr.Button(
                                            f"{get_character_name(CHARACTER_IDS[i])}｜階段 1/3 ●",
                                            variant="secondary", size="sm",
                                            elem_classes=["char-btn"], elem_id=f"btn-char-{i}"))

                        with (_Tab("線索") if _Tab else gr.Group()):
                            with gr.Accordion(label=_format_clues_accordion_label(initial), open=False) as clues_accordion:
                                clues_log_display = gr.Markdown(_format_clues_body(initial))

                        with (_Tab("證據") if _Tab else gr.Group()):
                            gr.Markdown("### 整理證據")
                            evidence_header = gr.Markdown(_format_evidence_header(initial))
                            with gr.Row():
                                theme_buttons = [
                                    gr.Button(t["name"], variant="secondary", size="sm",
                                              visible=not t["requires_themes"],
                                              elem_classes=["theme-btn"], elem_id=f"btn-theme-{i}")
                                    for i, t in enumerate(THEMES)
                                ]
                            gr.Markdown("依線索所在地點分組，勾選屬於這個主題的所有證據。")
                            evidence_check_groups = [
                                gr.CheckboxGroup(
                                    choices=[], value=[], label=name, visible=False,
                                    elem_classes=["ev-loc", f"ev-loc-{i}"],
                                )
                                for i, name in enumerate(LOCATION_NAMES)
                            ]
                            evidence_submit = gr.Button("確認這組證據", variant="primary", size="sm",
                                                        visible=False, elem_id="btn-submit-evidence")
                            evidence_feedback = gr.Markdown("")

            with gr.Accordion("評論員檢查紀錄（AI 回答顯示前的檢查過程）", open=False,
                              visible=False, elem_classes=["ai-log"]) as ai_log_accordion:
                ai_log_display = gr.Markdown(_format_ai_log(initial))

            with gr.Accordion("開發測試工具", open=False, elem_classes=["dev-tools"],
                              visible=os.environ.get("GAME_DEV") == "1"):
                gr.Markdown("這些按鈕用來快速檢查畫面，不屬於遊戲內容。")
                with gr.Row():
                    dev_reveal_btn = gr.Button("【測試用】主角反轉視為已完成", variant="secondary", size="sm",
                                               elem_id="btn-dev-reveal")
                    dev_evidence_btn = gr.Button("【測試用】直接播放「周予謙坦白 → 主角想起」", variant="secondary",
                                                 size="sm", elem_id="btn-dev-evidence")
                    dev_finale_btn = gr.Button("【測試用】直接播放「簡若晴揭露 → 結局 A」", variant="secondary",
                                               size="sm", elem_id="btn-dev-finale")

        # ── 劇情播放畫面 ──
        with gr.Group(visible=False, elem_classes=["reading-page"]) as scene_screen:
            scene_title = gr.Markdown("", elem_classes=["scene-box"])
            scene_text = gr.Markdown("", elem_classes=["scene-box", "scene-scroll-box"])
            continue_btn = gr.Button("繼續", variant="primary", size="lg",
                                     elem_classes=["continue-wide"], elem_id="btn-continue")

        # ── 結束畫面 ──
        with gr.Group(visible=False, elem_classes=["reading-page"]) as end_screen:
            gr.Markdown("## 故事結束\n\n謝謝你玩到最後。", elem_classes=["scene-box"])
            restart_end_btn = gr.Button("重新開始", variant="primary", size="lg",
                                        elem_classes=["continue-wide"], elem_id="btn-restart-end")

        game_outputs = [
            game_state,
            start_screen, opening_screen, game_screen, scene_screen, end_screen,
            scene_title, scene_text, continue_btn,
            location_display, clue_notice_display, laptop_btn, unlock_hint_display, chat_display,
            clues_accordion, clues_log_display,
            *character_buttons,
            *question_buttons,
            *location_buttons,
            *theme_buttons,
            evidence_header, *evidence_check_groups, evidence_submit, evidence_feedback,
            finale_btn,
            ask_group, ask_box, ask_notice_display, ai_log_accordion, ai_log_display,
        ]
        assert len(game_outputs) == len(OUTPUT_NAMES), "畫面元件數量與 OUTPUT_NAMES 不一致"

        start_btn.click(fn=on_start_game, inputs=[], outputs=game_outputs)
        enter_school_btn.click(fn=on_enter_school, inputs=[game_state], outputs=game_outputs)
        reset_btn.click(fn=on_reset_game, inputs=[], outputs=game_outputs)
        restart_end_btn.click(fn=on_reset_game, inputs=[], outputs=game_outputs)

        for loc_btn, loc_name in zip(location_buttons, LOCATION_NAMES):
            def make_loc_handler(name: str):
                def _handler(state: dict[str, Any]) -> tuple[Any, ...]:
                    return on_enter_location(state, name)
                return _handler
            loc_btn.click(fn=make_loc_handler(loc_name), inputs=[game_state], outputs=game_outputs)

        laptop_btn.click(fn=on_use_laptop, inputs=[game_state], outputs=game_outputs)

        for char_btn, cid in zip(character_buttons, CHARACTER_IDS):
            def make_char_handler(character_id: str):
                def _handler(state: dict[str, Any]) -> tuple[Any, ...]:
                    return on_select_character(state, character_id)
                return _handler
            char_btn.click(fn=make_char_handler(cid), inputs=[game_state], outputs=game_outputs)

        for slot, q_btn in enumerate(question_buttons):
            def make_q_handler(slot_index: int):
                def _handler(state: dict[str, Any]) -> tuple[Any, ...]:
                    return on_ask_question(state, slot_index)
                return _handler
            q_btn.click(fn=make_q_handler(slot), inputs=[game_state], outputs=game_outputs)

        for slot, t_btn in enumerate(theme_buttons):
            def make_theme_handler(slot_index: int):
                def _handler(state: dict[str, Any]) -> tuple[Any, ...]:
                    return on_select_theme(state, slot_index)
                return _handler
            t_btn.click(fn=make_theme_handler(slot), inputs=[game_state], outputs=game_outputs)

        ask_btn.click(fn=on_free_ask, inputs=[game_state, ask_box], outputs=game_outputs)
        ask_box.submit(fn=on_free_ask, inputs=[game_state, ask_box], outputs=game_outputs)
        evidence_submit.click(fn=on_submit_evidence, inputs=[game_state, *evidence_check_groups], outputs=game_outputs)
        continue_btn.click(fn=on_continue, inputs=[game_state], outputs=game_outputs)
        finale_btn.click(fn=on_finale, inputs=[game_state], outputs=game_outputs)
        dev_reveal_btn.click(fn=on_dev_set_reveal, inputs=[game_state], outputs=game_outputs)
        dev_evidence_btn.click(fn=on_dev_play_evidence, inputs=[game_state], outputs=game_outputs)
        dev_finale_btn.click(fn=on_dev_play_finale, inputs=[game_state], outputs=game_outputs)

    return demo


if __name__ == "__main__":
    app = build_app()
    app.launch()
