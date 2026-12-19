"""把 docs/ 內的定稿轉成 data/ 內的 JSON（轉換工具，只在需要重新轉出資料時執行）。

用法（在專案根目錄）：
    python3 tools/build_data.py

原則：玩家看到的台詞與線索文字，一律直接取自 docs/ 的定稿，不重新改寫。
解鎖規則（哪條線索解鎖哪位角色、哪條隱藏線索何時出現）寫在本檔最上方的
UNLOCK / AUTO_RULES / ACTION_RULES，方便對照文件檢查。
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
DATA = ROOT / "data"

# ───────────────────────── 角色基本資料 ─────────────────────────
# home_location：文件中有明確寫「玩家在某地點可以對某角色說話」的才填；
# 周予謙、許佳芸文件沒有指定，所以留空（None）。目前不限制只能在該地點對話。
CHARACTERS = {
    "lao_chen": {"name": "老陳", "role": "學校校工", "home_location": "校工工具間"},
    "lin_yawen": {"name": "林雅雯", "role": "教務主任", "home_location": "教務處"},
    "zhou_yuqian": {"name": "周予謙", "role": "舊校舍展覽策展人", "home_location": None},
    "xu_jiayun": {"name": "許佳芸", "role": "當年同班同學", "home_location": None},
    "xu_chenghao": {"name": "許承皓", "role": "廣播社社長", "home_location": "廣播室"},
    "jian_ruoqing": {"name": "簡若晴", "role": "廣播社學妹", "home_location": "廣播室"},
}

# ───────────────────────── 角色升階條件 ─────────────────────────
# clues：這些線索都要取得
# any_of_clues：這些線索至少取得一條
# completed_stages：[角色, 階段]，該角色那個階段的 3 題都已問過
# flags：遊戲狀態中的旗標必須為 True
# 另外通用規則（程式內建）：階段 2 → 3 時，必須已問完同一角色階段 2 的全部問題。
UNLOCK = {
    "lao_chen": {
        2: {"clues": ["CLUE_KEY_LOG_2026", "CLUE_FOOTPRINT_2026"]},
        3: {"clues": ["CLUE_TAPE_01_2006", "CLUE_PATROL_2006"]},
    },
    "lin_yawen": {
        2: {"clues": ["CLUE_COUNSELING_2006", "CLUE_BULLY_PHOTO_COPY_2006"]},
        3: {"clues": ["CLUE_SCHEDULE_2006"],
            "any_of_clues": ["CLUE_DIARY_2_2006", "CLUE_RADIO_BACKUP_2006"]},
    },
    "zhou_yuqian": {
        2: {"clues": ["CLUE_YEARBOOK_MISSING_2006", "CLUE_BULLY_PHOTO_2006"],
            "completed_stages": [["lin_yawen", 2]]},
        3: {"clues": ["CLUE_MSN_IDENTITY_2006", "CLUE_SD_CARD_2006", "CLUE_DIARY_3_2006"]},
    },
    "xu_jiayun": {
        2: {"clues": ["CLUE_DIARY_1_2006", "CLUE_BULLY_PHOTO_2006"]},
        3: {"clues": ["CLUE_GATE_PHOTO_2006", "CLUE_PATROL_2006"]},
    },
    "xu_chenghao": {
        2: {"clues": ["CLUE_RADIO_PLAN_2026", "CLUE_RADIO_ANOMALY_2026"]},
        3: {"clues": ["CLUE_NOTES_RUOQING_2026", "CLUE_LETTER_LIST_2026"]},
    },
    "jian_ruoqing": {
        2: {"clues": ["CLUE_BAG_2026", "CLUE_RADIO_BACKUP_2006"]},
        3: {"clues": ["CLUE_LETTER_LIST_2026"],
            "completed_stages": [["xu_chenghao", 3]],
            "flags": ["protagonist_reveal_completed"]},
    },
}

# ───────────────────────── 線索取得規則 ─────────────────────────
# 沒有列在下面兩張表的線索，一律是「進入該地點就取得」。
# AUTO_RULES：條件一達成就自動解鎖並放進調查紀錄（玩家不用再回去按一次）
AUTO_RULES = {
    "CLUE_REPORTER_MAIL_2006": {"clues": ["CLUE_RADIO_BACKUP_2006"]},
    "CLUE_CLASS_ROSTER_2006": {"completed_stages": [["zhou_yuqian", 2]]},
    "CLUE_MSN_IDENTITY_2006": {"clues": ["CLUE_CLASS_ROSTER_2006"],
                               "completed_stages": [["zhou_yuqian", 2]]},
    "CLUE_DIARY_1_2006": {"clues": ["CLUE_BAG_2026"]},
    "CLUE_DIARY_2_2006": {"clues": ["CLUE_BAG_2026", "CLUE_COUNSELING_2006"]},
    "CLUE_DIARY_3_2006": {"clues": ["CLUE_BAG_2026", "CLUE_SD_CARD_2006"],
                          "completed_stages": [["zhou_yuqian", 2]]},
    "CLUE_CHEN_NOTE_2006": {"completed_stages": [["lao_chen", 2]]},
    "CLUE_HIDDEN_NOTE_2006": {"completed_stages": [["lin_yawen", 2]]},
}
# ACTION_RULES：要按特定按鈕才會取得
ACTION_RULES = {
    "CLUE_RADIO_BACKUP_2006": {"action": "use_laptop", "location": "廣播室"},
}
# 文件中標為「隱藏線索」的（顯示時給「新發現」提示）
HIDDEN = {
    "CLUE_REPORTER_MAIL_2006", "CLUE_CLASS_ROSTER_2006", "CLUE_MSN_IDENTITY_2006",
    "CLUE_DIARY_2_2006", "CLUE_DIARY_3_2006", "CLUE_CHEN_NOTE_2006", "CLUE_HIDDEN_NOTE_2006",
}
# 顯示給玩家看的年份覆寫：舊資料袋實際是 2026 年才被放進去，但不能讓玩家一看就知道
DISPLAY_YEAR_OVERRIDE = {"CLUE_BAG_2026": "不明"}

# ───────────────────────── 玩家看到的文字覆寫 ─────────────────────────
# 這兩條線索在 docs/clues.md 的「玩家看到的文字」裡混進了設計備註（出現「玩家」二字，
# 像在對玩家說話，會破壞沉浸感）。這裡改成劇情內的說法；docs 更新後可以刪除這個覆寫。
TEXT_OVERRIDE = {
    "CLUE_LETTER_LIST_2026": "一份列出數人姓名的名單，旁邊附著郵寄收據。收據上的寄件人欄位已塗黑，或只留下郵局戳記，看不出是誰寄的。",
    "CLUE_DEMOLISH_2026": "貼在走廊牆上的公告，說明舊校舍將在近期拆除。看來能調查的時間不多了。",
}

# ───────────────────────── 階段標題（顯示用）覆寫 ─────────────────────────
# 目的：階段標題會顯示在畫面上，不能提早透露還沒揭露的事。
TITLE_OVERRIDE = {
    ("jian_ruoqing", 2): "階段二｜整理舊資料",
    ("xu_chenghao", 3): "階段三｜寄信名單",
    ("zhou_yuqian", 3): "階段三｜翻出舊事",
}

LOCATION_ORDER = ["校工工具間", "舊校舍走廊", "廣播室", "三年二班教室", "教室外置物櫃", "教務處"]
LOCATION_FILES = {
    "校工工具間": "toolroom.md", "舊校舍走廊": "corridor.md", "廣播室": "broadcast_room.md",
    "三年二班教室": "classroom.md", "教室外置物櫃": "locker.md", "教務處": "office.md",
}
NPC_HINT = {
    "校工工具間": "老陳就在工具間附近，你可以對他說話。",
    "廣播室": "許承皓和簡若晴都在廣播室，你可以對他們說話。",
    "教務處": "林雅雯就在教務處，你可以對她說話。",
}
LAPTOP_ACTION = {"label": "查看展覽用筆記型電腦", "clue": "CLUE_RADIO_BACKUP_2006"}


# ───────────────────────── 線索 ─────────────────────────
ROW_RE = re.compile(r"^\|\s*\*\*(.+?)\*\*\s*\|\s*(.*?)\s*\|\s*$")


def parse_clues(classroom_md: str):
    text = (DOCS / "clues.md").read_text(encoding="utf-8").splitlines()
    clues, i = [], 0
    while i < len(text):
        m = ROW_RE.match(text[i])
        if m and m.group(1) == "id":
            rows = {}
            while i < len(text) and text[i].startswith("|"):
                rm = ROW_RE.match(text[i])
                if rm:
                    rows[rm.group(1)] = rm.group(2)
                i += 1
            clues.append(rows)
            continue
        i += 1

    notice = None
    nm = re.search(r"\*\*取得後提示：\*\*\s*\n\s*>\s*(.+)", classroom_md)
    if nm:
        notice = nm.group(1).strip()

    out = []
    for rows in clues:
        cid = rows["id"].strip("`")
        year_raw = rows["year"]
        ym = re.match(r"(\d{4})", year_raw)
        year = int(ym.group(1)) if ym else "不明"
        location = re.sub(r"[（(].*$", "", rows["地點"]).strip()
        if cid in ACTION_RULES:
            acquire = {"type": "action", **ACTION_RULES[cid]}
        elif cid in AUTO_RULES:
            acquire = {"type": "auto", **AUTO_RULES[cid]}
        else:
            acquire = {"type": "enter_location"}
        clue = {
            "id": cid,
            "name": rows["名稱"],
            "year": year,
            "display_year": DISPLAY_YEAR_OVERRIDE.get(cid, year),
            "location": location,
            "text": TEXT_OVERRIDE.get(cid, rows["玩家看到的文字"]),
            "hidden": cid in HIDDEN,
            "acquire": acquire,
        }
        if cid == "CLUE_CLASS_ROSTER_2006" and notice:
            clue["unlock_notice"] = notice
        out.append(clue)
    return out


# ───────────────────────── 地點 ─────────────────────────
def parse_location(name: str, filename: str):
    md = (DOCS / "locations" / filename).read_text(encoding="utf-8")
    dm = re.search(r"## 場景描述\s*\n\s*\n(.+?)\n\s*\n", md, flags=re.S)
    description = dm.group(1).strip()
    entry_note = None
    em = re.search(r"筆記型電腦的備用電源說明：「(.*?)」", md)
    if em:
        entry_note = em.group(1).strip()
    loc = {"name": name, "description": description, "npc_hint": NPC_HINT.get(name), "entry_note": entry_note}
    if name == "廣播室":
        loc["actions"] = [{"id": "use_laptop", **LAPTOP_ACTION}]
    else:
        loc["actions"] = []
    return loc


# ───────────────────────── 角色 ─────────────────────────
STAGE_TITLE_RE = re.compile(r"^###\s*階段([一二三])[｜|](.*)$")
Q_RE = re.compile(r"^\*\*(?:問題|Q)\s*(\d+)[：:]\s*(.*?)\*\*\s*$")
NUM = {"一": 1, "二": 2, "三": 3}


def parse_character_dialogue(md_path: Path):
    lines = md_path.read_text(encoding="utf-8").splitlines()
    stages, cur, i = {}, None, 0
    while i < len(lines):
        line = lines[i].strip()
        m = STAGE_TITLE_RE.match(line)
        if m:
            cur = NUM[m.group(1)]
            stages[cur] = {"title": f"階段{m.group(1)}｜{m.group(2).strip()}", "questions": []}
            i += 1
            continue
        qm = Q_RE.match(line)
        if qm and cur:
            qid, qtext = int(qm.group(1)), qm.group(2).strip()
            i += 1
            paras, buf = [], []
            while i < len(lines):
                nxt = lines[i].strip()
                if (Q_RE.match(nxt) or nxt.startswith("###") or nxt.startswith("## ")
                        or nxt == "---" or nxt.startswith(">") or nxt.startswith("**設計備註")):
                    break
                if nxt == "":
                    if buf:
                        paras.append(" ".join(buf)); buf = []
                else:
                    buf.append(nxt)
                i += 1
            if buf:
                paras.append(" ".join(buf))
            stages[cur]["questions"].append(
                {"id": qid, "stage": cur, "question": qtext, "answer": "\n\n".join(paras)})
            continue
        i += 1
    return stages


def parse_extra_quotes(md_path: Path, heading_keyword: str):
    """取出某個 ### 標題底下，以「 開頭的台詞段落。"""
    lines = md_path.read_text(encoding="utf-8").splitlines()
    for idx, line in enumerate(lines):
        if line.startswith("###") and heading_keyword in line:
            quotes, j = [], idx + 1
            while j < len(lines) and not lines[j].startswith("---") and not lines[j].startswith("## "):
                if lines[j].strip().startswith("「"):
                    quotes.append(lines[j].strip())
                j += 1
            return quotes
    return []


EXTRAS = {
    # 這些台詞是階段 3 才會用到的特殊台詞，先原文存起來，本階段（2a）不顯示
    "zhou_yuqian": {"disappearance_night": "第三階段補充"},
    "jian_ruoqing": {"after_protagonist_reveal": "主角反轉完成後的專屬台詞",
                     "final_broadcast_reply": "最後廣播聲的回應"},
    "xu_chenghao": {"after_ruoqing_reveal": "簡若晴揭露後的補充台詞"},
}


def build_character(cid: str):
    md_path = DOCS / "characters" / f"{cid}.md"
    stages = parse_character_dialogue(md_path)
    out = {"id": cid, **CHARACTERS[cid], "stages": {}}
    for sn in (1, 2, 3):
        st = stages[sn]
        title = TITLE_OVERRIDE.get((cid, sn), st["title"])
        stage_out = {"title": title, "unlock": UNLOCK[cid].get(sn, {}), "questions": st["questions"]}
        if title != st["title"]:
            stage_out["doc_title"] = st["title"]
        out["stages"][str(sn)] = stage_out
    extras = {}
    for key, kw in EXTRAS.get(cid, {}).items():
        quotes = parse_extra_quotes(md_path, kw)
        if quotes:
            extras[key] = quotes
    if extras:
        out["extras"] = extras
    return out


# ───────────────────────── AI 自由質問設定（目前只有老陳）─────────────────────────
# keywords：硬性檢查用的詞。某一層資訊還沒解鎖時，AI 的回答裡不能出現該層的這些詞（防劇透第一道防線）。
# fallback_answers：評論員重寫後仍不合格時，顯示的「安全回答」。不含任何劇情資訊，只用老陳的說話習慣帶過。
AI_CONFIG = {
    "lao_chen": {
        "layer_keywords": {
            "2": ["借用單", "借用人", "展覽整理", "戴著帽子", "穿著雨衣", "雨衣"],
            "3": ["錄音帶", "求救", "喊人", "幫忙保管", "吵架", "爭吵", "沒有進去", "我該進去", "我沒有進去", "害怕惹上麻煩"],
        },
        "global_forbidden_words": ["第三個身影", "第三個人", "語言模型", "人工智慧", "AI", "遊戲角色"],
        # 文件裡有些條列是「設計備註」口吻，會把未解鎖的事（錄音帶、求救聲）寫進較早的層，
        # 直接放進提示詞等於洩漏。這裡把它們改寫成不含劇情的安全版本（空字串＝整條不放進提示詞）。
        "rewrites": {
            "1": {
                "不會主動提起二十年前曾聽見求救聲": "對於二十年前的事，你不願多談，也不會主動提起。",
                "覺得玩家一行人": "他對學生不太有耐心，覺得這群人一直在舊校舍走動很麻煩。",
            },
            "2": {
                "被問到二十年前簡以安失蹤當晚是否在校時": "被問到二十年前簡以安失蹤當晚的事，你會明顯心虛、停頓，用不耐煩的語氣帶過，不多說。",
                "老陳第二階段的反應是引導玩家": "",
            },
            "3": {},
        },
        "fallback_answers": {
            "2": [
                "（他把頭別開，手上的動作停了一下。）\n\n「嘖，問那麼多幹嘛？我不知道，也不關我的事。少囉嗦。」",
                "（他哼了一聲，繼續擦著工具。）\n\n「你們這些學生閒著沒事就愛亂問。我該說的都說了，別擋路。」",
            ],
            "3": [
                "（他沉默了一會兒，沒有看你。）\n\n「……我知道的，都已經說了。別再問了。」",
                "（他嘆了口氣。）\n\n「該說的我都說了。你們這些學生，就讓我安靜一下吧。」",
            ],
        },
    },
}


def _bullets(md: str, start_heading: str, end_pattern: str) -> list[str]:
    """取出某個標題之後、下一個標題之前的條列項目（- 或 1. 開頭）。"""
    m = re.search(re.escape(start_heading) + r"[^\n]*\n(.*?)(?=\n" + end_pattern + r")", md, flags=re.S)
    if not m:
        raise ValueError(f"找不到區段：{start_heading}")
    items = []
    for line in m.group(1).splitlines():
        line = line.strip()
        mm = re.match(r"^(?:-|\d+\.)\s+(.*)$", line)
        if mm:
            items.append(mm.group(1).replace("**", "").strip())
    return items


def _apply_rewrites(layer_no: str, bullets: list[str], rewrites: dict) -> list[str]:
    out = []
    for b in bullets:
        for needle, replacement in rewrites.get(layer_no, {}).items():
            if needle in b:
                if replacement:
                    out.append(replacement)
                break
        else:
            out.append(b)
    return out


def build_ai_config(cid: str):
    md = (DOCS / "characters" / f"{cid}.md").read_text(encoding="utf-8") + "\n## END\n"
    cfg = AI_CONFIG[cid]
    original = {
        "1": _bullets(md, "### 第 1 層", "### "),
        "2": _bullets(md, "### 第 2 層", "### "),
        "3": _bullets(md, "### 第 3 層", "## "),
    }
    safe = {n: _apply_rewrites(n, original[n], cfg["rewrites"]) for n in original}

    # 隔離檢查：較早的層，不能出現較晚解鎖的用語；提示詞也不能出現「玩家」這種對遊戲外說話的字眼
    for n in ("1", "2"):
        text = "".join("".join(safe[str(k)]) for k in range(1, int(n) + 1))
        for later, words in cfg["layer_keywords"].items():
            if int(later) > int(n):
                for w in words:
                    assert w not in text, f"隔離失敗：第 {n} 層以前的提示詞含有第 {later} 層的用語「{w}」"
    assert "玩家" not in "".join("".join(v) for v in safe.values()), "提示詞含有「玩家」"
    return {
        "id": cid,
        "name": CHARACTERS[cid]["name"],
        "role": CHARACTERS[cid]["role"],
        "speech_habits": _bullets(md, "## 2. 固定說話習慣", "## "),
        "base_rules": _bullets(md, "## 3. 給 AI 的基本規則", "## "),
        "layers": safe,                    # 放進角色提示詞的安全版本
        "layers_original": original,       # 文件原文；只給「評論員」比對用，絕不放進角色提示詞
        "never_reveal": _bullets(md, "## 8. 不可洩漏與劇情邊界", "## "),
        "layer_keywords": cfg["layer_keywords"],
        "global_forbidden_words": cfg["global_forbidden_words"],
        "fallback_answers": cfg["fallback_answers"],
    }


def write_json(path: Path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    classroom_md = (DOCS / "locations" / "classroom.md").read_text(encoding="utf-8")
    clues = parse_clues(classroom_md)
    ids = [c["id"] for c in clues]
    assert len(ids) == len(set(ids)), "線索 ID 重複"
    write_json(DATA / "clues.json", clues)

    locations = [parse_location(n, LOCATION_FILES[n]) for n in LOCATION_ORDER]
    write_json(DATA / "locations.json", locations)

    for cid in CHARACTERS:
        write_json(DATA / f"{cid}.json", build_character(cid))
    for cid in AI_CONFIG:
        write_json(DATA / f"ai_{cid}.json", build_ai_config(cid))

    print(f"線索 {len(clues)} 條、地點 {len(locations)} 個、角色 {len(CHARACTERS)} 位，已寫入 data/")


if __name__ == "__main__":
    main()
