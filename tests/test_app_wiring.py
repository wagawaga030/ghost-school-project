"""介面「接線」測試：不需要安裝 gradio，也不用開網頁。

做的事：用一個假的 gradio 把 app.py 建起來，然後模擬玩家一顆一顆按按鈕，檢查：
  1. 每顆按鈕的處理函式，回傳的畫面更新數量，剛好等於它要更新的元件數量（接錯數量是最常見的 bug）
  2. 開場、調查、劇情、結束畫面的切換、按鈕的顯示規則正確
  3. 只靠按按鈕，就能從開場一路玩到結局 A
  4. 畫面上不會出現內部欄位，反轉之前也不會出現「姊姊／妹妹」等劇透字眼

執行：python3 -m unittest tests.test_app_wiring -v
"""
import importlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import fake_gradio  # noqa: E402

_real = sys.modules.get("gradio")
sys.modules["gradio"] = fake_gradio
try:
    sys.modules.pop("app", None)
    app = importlib.import_module("app")
finally:
    if _real is not None:
        sys.modules["gradio"] = _real
    else:
        sys.modules.pop("gradio", None)

import game_logic as g  # noqa: E402

SPOILER_WORDS = ("姊姊", "妹妹", "姊妹")
INTERNAL_WORDS = ("CLUE_", "解鎖對象", "設計備註", "取得條件", "acquire", "display_year")
META_WORDS_OUTSIDE_SCENES = ("玩家",)   # 線索、提示等畫面文字不能對「玩家」說話（劇情原文旁白除外）


def _strings(obj, key=None):
    """取出畫面更新值裡「玩家看得到」的文字。選項的內部代碼（value）不算。"""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k == "__update__":
                continue
            yield from _strings(v, k)
    elif isinstance(obj, (list, tuple)):
        if key == "choices":
            for item in obj:
                yield item[0] if isinstance(item, (list, tuple)) else item
        else:
            for v in obj:
                yield from _strings(v, key)


class Harness:
    """模擬玩家在畫面上按按鈕。"""

    def __init__(self):
        fake_gradio.CLICK_EVENTS.clear()
        app.build_app()
        self.events = {e["button"].kwargs.get("elem_id"): e for e in fake_gradio.CLICK_EVENTS}
        self.state = None
        self.out = {}
        self.text_before_reveal = []
        self.text_all = []
        self.text_nonscene = []     # 不含劇情播放畫面（劇情原文的旁白本來就會寫「玩家」）

    def press(self, elem_id, *extra):
        ev = self.events[elem_id]
        result = ev["fn"](self.state, *extra) if ev["inputs"] else ev["fn"]()
        assert len(result) == len(ev["outputs"]) == len(app.OUTPUT_NAMES), (
            f"{elem_id}：回傳 {len(result)} 個值，要更新 {len(ev['outputs'])} 個元件，"
            f"預期 {len(app.OUTPUT_NAMES)} 個")
        self.out = dict(zip(app.OUTPUT_NAMES, result))
        self.state = self.out["state"]
        texts = [t for name, v in self.out.items() if name != "state" for t in _strings(v)]
        self.text_all.extend(texts)
        self.text_nonscene.extend(
            tt for name, v in self.out.items() if name not in ("state", "scene_title", "scene_text")
            for tt in _strings(v))
        if not self.state["protagonist_reveal_completed"]:
            self.text_before_reveal.extend(texts)
        return self.out

    # 方便讀取
    def visible(self, name):
        return bool(self.out[name].get("visible"))

    def screen(self):
        for name in ("start_screen", "opening_screen", "game_screen", "scene_screen", "end_screen"):
            if self.visible(name):
                return name.replace("_screen", "")
        return None

    def vis_questions(self):
        return [self.out[f"q_{i}"] for i in range(app.QUESTION_SLOTS) if self.out[f"q_{i}"].get("visible")]

    def q_visible(self, i):
        return bool(self.out[f"q_{i}"].get("visible"))

    def start_game(self):
        self.press("btn-start")
        self.press("btn-enter-school")


class TestWiring(unittest.TestCase):
    def setUp(self):
        self.h = Harness()

    def test_button_ids_cover_everything(self):
        expected = {"btn-start", "btn-enter-school", "btn-reset", "btn-restart-end", "btn-laptop", "btn-submit-evidence",
                    "btn-continue", "btn-finale", "btn-ask", "btn-dev-reveal", "btn-dev-evidence", "btn-dev-finale"}
        expected |= {f"btn-loc-{i}" for i in range(6)} | {f"btn-char-{i}" for i in range(6)}
        expected |= {f"btn-q-{i}" for i in range(9)} | {f"btn-theme-{i}" for i in range(4)}
        self.assertEqual(set(self.h.events), expected)

    def test_every_button_returns_correct_count(self):
        self.h.start_game()
        for eid in self.h.events:
            if eid in ("btn-start",):
                continue
            extra = ([], [], [], [], [], []) if eid == "btn-submit-evidence" else (("",) if eid == "btn-ask" else ())
            self.h.press(eid, *extra)  # 內部已檢查數量

    def test_screen_flow(self):
        h = self.h
        h.press("btn-start")
        self.assertEqual(h.screen(), "opening")
        h.press("btn-enter-school")
        self.assertEqual(h.screen(), "game")
        h.press("btn-reset")
        self.assertEqual(h.screen(), "start")
        self.assertEqual(h.state["collected_clues"], [])

    def test_location_highlight_and_laptop(self):
        h = self.h
        h.start_game()
        self.assertFalse(h.visible("laptop_btn"))
        h.press("btn-loc-2")  # 廣播室
        self.assertEqual(h.out["loc_2"]["variant"], "primary")
        self.assertEqual(sum(1 for i in range(6) if h.out[f"loc_{i}"]["variant"] == "primary"), 1)
        self.assertTrue(h.visible("laptop_btn"))
        h.press("btn-laptop")
        self.assertIn("CLUE_RADIO_BACKUP_2006", h.state["collected_clues"])
        h.press("btn-loc-3")
        self.assertFalse(h.visible("laptop_btn"))

    def test_questions_and_characters(self):
        h = self.h
        h.start_game()
        self.assertEqual(len(h.vis_questions()), 0)
        h.press("btn-q-0")  # 沒選角色
        self.assertTrue(all(v == [] for v in h.state["chat_histories"].values()))
        h.press("btn-char-0")
        self.assertEqual(len(h.vis_questions()), 3)
        self.assertEqual([h.q_visible(i) for i in range(9)], [True] * 3 + [False] * 6)
        h.press("btn-q-6")  # 被隱藏的按鈕：不能出錯、不能問
        self.assertEqual(len(h.state["chat_histories"]["lao_chen"]), 0)
        h.press("btn-q-0")
        self.assertIn("已問過", h.vis_questions()[0]["value"])
        h.press("btn-char-1")
        self.assertEqual(h.out["chat"]["value"], [])
        self.assertIn("林雅雯", h.out["chat"]["label"])

    def test_unlock_hint_and_dot(self):
        h = self.h
        h.start_game()
        labels = [h.out[f"char_{i}"]["value"] for i in range(6)]
        self.assertTrue(all("階段 1/3" in l and "●" in l for l in labels))
        h.press("btn-loc-0")
        h.press("btn-loc-1")
        self.assertIn("你覺得老陳還有事沒說，可以追問了。", h.out["unlock_hint"])

    def test_theme_buttons_visibility_and_form(self):
        h = self.h
        h.start_game()
        self.assertEqual([bool(h.out[f"theme_{i}"].get("visible")) for i in range(4)], [True, True, True, False])
        self.assertFalse(h.visible("evidence_submit"))
        h.press("btn-theme-0")
        self.assertTrue(h.visible("evidence_submit"))
        h.press("btn-loc-0")                      # 先有線索，勾選區才會出現
        h.press("btn-theme-0")
        self.assertTrue(h.visible("evidence_checks_0"))
        self.assertEqual(h.out["evidence_checks_0"]["value"], [])
        h.press("btn-theme-1")  # 校方隱瞞：證詞不足，不能整理
        self.assertFalse(h.visible("evidence_submit"))
        self.assertIn("還不能整理", h.out["evidence_header"])

    def test_submit_wrong_keeps_checks_and_right_clears(self):
        h = self.h
        h.start_game()
        for i in range(6):
            h.press(f"btn-loc-{i}")
        h.press("btn-theme-0")
        h.press("btn-submit-evidence", ["CLUE_DEMOLISH_2026"], [], [], [], [], [])
        self.assertIn("再想一想", h.out["evidence_feedback"])
        self.assertNotIn("value", h.out["evidence_checks_0"])  # 答錯：不清掉玩家勾的內容
        theme = g.THEMES_BY_ID["bullying"]
        h.press("btn-submit-evidence", list(theme["required_clues"]), [], [], [], [], [])
        self.assertIn("整理完成", h.out["evidence_feedback"])
        self.assertEqual(h.out["evidence_checks_0"]["value"], [])
        self.assertIn("已完成", h.out["theme_0"]["value"])

    def test_dev_buttons(self):
        h = self.h
        h.start_game()
        h.press("btn-dev-evidence")
        self.assertEqual(h.screen(), "scene")
        self.assertIn("最終提示", h.out["scene_title"])
        h.press("btn-dev-finale")
        self.assertEqual(h.screen(), "scene")
        self.assertIn("簡若晴", h.out["scene_text"] + h.out["scene_title"])


class TestPlayEntireGameThroughUI(unittest.TestCase):
    """只用按鈕，從開場一路玩到結局 A，再重新開始。"""

    def ask_all(self, h):
        for ci in range(6):
            h.press(f"btn-char-{ci}")
            for qi in range(9):
                if h.q_visible(qi):
                    h.press(f"btn-q-{qi}")

    def explore_all(self, h):
        for _ in range(12):
            before = (len(h.state["collected_clues"]), tuple(h.state["character_stages"].values()),
                      sum(len(v) for v in h.state["asked_questions"].values()))
            for li in range(6):
                h.press(f"btn-loc-{li}")
                if h.visible("laptop_btn"):
                    h.press("btn-laptop")
            self.ask_all(h)
            after = (len(h.state["collected_clues"]), tuple(h.state["character_stages"].values()),
                     sum(len(v) for v in h.state["asked_questions"].values()))
            if before == after:
                break

    def test_full_game(self):
        h = Harness()
        h.press("btn-start")
        self.assertEqual(h.screen(), "opening")
        h.press("btn-enter-school")
        self.explore_all(h)
        self.assertEqual(len(h.state["collected_clues"]), 34)

        # 證據整理：前三個主題
        for slot, tid in enumerate(("bullying", "school_coverup", "night_of_disappearance")):
            h.press(f"btn-theme-{slot}")
            h.press("btn-submit-evidence", list(g.THEMES_BY_ID[tid]["required_clues"]), [], [], [], [], [])
            self.assertIn(tid, h.state["evidence_done"], tid)
        # 第四個主題出現
        self.assertTrue(h.out["theme_3"].get("visible"))
        h.press("btn-theme-3")
        self.assertTrue(h.visible("evidence_submit"))
        h.press("btn-submit-evidence", list(g.THEMES_BY_ID["protagonist_memory"]["required_clues"]), [], [], [], [], [])

        # 反轉劇情
        self.assertEqual(h.screen(), "scene")
        guard = 0
        while h.screen() == "scene" and guard < 300:
            h.press("btn-continue")
            guard += 1
        self.assertEqual(h.screen(), "game")
        self.assertTrue(h.state["protagonist_reveal_completed"])
        self.assertEqual(h.state["character_stages"]["jian_ruoqing"], 3)
        # 問完簡若晴階段 3，終章按鈕出現
        self.assertFalse(h.visible("finale_btn"))
        h.press("btn-char-5")
        for qi in range(9):
            if h.q_visible(qi):
                h.press(f"btn-q-{qi}")
        self.assertTrue(h.visible("finale_btn"))
        # 簡若晴對話區有她反轉後的專屬台詞
        self.assertTrue(any("你竟然真的不記得" in m["content"] for m in h.out["chat"]["value"]))

        # 終章與結局
        h.press("btn-finale")
        self.assertEqual(h.screen(), "scene")
        guard = 0
        while h.screen() == "scene" and guard < 300:
            h.press("btn-continue")
            guard += 1
        self.assertEqual(h.screen(), "end")
        self.assertTrue(h.state["ending_completed"])
        # 重新開始
        h.press("btn-restart-end")
        self.assertEqual(h.screen(), "start")
        self.assertEqual(h.state["collected_clues"], [])
        self.assertFalse(h.state["ending_completed"])

        # 畫面文字檢查
        before = "\n".join(h.text_before_reveal)
        for w in SPOILER_WORDS:
            self.assertNotIn(w, before, f"反轉之前就出現劇透字眼：{w}")
        everything = "\n".join(h.text_all)
        for w in INTERNAL_WORDS:
            self.assertNotIn(w, everything, f"畫面出現內部欄位或設計用語：{w}")
        nonscene = "\n".join(h.text_nonscene)
        for w in META_WORDS_OUTSIDE_SCENES:
            self.assertNotIn(w, nonscene, f"線索或提示文字出現設計備註用語：{w}")


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestFreeAskUI(unittest.TestCase):
    """AI 自由質問的介面：輸入框何時出現、送出後對話與評論員紀錄有沒有更新（用假 AI，不連網）。"""

    class _FakeLLM:
        def __call__(self, system, user, **kw):
            if "pass" in system and "JSON" in system:
                return '{"pass": true, "reasons": []}'
            return "（他哼了一聲。）嘖，我只是巡視門窗，別問了。"

    def setUp(self):
        self.h = Harness()
        self.h.start_game()
        self._old = app._get_llm
        app._get_llm = lambda: self._FakeLLM()

    def tearDown(self):
        app._get_llm = self._old

    def _to_stage2(self):
        s = self.h.state
        s["character_stages"]["lao_chen"] = 2

    def test_box_hidden_until_stage2_and_only_for_lao_chen(self):
        self.h.press("btn-char-0")
        cid = self.h.state["current_character"]
        self.assertEqual(cid, "lao_chen")
        self.assertFalse(self.h.visible("ask_group"))
        self._to_stage2()
        self.h.press("btn-char-0")
        self.assertTrue(self.h.visible("ask_group"))
        self.h.press("btn-char-1")
        self.assertFalse(self.h.visible("ask_group"))

    def test_submit_adds_chat_and_log(self):
        self._to_stage2()
        self.h.press("btn-char-0")
        self.assertFalse(self.h.visible("ai_log_accordion"))
        self.h.press("btn-ask", "那天晚上你有看到什麼嗎？")
        msgs = self.h.out["chat"]["value"]
        self.assertIn("自由質問", msgs[-2]["content"])
        self.assertIn("巡視門窗", msgs[-1]["content"])
        self.assertTrue(self.h.visible("ai_log_accordion"))
        self.assertIn("評論員檢查", self.h.out["ai_log_md"])

    def test_no_key_shows_notice_not_crash(self):
        app._get_llm = lambda: None
        self._to_stage2()
        self.h.press("btn-char-0")
        self.h.press("btn-ask", "你好嗎")
        self.assertIn("API key", self.h.out["ask_notice"])
        self.assertEqual(len(self.h.state["ai_log"]), 0)

    def test_empty_question_rejected(self):
        self._to_stage2()
        self.h.press("btn-char-0")
        self.h.press("btn-ask", "   ")
        self.assertTrue(self.h.out["ask_notice"])
        self.assertEqual(len(self.h.state["ai_log"]), 0)
