"""階段 3 自動測試：開場、證據整理、反轉劇情、終章與結局 A。

執行：python3 -m unittest tests.test_phase3 -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import game_logic as g  # noqa: E402

TOOL, CORR, RADIO, CLASS, LOCKER, OFFICE = (
    "校工工具間", "舊校舍走廊", "廣播室", "三年二班教室", "教室外置物櫃", "教務處",
)
SPOILER_WORDS = ("姊姊", "妹妹", "姊妹")


def explore_and_ask(state, rounds=30, skip=()):
    """像玩家一樣：到處走、把能問的都問，直到沒有新進展。skip 是不要問的角色。"""
    for _ in range(rounds):
        snap = (len(state["collected_clues"]), tuple(state["character_stages"].values()),
                sum(len(v) for v in state["asked_questions"].values()))
        for place in g.get_location_names():
            state = g.enter_location(state, place)
            if place == RADIO:
                state = g.use_laptop(state)
        for cid in g.CHARACTER_ORDER:
            if cid in skip:
                continue
            for q in g.get_available_questions(state, cid):
                state = g.answer_question(state, cid, q["id"])
        snap2 = (len(state["collected_clues"]), tuple(state["character_stages"].values()),
                 sum(len(v) for v in state["asked_questions"].values()))
        if snap == snap2:
            break
    return state


def submit_all_correct(state, theme_id):
    theme = g.THEMES_BY_ID[theme_id]
    return g.submit_evidence(state, theme_id, list(theme["required_clues"]))


def play_scenes_until_done(state, limit=500):
    steps = 0
    while state["active_scene"] is not None and steps < limit:
        state = g.advance_scene(state)
        steps += 1
    return state, steps


class TestOpening(unittest.TestCase):
    def test_initial_screen_and_flow(self):
        s = g.create_initial_state()
        self.assertEqual(s["screen"], "start")
        s2 = g.begin_game(s)
        self.assertEqual(s2["screen"], "opening")
        self.assertEqual(s["screen"], "start")
        s3 = g.start_investigation(s2)
        self.assertEqual(s3["screen"], "explore")

    def test_opening_data(self):
        self.assertEqual(len(g.OPENING["letter"]), 5)
        self.assertEqual(g.OPENING["letter"][-1], "——簡以安")
        self.assertGreaterEqual(len(g.OPENING["event"]), 3)
        blob = "".join(g.OPENING["letter"] + g.OPENING["event"])
        for w in SPOILER_WORDS:
            self.assertNotIn(w, blob)


class TestThemes(unittest.TestCase):
    def test_data_integrity(self):
        self.assertEqual([t["id"] for t in g.THEMES],
                         ["bullying", "school_coverup", "night_of_disappearance", "protagonist_memory"])
        for th in g.THEMES:
            for cid in th["required_clues"] + th["allowed_extra_clues"]:
                self.assertIn(cid, g.CLUES_BY_ID)
            self.assertFalse(set(th["required_clues"]) & set(th["allowed_extra_clues"]))

    def test_memory_theme_hidden_until_first_three_done(self):
        s = g.create_initial_state()
        self.assertEqual([t["id"] for t in g.get_visible_themes(s)],
                         ["bullying", "school_coverup", "night_of_disappearance"])
        s["evidence_done"] = ["bullying", "school_coverup", "night_of_disappearance"]
        self.assertEqual(len(g.get_visible_themes(s)), 4)

    def test_status_needs_testimonies(self):
        s = g.create_initial_state()
        self.assertEqual(g.theme_status(s, "bullying")[0], "available")
        self.assertEqual(g.theme_status(s, "school_coverup")[0], "locked")
        self.assertEqual(g.theme_status(s, "night_of_disappearance")[0], "locked")
        # 不能在證詞不足時過關，就算勾對了線索
        s = explore_and_ask(g.create_initial_state(), skip=("zhou_yuqian",))
        s = submit_all_correct(s, "school_coverup")
        self.assertNotIn("school_coverup", s["evidence_done"])
        self.assertIn("證詞", s["evidence_feedback"])

    def test_choices_only_collected_clues(self):
        s = g.enter_location(g.create_initial_state(), TOOL)
        ids = [cid for _, cid in g.get_evidence_choices(s)]
        self.assertEqual(ids, s["collected_clues"])
        for label, _ in g.get_evidence_choices(s):
            self.assertTrue(label.startswith("["))

    def test_choices_never_show_internal_fields(self):
        s = explore_and_ask(g.create_initial_state())
        for label, _ in g.get_evidence_choices(s):
            self.assertNotIn("CLUE_", label)
            for w in SPOILER_WORDS:
                self.assertNotIn(w, label)


class TestSubmit(unittest.TestCase):
    def setUp(self):
        self.s = explore_and_ask(g.create_initial_state())

    def test_correct_passes(self):
        s = submit_all_correct(self.s, "bullying")
        self.assertIn("bullying", s["evidence_done"])
        self.assertIn("整理完成", s["evidence_feedback"])

    def test_allowed_extras_pass(self):
        th = g.THEMES_BY_ID["bullying"]
        s = g.submit_evidence(self.s, "bullying", th["required_clues"] + th["allowed_extra_clues"])
        self.assertIn("bullying", s["evidence_done"])

    def test_missing_fails(self):
        th = g.THEMES_BY_ID["bullying"]
        s = g.submit_evidence(self.s, "bullying", th["required_clues"][:-1])
        self.assertNotIn("bullying", s["evidence_done"])
        self.assertIn("還缺少 1 項", s["evidence_feedback"])

    def test_wrong_fails(self):
        th = g.THEMES_BY_ID["bullying"]
        s = g.submit_evidence(self.s, "bullying", th["required_clues"] + ["CLUE_DEMOLISH_2026"])
        self.assertNotIn("bullying", s["evidence_done"])
        self.assertIn("沒有關係", s["evidence_feedback"])
        self.assertNotIn("CLUE_", s["evidence_feedback"])

    def test_empty_fails(self):
        s = g.submit_evidence(self.s, "bullying", [])
        self.assertNotIn("bullying", s["evidence_done"])

    def test_repeat_after_done(self):
        s = submit_all_correct(self.s, "bullying")
        s = submit_all_correct(s, "bullying")
        self.assertEqual(s["evidence_done"].count("bullying"), 1)
        self.assertIn("已經整理完成", s["evidence_feedback"])

    def test_memory_theme_locked_until_others_done(self):
        s = submit_all_correct(self.s, "protagonist_memory")
        self.assertNotIn("protagonist_memory", s["evidence_done"])

    def test_unknown_theme(self):
        with self.assertRaises(ValueError):
            g.submit_evidence(self.s, "nope", [])
        with self.assertRaises(ValueError):
            g.select_evidence_theme(self.s, "nope")

    def test_does_not_mutate_input(self):
        before = list(self.s["evidence_done"])
        g.submit_evidence(self.s, "bullying", g.THEMES_BY_ID["bullying"]["required_clues"])
        self.assertEqual(self.s["evidence_done"], before)

    def test_required_clues_always_obtainable(self):
        """每個主題的關鍵線索，在完整探索後都拿得到（不會卡關）。"""
        collected = set(self.s["collected_clues"])
        for th in g.THEMES:
            self.assertTrue(set(th["required_clues"]).issubset(collected), th["id"])


class TestFullStory(unittest.TestCase):
    def test_from_evidence_to_ending(self):
        s = explore_and_ask(g.create_initial_state())
        s = g.begin_game(s)
        s = g.start_investigation(s)
        for th_id in ("bullying", "school_coverup", "night_of_disappearance"):
            s = submit_all_correct(s, th_id)
            self.assertIn(th_id, s["evidence_done"])
            self.assertEqual(s["screen"], "explore")
        self.assertFalse(s["final_evidence_completed"])
        s = submit_all_correct(s, "protagonist_memory")
        self.assertTrue(s["final_evidence_completed"])
        self.assertEqual(s["screen"], "scene")
        self.assertEqual(s["active_scene"]["sequence"], "evidence")
        self.assertFalse(s["protagonist_reveal_completed"])

        # 播放反轉劇情
        expected = sum(len(g.SCENES[i]["beats"]) for i in g.SEQUENCES["evidence"])
        s, steps = play_scenes_until_done(s)
        # 每一句按一次繼續，加上每一幕結束再按一次（最後一幕結束也算一次）
        self.assertEqual(steps, expected)
        self.assertEqual(s["screen"], "explore")
        self.assertTrue(s["protagonist_reveal_completed"])
        self.assertEqual(s["completed_scenes"], g.SEQUENCES["evidence"])
        # 簡若晴階段 3 解鎖，而且有她反轉後的專屬台詞
        self.assertEqual(s["character_stages"]["jian_ruoqing"], 3)
        special = [h for h in s["chat_histories"]["jian_ruoqing"] if h["question"] is None]
        self.assertEqual(len(special), 1)
        self.assertIn("你竟然真的不記得自己做過什麼", special[0]["answer"])
        self.assertEqual(special[0]["stage"], 3)
        self.assertFalse(g.finale_ready(s))  # 階段 3 的三題還沒問完

        # 問完簡若晴階段 3 → 終章可以開始
        s = explore_and_ask(s)
        self.assertTrue(s["ending_completed"] is False)
        self.assertTrue(g.finale_ready(s))
        s = g.start_finale(s)
        self.assertEqual(s["screen"], "scene")
        self.assertEqual(s["active_scene"]["sequence"], "finale")
        s, _ = play_scenes_until_done(s)
        self.assertEqual(s["screen"], "end")
        self.assertTrue(s["ending_completed"])
        self.assertTrue(s["ruoqing_reveal_completed"])
        self.assertEqual(s["completed_scenes"][-4:], g.SEQUENCES["finale"])
        self.assertIsNone(s["active_scene"])

    def test_finale_not_startable_early(self):
        s = explore_and_ask(g.create_initial_state())
        s = g.start_investigation(s)
        before = s["screen"]
        s = g.start_finale(s)
        self.assertEqual(s["screen"], before)
        self.assertIsNone(s["active_scene"])

    def test_jian_line_not_before_reveal(self):
        s = explore_and_ask(g.create_initial_state())
        for h in s["chat_histories"]["jian_ruoqing"]:
            self.assertIsNotNone(h["question"])
            self.assertNotIn("你竟然真的不記得", h["answer"])

    def test_restart_clears_everything(self):
        fresh = g.create_initial_state()
        self.assertEqual(fresh["screen"], "start")
        self.assertEqual(fresh["evidence_done"], [])
        self.assertIsNone(fresh["active_scene"])
        self.assertEqual(fresh["completed_scenes"], [])
        self.assertFalse(fresh["ending_completed"])


class TestSceneView(unittest.TestCase):
    def test_view_progress_and_labels(self):
        s = g.dev_play_sequence(g.create_initial_state(), "evidence")
        view = g.get_scene_view(s)
        self.assertEqual(view["id"], "evidence_intro")
        self.assertEqual(len(view["beats"]), 1)
        self.assertEqual(view["button_label"], "繼續")
        n = len(g.SCENES["evidence_intro"]["beats"])
        for _ in range(n - 1):
            s = g.advance_scene(s)
        self.assertEqual(g.get_scene_view(s)["button_label"], "下一幕")
        s = g.advance_scene(s)
        self.assertEqual(g.get_scene_view(s)["id"], "zhou_confession")
        self.assertEqual(len(g.get_scene_view(s)["beats"]), 1)

    def test_last_scene_labels(self):
        s = g.dev_play_sequence(g.create_initial_state(), "finale")
        for _ in range(500):
            if s["active_scene"] is None:
                break
            view = g.get_scene_view(s)
            if view["id"] == "ending_a_3" and len(view["beats"]) == len(g.SCENES["ending_a_3"]["beats"]):
                self.assertEqual(view["button_label"], "結束")
            s = g.advance_scene(s)
        self.assertEqual(s["screen"], "end")

    def test_advance_without_scene_is_noop(self):
        s = g.create_initial_state()
        s2 = g.advance_scene(s)
        self.assertIsNone(s2["active_scene"])

    def test_dev_play_rejects_unknown(self):
        with self.assertRaises(ValueError):
            g.dev_play_sequence(g.create_initial_state(), "x")


class TestScenesData(unittest.TestCase):
    def test_beat_types_and_text(self):
        for sc in g.SCENES.values():
            self.assertTrue(sc["beats"])
            for b in sc["beats"]:
                self.assertIn(b["type"], ("narration", "dialogue", "inner", "system", "diary"))
                self.assertTrue(b["text"].strip())
                if b["type"] in ("dialogue", "inner"):
                    self.assertTrue(b["speaker"].strip())

    def test_no_spoilers_in_pre_reveal_scenes(self):
        for sid in ("evidence_intro", "zhou_confession", "protagonist_memory"):
            blob = "".join(b["text"] for b in g.SCENES[sid]["beats"])
            for w in SPOILER_WORDS:
                self.assertNotIn(w, blob, sid)

    def test_diary_is_gender_neutral_and_labelled(self):
        beats = g.SCENES["protagonist_memory"]["beats"]
        diary = [b for b in beats if b["type"] == "diary"]
        self.assertEqual(len(diary), 6)
        self.assertIn("簡以安日記", beats[beats.index(diary[0]) - 1]["text"])
        self.assertTrue(any("照片是那個人拍的" in b["text"] for b in diary))
        # 「其他人」的「他」不算；日記裡不能再有指定性別的「他」
        self.assertFalse(any("他" in b["text"].replace("那個人", "").replace("其他", "") for b in diary))

    def test_unsolved_mysteries_stay_unsolved(self):
        """結局不能解釋四個謎團。"""
        blob = "".join(b["text"] for sid in g.SEQUENCES["finale"] for b in g.SCENES[sid]["beats"])
        for banned in ("簡以安去了", "第三個身影是", "紙袋是", "廣播聲來自"):
            self.assertNotIn(banned, blob)


class TestClueTextHasNoMetaWords(unittest.TestCase):
    def test_no_player_word_in_clue_text(self):
        for c in g.CLUES_DATA:
            self.assertNotIn("玩家", c["text"], c["id"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
