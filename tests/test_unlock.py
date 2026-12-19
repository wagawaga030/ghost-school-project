"""階段 2a 自動測試：不用開網頁，用程式模擬玩家，檢查所有解鎖規則。

執行方式（在專案根目錄 ghost-school-project 裡輸入）：
    python3 -m unittest tests.test_unlock -v
或：
    python3 tests/test_unlock.py
全部通過會看到最後一行 OK。
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import game_logic as g  # noqa: E402

TOOL, CORR, RADIO, CLASS, LOCKER, OFFICE = (
    "校工工具間", "舊校舍走廊", "廣播室", "三年二班教室", "教室外置物櫃", "教務處",
)


# ───────────── 小工具：讓測試好讀 ─────────────
def visit(state, *places):
    for p in places:
        state = g.enter_location(state, p)
    return state


def laptop(state):
    state = g.enter_location(state, RADIO) if state["current_location"] != RADIO else state
    return g.use_laptop(state)


def ask_stage(state, cid, stage):
    """問完某角色某階段的 3 題。"""
    for q in g.CHARACTERS[cid]["stages"][str(stage)]["questions"]:
        state = g.answer_question(state, cid, q["id"])
    return state


def stage(state, cid):
    return state["character_stages"][cid]


def has(state, clue_id):
    return clue_id in state["collected_clues"]


def everything_visited(state):
    state = visit(state, TOOL, CORR, RADIO, CLASS, LOCKER, OFFICE)
    return laptop(state)


# ───────────── 1. 資料完整性 ─────────────
class TestDataIntegrity(unittest.TestCase):
    def test_clue_count_and_unique_ids(self):
        ids = [c["id"] for c in g.CLUES_DATA]
        self.assertEqual(len(ids), 34)
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_clue_has_valid_location_and_year(self):
        for c in g.CLUES_DATA:
            self.assertIn(c["location"], g.LOCATIONS, c["id"])
            self.assertIn(c["year"], (2006, 2026, "不明"), c["id"])
            self.assertTrue(c["text"].strip(), c["id"])

    def test_year_matches_id_suffix(self):
        for c in g.CLUES_DATA:
            if c["id"].endswith("_2006"):
                self.assertEqual(c["year"], 2006, c["id"])
            if c["id"].endswith("_2026"):
                self.assertEqual(c["year"], 2026, c["id"])

    def test_all_referenced_clues_exist(self):
        def check(req, where):
            for cid in req.get("clues", []) + req.get("any_of_clues", []):
                self.assertIn(cid, g.CLUES_BY_ID, f"{where} 引用了不存在的線索 {cid}")
            for other, st in req.get("completed_stages", []):
                self.assertIn(other, g.CHARACTERS, where)
                self.assertIn(st, (1, 2, 3), where)
        for c in g.CLUES_DATA:
            check(c["acquire"], c["id"])
        for cid, ch in g.CHARACTERS.items():
            for sn, st in ch["stages"].items():
                check(st["unlock"], f"{cid} 階段{sn}")

    def test_each_character_has_3_stages_with_3_questions(self):
        self.assertEqual(len(g.CHARACTERS), 6)
        for cid, ch in g.CHARACTERS.items():
            qids = []
            for sn in ("1", "2", "3"):
                qs = ch["stages"][sn]["questions"]
                self.assertEqual(len(qs), 3, f"{cid} 階段{sn}")
                for q in qs:
                    self.assertTrue(q["question"].strip())
                    self.assertTrue(q["answer"].strip(), f"{cid} Q{q['id']} 沒有回答")
                    self.assertEqual(q["stage"], int(sn))
                    qids.append(q["id"])
            self.assertEqual(sorted(qids), list(range(1, 10)), cid)

    def test_six_locations(self):
        self.assertEqual(len(g.get_location_names()), 6)

    def test_lao_chen_lines_unchanged(self):
        """抽查老陳台詞與已確認的版本一字不差。"""
        q = g.CHARACTERS["lao_chen"]["stages"]["1"]["questions"][1]
        self.assertEqual(
            q["answer"],
            "（他的手停了一下，接著繼續擦著工具。）\n\n「簡以安？二十年前的學生那麼多，我哪記得每一個？少囉嗦，別擋路。」",
        )


# ───────────── 2. 老陳（最小版本的解鎖鏈）─────────────
class TestLaoChen(unittest.TestCase):
    def test_only_toolroom_stays_stage1(self):
        s = visit(g.create_initial_state(), TOOL)
        self.assertEqual(len(s["collected_clues"]), 3)
        self.assertEqual(stage(s, "lao_chen"), 1)
        self.assertEqual(s["unlock_hint"], "")
        self.assertEqual(len(g.get_available_questions(s, "lao_chen")), 3)

    def test_corridor_unlocks_stage2_with_hint(self):
        s = visit(g.create_initial_state(), TOOL, CORR)
        self.assertEqual(stage(s, "lao_chen"), 2)
        self.assertEqual(s["unlock_hint"], "你覺得老陳還有事沒說，可以追問了。")
        self.assertEqual(len(g.get_available_questions(s, "lao_chen")), 6)

    def test_order_does_not_matter(self):
        s = visit(g.create_initial_state(), CORR, TOOL)
        self.assertEqual(stage(s, "lao_chen"), 2)

    def test_stage3_needs_all_three_stage2_questions(self):
        s = visit(g.create_initial_state(), TOOL, CORR)
        for qid in (4, 5):
            s = g.answer_question(s, "lao_chen", qid)
            self.assertEqual(stage(s, "lao_chen"), 2)
        s = g.answer_question(s, "lao_chen", 6)
        self.assertEqual(stage(s, "lao_chen"), 3)
        self.assertEqual(len(g.get_available_questions(s, "lao_chen")), 9)

    def test_one_stage_at_a_time(self):
        """即使線索全齊，也要先升階段 2、問完 3 題才升階段 3。"""
        s = everything_visited(g.create_initial_state())
        self.assertEqual(stage(s, "lao_chen"), 2)

    def test_stage3_question_not_askable_early(self):
        s = visit(g.create_initial_state(), TOOL, CORR)
        with self.assertRaises(ValueError):
            g.answer_question(s, "lao_chen", 7)

    def test_chen_note_only_after_stage2_done(self):
        s = visit(g.create_initial_state(), TOOL, CORR)
        self.assertFalse(has(s, "CLUE_CHEN_NOTE_2006"))
        s = ask_stage(s, "lao_chen", 2)
        self.assertTrue(has(s, "CLUE_CHEN_NOTE_2006"))
        self.assertIn("CLUE_CHEN_NOTE_2006", s["unlocked_hidden_clues"])


# ───────────── 3. 線索：不重複、地點內容 ─────────────
class TestClues(unittest.TestCase):
    def test_no_duplicates_on_revisit(self):
        s = visit(g.create_initial_state(), TOOL)
        n = len(s["collected_clues"])
        s = visit(s, TOOL, TOOL)
        self.assertEqual(len(s["collected_clues"]), n)
        self.assertEqual(len(set(s["collected_clues"])), n)
        self.assertIn("沒有新的線索", s["last_location_message"])

    def test_corridor_basic_clues(self):
        s = visit(g.create_initial_state(), CORR)
        self.assertEqual(
            set(s["collected_clues"]),
            {"CLUE_FOOTPRINT_2026", "CLUE_SD_CARD_2006", "CLUE_DEMOLISH_2026",
             "CLUE_GATE_PHOTO_2006", "CLUE_PAPERBAG_NOTE"},
        )

    def test_broadcast_room_laptop_not_given_on_entry(self):
        s = visit(g.create_initial_state(), RADIO)
        self.assertFalse(has(s, "CLUE_RADIO_BACKUP_2006"))
        self.assertIn("CLUE_RADIO_PLAN_2026", s["collected_clues"])

    def test_laptop_gives_backup_then_reporter_mail(self):
        s = visit(g.create_initial_state(), RADIO)
        self.assertFalse(has(s, "CLUE_REPORTER_MAIL_2006"))
        s = g.use_laptop(s)
        self.assertTrue(has(s, "CLUE_RADIO_BACKUP_2006"))
        self.assertTrue(has(s, "CLUE_REPORTER_MAIL_2006"))
        n = len(s["collected_clues"])
        s = g.use_laptop(s)
        self.assertEqual(len(s["collected_clues"]), n)

    def test_laptop_requires_being_in_broadcast_room(self):
        s = visit(g.create_initial_state(), TOOL)
        s = g.use_laptop(s)
        self.assertFalse(has(s, "CLUE_RADIO_BACKUP_2006"))

    def test_hidden_clues_not_shown_before_unlock(self):
        s = visit(g.create_initial_state(), CLASS, LOCKER, OFFICE)
        shown = {c["id"] for c in g.get_collected_clue_details(s)}
        for hidden_id in ("CLUE_CLASS_ROSTER_2006", "CLUE_MSN_IDENTITY_2006", "CLUE_DIARY_3_2006",
                          "CLUE_HIDDEN_NOTE_2006", "CLUE_CHEN_NOTE_2006"):
            self.assertNotIn(hidden_id, shown)

    def test_bag_display_year_hidden(self):
        """舊資料袋實際是 2026 年放入的，但畫面上年份要顯示「不明」，不能提早暗示有人布局。"""
        s = visit(g.create_initial_state(), LOCKER)
        self.assertEqual(g.CLUES_BY_ID["CLUE_BAG_2026"]["year"], 2026)
        self.assertEqual(g.CLUES_BY_ID["CLUE_BAG_2026"]["display_year"], "不明")
        self.assertIn("[不明] 舊資料袋", s["last_location_message"])
        self.assertNotIn("[2026] 舊資料袋", s["last_location_message"])


# ───────────── 4. 日記三部分 ─────────────
class TestDiary(unittest.TestCase):
    def test_diary1_with_bag(self):
        s = visit(g.create_initial_state(), LOCKER)
        self.assertTrue(has(s, "CLUE_BAG_2026"))
        self.assertTrue(has(s, "CLUE_DIARY_1_2006"))
        self.assertFalse(has(s, "CLUE_DIARY_2_2006"))
        self.assertFalse(has(s, "CLUE_DIARY_3_2006"))

    def test_diary2_office_first_then_locker(self):
        s = visit(g.create_initial_state(), OFFICE)
        self.assertFalse(has(s, "CLUE_DIARY_2_2006"))  # 還沒拿到資料袋
        s = visit(s, LOCKER)
        self.assertTrue(has(s, "CLUE_DIARY_2_2006"))
        self.assertIn("新發現", s["last_location_message"])

    def test_diary2_locker_first_then_office(self):
        s = visit(g.create_initial_state(), LOCKER)
        self.assertFalse(has(s, "CLUE_DIARY_2_2006"))
        s = visit(s, OFFICE)
        self.assertTrue(has(s, "CLUE_DIARY_2_2006"))

    def test_diary3_needs_zhou_stage2_done(self):
        # 資料袋 + SD 記憶卡 都有了，但周予謙第 2 階段沒完成 → 不能解鎖
        s = visit(g.create_initial_state(), LOCKER, CORR)
        self.assertTrue(has(s, "CLUE_BAG_2026") and has(s, "CLUE_SD_CARD_2006"))
        self.assertFalse(has(s, "CLUE_DIARY_3_2006"))
        self.assertFalse(s["diary_page_3_unlocked"])


# ───────────── 5. 林雅雯 ─────────────
class TestLinYawen(unittest.TestCase):
    def test_stage2_after_office(self):
        s = visit(g.create_initial_state(), OFFICE)
        self.assertEqual(stage(s, "lin_yawen"), 2)
        self.assertFalse(has(s, "CLUE_HIDDEN_NOTE_2006"))

    def test_hidden_note_after_stage2_done(self):
        s = ask_stage(visit(g.create_initial_state(), OFFICE), "lin_yawen", 2)
        self.assertTrue(has(s, "CLUE_HIDDEN_NOTE_2006"))

    def test_stage3_with_radio_backup(self):
        s = visit(g.create_initial_state(), OFFICE)
        s = ask_stage(s, "lin_yawen", 2)
        self.assertEqual(stage(s, "lin_yawen"), 2)  # 還缺廣播備份 / 日記第二部分
        s = laptop(s)
        self.assertEqual(stage(s, "lin_yawen"), 3)

    def test_stage3_with_diary2_only(self):
        s = visit(g.create_initial_state(), OFFICE, LOCKER)
        self.assertTrue(has(s, "CLUE_DIARY_2_2006"))
        self.assertFalse(has(s, "CLUE_RADIO_BACKUP_2006"))
        s = ask_stage(s, "lin_yawen", 2)
        self.assertEqual(stage(s, "lin_yawen"), 3)

    def test_stage3_needs_stage2_questions(self):
        s = visit(g.create_initial_state(), OFFICE, LOCKER)
        s = g.answer_question(s, "lin_yawen", 4)
        self.assertEqual(stage(s, "lin_yawen"), 2)


# ───────────── 6. 周予謙（最長的鏈）─────────────
class TestZhouYuqian(unittest.TestCase):
    def test_needs_lin_stage2_completed(self):
        s = visit(g.create_initial_state(), CLASS)
        self.assertEqual(stage(s, "zhou_yuqian"), 1)
        s = visit(s, OFFICE)  # 林雅雯升到階段 2，但還沒問完
        self.assertEqual(stage(s, "zhou_yuqian"), 1)
        s = ask_stage(s, "lin_yawen", 2)
        self.assertEqual(stage(s, "zhou_yuqian"), 2)

    def test_roster_and_msn_identity_after_zhou_stage2_done(self):
        s = visit(g.create_initial_state(), CLASS, OFFICE)
        s = ask_stage(s, "lin_yawen", 2)
        self.assertEqual(stage(s, "zhou_yuqian"), 2)
        self.assertFalse(has(s, "CLUE_CLASS_ROSTER_2006"))
        s = g.answer_question(s, "zhou_yuqian", 4)
        s = g.answer_question(s, "zhou_yuqian", 5)
        self.assertFalse(has(s, "CLUE_CLASS_ROSTER_2006"))
        s = g.answer_question(s, "zhou_yuqian", 6)
        self.assertTrue(has(s, "CLUE_CLASS_ROSTER_2006"))
        self.assertTrue(has(s, "CLUE_MSN_IDENTITY_2006"))
        self.assertTrue(s["msn_identity_unlocked"])
        self.assertIn("班級通訊錄", s["last_location_message"])

    def test_full_chain_to_stage3(self):
        s = visit(g.create_initial_state(), CLASS, OFFICE, LOCKER)
        s = ask_stage(s, "lin_yawen", 2)
        s = ask_stage(s, "zhou_yuqian", 2)
        # 還沒拿到 SD 記憶卡（走廊）→ 日記第三部分未解鎖、階段 3 未解鎖
        self.assertFalse(has(s, "CLUE_DIARY_3_2006"))
        self.assertEqual(stage(s, "zhou_yuqian"), 2)
        s = visit(s, CORR)
        self.assertTrue(has(s, "CLUE_DIARY_3_2006"))
        self.assertTrue(s["diary_page_3_unlocked"])
        self.assertEqual(stage(s, "zhou_yuqian"), 3)
        self.assertEqual(len(g.get_available_questions(s, "zhou_yuqian")), 9)

    def test_2026_entry_flag(self):
        s = visit(g.create_initial_state(), CLASS, OFFICE, TOOL)
        s = ask_stage(s, "lin_yawen", 2)
        self.assertFalse(s["zhou_2026_entry_confirmed"])
        s = ask_stage(s, "zhou_yuqian", 2)
        self.assertTrue(s["zhou_2026_entry_confirmed"])


# ───────────── 7. 許佳芸、許承皓 ─────────────
class TestXuCharacters(unittest.TestCase):
    def test_xu_jiayun_chain(self):
        s = visit(g.create_initial_state(), LOCKER)
        self.assertEqual(stage(s, "xu_jiayun"), 1)  # 還缺教室霸凌照片
        s = visit(s, CLASS)
        self.assertEqual(stage(s, "xu_jiayun"), 2)
        s = visit(s, CORR, TOOL)  # 校門口模糊照片 + 巡查表
        self.assertEqual(stage(s, "xu_jiayun"), 2)  # 階段 2 還沒問完
        s = ask_stage(s, "xu_jiayun", 2)
        self.assertEqual(stage(s, "xu_jiayun"), 3)

    def test_xu_chenghao_chain(self):
        s = visit(g.create_initial_state(), RADIO)
        self.assertEqual(stage(s, "xu_chenghao"), 2)
        self.assertEqual(s["character_stages"]["xu_chenghao"], 2)
        s = g.answer_question(s, "xu_chenghao", 4)
        s = g.answer_question(s, "xu_chenghao", 5)
        self.assertEqual(stage(s, "xu_chenghao"), 2)
        s = g.answer_question(s, "xu_chenghao", 6)
        self.assertEqual(stage(s, "xu_chenghao"), 3)


# ───────────── 8. 簡若晴（第 3 階段必須保持鎖定，直到旗標）─────────────
class TestJianRuoqing(unittest.TestCase):
    def _almost(self):
        s = everything_visited(g.create_initial_state())
        for cid in ("lin_yawen", "zhou_yuqian", "xu_chenghao", "jian_ruoqing", "lao_chen", "xu_jiayun"):
            s = ask_stage(s, cid, 2)
        s = ask_stage(s, "xu_chenghao", 3)
        return s

    def test_stage2_after_bag_and_backup(self):
        s = visit(g.create_initial_state(), RADIO, LOCKER)
        self.assertEqual(stage(s, "jian_ruoqing"), 1)
        s = g.use_laptop(visit(s, RADIO))
        self.assertEqual(stage(s, "jian_ruoqing"), 2)

    def test_stage3_locked_without_flag(self):
        s = self._almost()
        self.assertFalse(s["protagonist_reveal_completed"])
        self.assertEqual(stage(s, "xu_chenghao"), 3)
        self.assertEqual(stage(s, "jian_ruoqing"), 2)

    def test_stage3_needs_xu_stage3_done(self):
        s = everything_visited(g.create_initial_state())
        for cid in ("lin_yawen", "zhou_yuqian", "xu_chenghao", "jian_ruoqing"):
            s = ask_stage(s, cid, 2)
        s = g.set_flag(s, "protagonist_reveal_completed", True)
        self.assertEqual(stage(s, "xu_chenghao"), 3)
        self.assertEqual(stage(s, "jian_ruoqing"), 2)  # 許承皓階段 3 還沒問完
        s = ask_stage(s, "xu_chenghao", 3)
        self.assertEqual(stage(s, "jian_ruoqing"), 3)

    def test_stage3_after_flag(self):
        s = self._almost()
        s = g.set_flag(s, "protagonist_reveal_completed", True)
        self.assertEqual(stage(s, "jian_ruoqing"), 3)
        self.assertIn(
            {"character": "jian_ruoqing", "stage": 3}, s["stage_ups"])

    def test_set_flag_rejects_unknown(self):
        with self.assertRaises(ValueError):
            g.set_flag(g.create_initial_state(), "not_a_flag", True)


# ───────────── 9. 玩家獨立、重新開始、重複點問題 ─────────────
class TestStateHandling(unittest.TestCase):
    def test_functions_do_not_mutate_input(self):
        s0 = g.create_initial_state()
        s1 = visit(s0, TOOL, CORR)
        self.assertEqual(s0["collected_clues"], [])
        self.assertEqual(stage(s0, "lao_chen"), 1)
        self.assertNotEqual(s1["collected_clues"], s0["collected_clues"])

    def test_two_players_independent(self):
        a = g.create_initial_state()
        b = g.create_initial_state()
        a = visit(a, TOOL, CORR)
        self.assertEqual(stage(a, "lao_chen"), 2)
        self.assertEqual(stage(b, "lao_chen"), 1)
        self.assertEqual(b["collected_clues"], [])
        a["asked_questions"]["lao_chen"].append(1)
        self.assertEqual(b["asked_questions"]["lao_chen"], [])

    def test_initial_states_do_not_share_lists(self):
        a, b = g.create_initial_state(), g.create_initial_state()
        a["collected_clues"].append("X")
        a["chat_histories"]["lao_chen"].append({"x": 1})
        self.assertEqual(b["collected_clues"], [])
        self.assertEqual(b["chat_histories"]["lao_chen"], [])

    def test_restart_resets_everything(self):
        s = everything_visited(g.create_initial_state())
        s = ask_stage(s, "lao_chen", 2)
        fresh = g.create_initial_state()
        self.assertEqual(fresh["collected_clues"], [])
        self.assertTrue(all(v == 1 for v in fresh["character_stages"].values()))
        self.assertTrue(all(v == [] for v in fresh["asked_questions"].values()))
        self.assertTrue(all(v == [] for v in fresh["chat_histories"].values()))
        self.assertFalse(fresh["protagonist_reveal_completed"])
        self.assertIsNone(fresh["current_location"])

    def test_repeat_question_not_duplicated_and_moves_last(self):
        s = g.create_initial_state()
        s = g.answer_question(s, "lao_chen", 1)
        s = g.answer_question(s, "lao_chen", 2)
        s = g.answer_question(s, "lao_chen", 1)
        hist = s["chat_histories"]["lao_chen"]
        self.assertEqual([h["question_id"] for h in hist], [2, 1])
        self.assertEqual(s["asked_questions"]["lao_chen"], [1, 2])

    def test_each_character_has_own_history(self):
        s = g.create_initial_state()
        s = g.answer_question(s, "lao_chen", 1)
        s = g.answer_question(s, "lin_yawen", 1)
        self.assertEqual(len(s["chat_histories"]["lao_chen"]), 1)
        self.assertEqual(len(s["chat_histories"]["lin_yawen"]), 1)
        self.assertNotEqual(
            s["chat_histories"]["lao_chen"][0]["answer"], s["chat_histories"]["lin_yawen"][0]["answer"])


class TestSelectCharacter(unittest.TestCase):
    def test_select_character(self):
        s = g.create_initial_state()
        self.assertIsNone(s["current_character"])
        s2 = g.select_character(s, "lin_yawen")
        self.assertEqual(s2["current_character"], "lin_yawen")
        self.assertIsNone(s["current_character"])  # 原本的 state 不變
        with self.assertRaises(ValueError):
            g.select_character(s, "nobody")

    def test_select_keeps_unlock_hint(self):
        s = visit(g.create_initial_state(), TOOL, CORR)
        hint = s["unlock_hint"]
        self.assertTrue(hint)
        self.assertEqual(g.select_character(s, "lao_chen")["unlock_hint"], hint)

    def test_has_unasked_questions(self):
        s = g.create_initial_state()
        self.assertTrue(g.has_unasked_questions(s, "lao_chen"))
        s = ask_stage(s, "lao_chen", 1)
        self.assertFalse(g.has_unasked_questions(s, "lao_chen"))
        s = visit(s, TOOL, CORR)  # 升階段 2，出現 3 題新問題
        self.assertTrue(g.has_unasked_questions(s, "lao_chen"))


# ───────────── 10. 完整試玩：不會卡關 ─────────────
class TestFullPlaythrough(unittest.TestCase):
    def _bot_play(self, state, rounds=30):
        for _ in range(rounds):
            before = (len(state["collected_clues"]), tuple(state["character_stages"].values()),
                      sum(len(v) for v in state["asked_questions"].values()))
            state = everything_visited(state)
            for cid in g.CHARACTER_ORDER:
                for q in g.get_available_questions(state, cid):
                    state = g.answer_question(state, cid, q["id"])
            after = (len(state["collected_clues"]), tuple(state["character_stages"].values()),
                     sum(len(v) for v in state["asked_questions"].values()))
            if before == after:
                break
        return state

    def test_can_reach_everything_without_flag(self):
        s = self._bot_play(g.create_initial_state())
        self.assertEqual(len(s["collected_clues"]), 34)
        for cid in g.CHARACTER_ORDER:
            expected = 2 if cid == "jian_ruoqing" else 3
            self.assertEqual(stage(s, cid), expected, cid)

    def test_flag_then_ruoqing_stage3(self):
        s = self._bot_play(g.create_initial_state())
        s = g.set_flag(s, "protagonist_reveal_completed", True)
        self.assertEqual(stage(s, "jian_ruoqing"), 3)
        s = self._bot_play(s)
        self.assertEqual(len(s["collected_clues"]), 34)

    def test_any_visit_order_reaches_same_end(self):
        import itertools, random
        places = [TOOL, CORR, RADIO, CLASS, LOCKER, OFFICE]
        rng = random.Random(7)
        for _ in range(25):
            order = places[:]
            rng.shuffle(order)
            s = g.create_initial_state()
            for _ in range(30):
                snap = (len(s["collected_clues"]), tuple(s["character_stages"].values()),
                        sum(len(v) for v in s["asked_questions"].values()))
                for p in order:
                    s = g.enter_location(s, p)
                    if p == RADIO:
                        s = g.use_laptop(s)
                    for cid in g.CHARACTER_ORDER:
                        for q in g.get_available_questions(s, cid):
                            s = g.answer_question(s, cid, q["id"])
                snap2 = (len(s["collected_clues"]), tuple(s["character_stages"].values()),
                         sum(len(v) for v in s["asked_questions"].values()))
                if snap == snap2:
                    break
            self.assertEqual(len(s["collected_clues"]), 34, order)


# ───────────── 11. 防劇透：玩家畫面不能出現的字眼 ─────────────
SPOILER_WORDS = ("姊姊", "妹妹", "姊妹")


class TestNoSpoilers(unittest.TestCase):
    def test_clue_names_and_texts(self):
        for c in g.CLUES_DATA:
            for word in SPOILER_WORDS:
                self.assertNotIn(word, c["name"], c["id"])
                self.assertNotIn(word, c["text"], c["id"])

    def test_location_texts(self):
        for loc in g.LOCATIONS.values():
            blob = "".join(str(v) for v in loc.values())
            for word in SPOILER_WORDS:
                self.assertNotIn(word, blob, loc["name"])

    def test_stage_titles(self):
        for cid, ch in g.CHARACTERS.items():
            for sn, st in ch["stages"].items():
                for word in SPOILER_WORDS:
                    self.assertNotIn(word, st["title"], f"{cid} 階段{sn}")

    def test_dialogue_before_reveal(self):
        """簡若晴階段 3 以外的所有固定台詞，都不能出現揭露姊妹關係的字眼。"""
        for cid, ch in g.CHARACTERS.items():
            for sn, st in ch["stages"].items():
                if cid == "jian_ruoqing" and sn == "3":
                    continue
                for q in st["questions"]:
                    for word in SPOILER_WORDS:
                        self.assertNotIn(word, q["question"], f"{cid} Q{q['id']}")
                        self.assertNotIn(word, q["answer"], f"{cid} Q{q['id']}")

    def test_diary_text_gender_neutral(self):
        text = g.CLUES_BY_ID["CLUE_DIARY_3_2006"]["text"]
        self.assertIn("照片是那個人拍的", text)

    def test_messages_shown_to_player_never_leak(self):
        s = g.create_initial_state()
        for place in g.get_location_names():
            s = g.enter_location(s, place)
            for word in SPOILER_WORDS:
                self.assertNotIn(word, s["last_location_message"], place)
        s = g.use_laptop(g.enter_location(s, RADIO))
        for word in SPOILER_WORDS:
            self.assertNotIn(word, s["last_location_message"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
