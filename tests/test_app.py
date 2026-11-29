# -*- coding: utf-8 -*-
"""算法单元测试 + Flask 端到端流程测试（标准库 unittest，无需第三方依赖）。"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from app.alignment import (  # noqa: E402
    build_segments, parse_pairs, pending_lines, segment_fingerprint, validate_pairs,
)
from app.termcheck import Term, check_segment, find_non_overlapping  # noqa: E402


L1 = [f"左{i}" for i in range(1, 11)]
L2 = [f"右{i}" for i in range(1, 11)]


class ParseTests(unittest.TestCase):
    def test_separators_and_comments_and_dedup(self):
        raw = "# 注释\n1, 2\n3\t4\n5: 6\n7 -> 8\n9 10\n1,2\n\n"
        pairs, errors = parse_pairs(raw)
        self.assertEqual(errors, [])
        self.assertEqual(pairs, [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10)])

    def test_bad_lines_and_zero(self):
        pairs, errors = parse_pairs("1\n1,2,3\n0,1\n-2,3")
        # "-2,3" 中提取出数字 2 和 3，是合法行号对；其余三行报错
        self.assertEqual(pairs, [(2, 3)])
        self.assertEqual(len(errors), 3)

    def test_validate_range(self):
        errors = validate_pairs([(10, 1), (1, 10)], 9, 9)
        self.assertEqual(len(errors), 2)
        self.assertEqual(validate_pairs([(1, 1)], 9, 9), [])


class SegmentAlgorithmTests(unittest.TestCase):
    def test_fine_grained_ordered_pairs(self):
        # 顺序一致、互不重叠 -> 每对独立成段（尽可能细）
        pairs = [(1, 1), (2, 2), (3, 3)]
        segs = build_segments(pairs, L1, L2)
        self.assertEqual(len(segs), 3)
        self.assertEqual([(s["l1_lo"], s["l2_lo"]) for s in segs], [(1, 1), (2, 2), (3, 3)])

    def test_one_to_many_and_many_to_one(self):
        pairs = [(1, 1), (2, 2), (2, 3), (3, 3), (4, 4)]
        segs = build_segments(pairs, L1, L2)
        # (2,2)(2,3)(3,3) 共享行号，连通为一段，覆盖左2-3、右2-3
        self.assertEqual(len(segs), 3)
        mid = segs[1]
        self.assertEqual((mid["l1_lo"], mid["l1_hi"]), (2, 3))
        self.assertEqual((mid["l2_lo"], mid["l2_hi"]), (2, 3))
        self.assertEqual(mid["pairs"], [(2, 2), (2, 3), (3, 3)])

    def test_crossing_pairs_force_merge(self):
        # 两个分量右侧顺序反转：(1,2) 与 (2,1) 必须合并成同一段
        pairs = [(1, 2), (2, 1), (3, 3)]
        segs = build_segments(pairs, L1, L2)
        self.assertEqual(len(segs), 2)
        self.assertEqual(
            (segs[0]["l1_lo"], segs[0]["l1_hi"], segs[0]["l2_lo"], segs[0]["l2_hi"]),
            (1, 2, 1, 2),
        )

    def test_overlapping_range_merges_and_pending(self):
        pairs = [(1, 1), (3, 3), (3, 4), (5, 4)]
        segs = build_segments(pairs, L1, L2)
        # 分量 A=(1,1)；分量 B=(3,3)(3,4)(5,4) 覆盖左3-5、右3-4
        self.assertEqual(len(segs), 2)
        self.assertEqual((segs[1]["l1_lo"], segs[1]["l1_hi"]), (3, 5))
        self.assertEqual((segs[1]["l2_lo"], segs[1]["l2_hi"]), (3, 4))
        p1, p2 = pending_lines(segs, len(L1), len(L2))
        # 左2 在两段之间；左6-10 在所有段之后 -> 均为待对齐
        self.assertEqual(p1, [2, 6, 7, 8, 9, 10])
        self.assertEqual(p2, [2, 5, 6, 7, 8, 9, 10])

    def test_fingerprint_changes_with_text_range_or_pairs(self):
        pairs = [(1, 1), (2, 2)]
        base = build_segments(pairs, L1, L2)[0]
        same_text = build_segments(pairs, L1, L2)[0]
        self.assertEqual(base["fingerprint"], same_text["fingerprint"])

        changed_text = build_segments(pairs, ["不同"] + L1[1:], L2)[0]
        self.assertNotEqual(base["fingerprint"], changed_text["fingerprint"])

        changed_pairs = build_segments([(1, 1), (2, 1)], L1, L2)[0]
        self.assertNotEqual(base["fingerprint"], changed_pairs["fingerprint"])

        # 手动验证：范围变化同样改变指纹（即使改回原样，指纹值本身不变，
        # 但业务层每次修订都会清空确认状态，因此改回也必须重审）
        fp = segment_fingerprint(1, 1, 1, 1, [(1, 1)], [L1[0]], [L2[0]])
        fp2 = segment_fingerprint(1, 2, 1, 1, [(1, 1)], L1[:2], [L2[0]])
        self.assertNotEqual(fp, fp2)

    def test_segment_text_covers_full_range(self):
        # 段覆盖首末行之间的全部行，包括未参与对应的中间行
        pairs = [(1, 1), (3, 3)]
        segs = build_segments(pairs, L1, L2)
        self.assertEqual(len(segs), 2)
        # 两段之间左2、右2 是待对齐
        p1, p2 = pending_lines(segs, len(L1), len(L2))
        self.assertEqual(p1, [2] + list(range(4, 11)))
        self.assertEqual(p2, [2] + list(range(4, 11)))


class TermCheckTests(unittest.TestCase):
    def test_non_overlapping_left_to_right(self):
        self.assertEqual(find_non_overlapping("aaaa", "aa"), [0, 2])
        self.assertEqual(find_non_overlapping("abab", "ab"), [0, 2])
        self.assertEqual(find_non_overlapping("abc", ""), [])

    def test_shared_target_line_pairs_occurrences(self):
        # 左1、左2 都只直接对应共享的右1；右1 有两处 term，两处源词各配一处 -> 通过
        result = check_segment(
            ["foo", "bar"], ["term term"], [(1, 1), (2, 1)], 1, 1,
            [Term("foo", "term"), Term("bar", "term")],
        )
        self.assertTrue(result["passed"])

    def test_reuse_beyond_available_fails_with_hall_set(self):
        # 左1 两处 foo、左2 一处 foo，共 3 处；右1 只有 2 处 term -> 失败
        result = check_segment(
            ["foo foo", "foo"], ["term term"], [(1, 1), (2, 1)], 1, 1,
            [Term("foo", "term")],
        )
        self.assertFalse(result["passed"])
        issue = result["issue"]
        self.assertEqual(issue["source_lines"], [1, 2])
        self.assertEqual(issue["target_lines"], [1])
        self.assertEqual(issue["required"], 3)
        self.assertEqual(issue["available"], 2)
        self.assertLess(issue["available"], issue["required"])

    def test_only_directly_paired_target_line_counts(self):
        # 左1 对应右2，右1 虽有 term 但并非左1 的直接对应行，不能借用
        result = check_segment(
            ["foo"], ["term", "nothing"], [(1, 2)], 1, 1, [Term("foo", "term")],
        )
        self.assertFalse(result["passed"])
        self.assertEqual(result["issue"]["source_lines"], [1])
        self.assertEqual(result["issue"]["target_lines"], [])
        self.assertEqual(result["issue"]["required"], 1)
        self.assertEqual(result["issue"]["available"], 0)

    def test_case_sensitive_and_multiword_terms(self):
        self.assertTrue(check_segment(
            ["Foo 城市夜谈"], ["foo 城市夜谈"], [(1, 1)], 1, 1,
            [Term("Foo", "foo")],
        )["passed"])
        result = check_segment(
            ["城市夜谈"], ["City Night Talk"], [(1, 1)], 1, 1,
            [Term("城市夜谈", "City Night Talk")],
        )
        self.assertTrue(result["passed"])
        self.assertFalse(check_segment(
            ["城市夜谈"], ["city night talk"], [(1, 1)], 1, 1,
            [Term("城市夜谈", "City Night Talk")],
        )["passed"])

    def test_segment_without_source_words_passes(self):
        self.assertTrue(check_segment(["无"], ["none"], [(1, 1)], 1, 1, [])["passed"])

    def test_crossing_segment_cannot_borrow_other_targets(self):
        # 交叉对应 (8,9)(9,8) 同段：左8 的 foo 只能看右9，右8 的 term 不属于它
        result = check_segment(
            ["foo", "bar"], ["term", "none"], [(1, 2), (2, 1)], 8, 8,
            [Term("foo", "term")],
        )
        self.assertFalse(result["passed"])
        self.assertEqual(result["issue"]["source_lines"], [8])
        self.assertEqual(result["issue"]["target_lines"], [])


class FlaskFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test.db")
        self.app = create_app(self.db_path)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def _import(self, l1=None, l2=None):
        l1 = l1 or "\n".join(L1)
        l2 = l2 or "\n".join(L2)
        return self.client.post("/import", data={"l1_text": l1, "l2_text": l2},
                                follow_redirects=True)

    def _pairs(self, text, expect_status=200):
        # 统一跟随 PRG 重定向，以便直接断言最终页面上的 flash 提示
        resp = self.client.post("/pairs", data={"pairs_text": text},
                                follow_redirects=True)
        self.assertEqual(resp.status_code, expect_status)
        return resp

    def _segments(self):
        import sqlite3
        from app import storage
        conn = storage.get_db(self.db_path)
        try:
            rows = storage.list_segments(conn)
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def _terms(self, source, target):
        return self.client.post(
            "/terms", data={"source": source, "target": target},
            follow_redirects=True,
        )

    def _delete_term(self, source):
        return self.client.post(
            "/terms/delete", data={"source": source}, follow_redirects=True
        )

    def _confirm_all(self):
        for seg in self._segments():
            self.client.post(
                f"/segments/{seg['id']}/confirm",
                data={"fingerprint": seg["fingerprint"]},
            )

    def test_term_pair_save_update_and_delete_without_reset(self):
        self._import()
        self._pairs("1,1\n2,2\n")
        self._confirm_all()
        self.assertTrue(all(s["confirmed"] for s in self._segments()))

        resp = self._terms("左1", "右1")
        self.assertIn("已添加", resp.text)
        resp = self._terms("左1", "右1-新")
        self.assertIn("已更新", resp.text)
        # 改词对不重做人工确认
        self.assertTrue(all(s["confirmed"] for s in self._segments()))

        # 清除词对后确认状态仍在，导出照常
        resp = self._delete_term("左1")
        self.assertIn("已清除", resp.text)
        self.assertTrue(all(s["confirmed"] for s in self._segments()))
        text = self.client.get("/export.csv").data.decode("utf-8-sig")
        self.assertEqual(text.count("\n"), 3)  # 表头 + 2 条

    def test_empty_term_rejected(self):
        resp = self._terms("", "x")
        self.assertIn("不能为空", resp.text)
        resp = self._terms("x", "")
        self.assertIn("不能为空", resp.text)

    def test_terms_are_atomic_and_deduped_by_source(self):
        self._terms("街", "street")
        self._terms("招牌", "signboard")
        self._terms("街", "STREET")
        from app import storage
        conn = storage.get_db(self.db_path)
        try:
            terms = storage.list_terms(conn)
        finally:
            conn.close()
        self.assertEqual(
            sorted((t.source, t.target) for t in terms),
            [("招牌", "signboard"), ("街", "STREET")],
        )

    def test_read_snapshot_isolated_from_concurrent_write(self):
        self._import(l1="foo", l2="term")
        self._pairs("1,1")
        self._terms("foo", "term")
        from app import storage
        reader = storage.get_db(self.db_path)
        writer = storage.get_db(self.db_path)
        try:
            with storage.read_snapshot(reader):
                first = storage.list_terms(reader)
                self.assertEqual(len(first), 1)
                # 事务外写入新词对
                storage.upsert_term(writer, Term("bar", "term"))
                storage.delete_term(writer, "foo")
                # 同一只读事务里仍看到开始时点的词对
                second = storage.list_terms(reader)
                self.assertEqual(first, second)
                self.assertEqual(len(second), 1)
            # 事务结束后再读即可看到新状态
            after = storage.list_terms(reader)
            self.assertEqual([t.source for t in after], ["bar"])
        finally:
            reader.close()
            writer.close()

    def test_export_only_confirmed_and_passed(self):
        # 左1 出现两次 foo；右1 只有一处 term -> 第 1 段核查失败；第 2 段无源词通过
        self._import(l1="foo foo\nplain", l2="term\nother")
        self._pairs("1,1\n2,2\n")
        self._terms("foo", "term")
        self._confirm_all()

        segs = self._segments()
        self.assertEqual(len(segs), 2)
        resp = self.client.get("/", follow_redirects=True)
        self.assertIn("专名核查未通过", resp.text)
        self.assertIn("所需译名数 2", resp.text)
        self.assertIn("实际可用译名数 1", resp.text)

        csv_resp = self.client.get("/export.csv")
        self.assertEqual(csv_resp.headers["X-Exported-Count"], "1")
        self.assertEqual(csv_resp.headers["X-Skipped-Failed-Check"], "1")
        text = csv_resp.data.decode("utf-8-sig")
        self.assertIn("plain", text)
        self.assertNotIn("foo", text)

    def test_sample_shows_shared_target_line_cases(self):
        self.client.post("/sample", follow_redirects=True)
        page = self.client.get("/").data.decode("utf-8")
        self.assertIn("专名核查通过", page)
        self.assertIn("专名核查未通过", page)
        # 左侧第 11 行两处「街」只对应右侧第 13 行一处 street
        self.assertIn("所需译名数 2", page)
        self.assertIn("实际可用译名数 1", page)

    def test_export_after_term_edit_reflects_new_check(self):
        self._import(l1="foo foo", l2="term")
        self._pairs("1,1")
        self._terms("foo", "term")
        self._confirm_all()
        self.assertEqual(self.client.get("/export.csv").headers["X-Exported-Count"], "0")

        # 清除词对：没有源词 -> 通过，导出恢复；确认状态全程未变
        self._delete_term("foo")
        resp = self.client.get("/export.csv")
        self.assertEqual(resp.headers["X-Exported-Count"], "1")
        # 确认状态全程未变
        self.assertTrue(all(s["confirmed"] for s in self._segments()))

    def test_empty_home_and_sample_load(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("工作区为空", resp.text)

        resp = self.client.post("/sample", follow_redirects=True)
        self.assertEqual(resp.status_code, 200)
        segs = self._segments()
        self.assertGreaterEqual(len(segs), 5)
        # 样例中交叉对应 (8,9)(9,8) 必须合并为同一段
        merged = next(s for s in segs if s["l1_lo"] <= 8 <= s["l1_hi"]
                      and s["l1_lo"] <= 9 <= s["l1_hi"])
        self.assertTrue(merged["l2_lo"] <= 8 and 9 <= merged["l2_hi"])

    def test_full_confirm_and_csv_export(self):
        self._import()
        self._pairs("1,1\n2,2\n3,3\n")
        segs = self._segments()
        self.assertEqual(len(segs), 3)

        for seg in segs:
            resp = self.client.post(
                f"/segments/{seg['id']}/confirm",
                data={"fingerprint": seg["fingerprint"]},
                follow_redirects=True,
            )
            self.assertEqual(resp.status_code, 200)

        resp = self.client.get("/export.csv")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data.startswith(b"\xef\xbb\xbf"))
        text = resp.data.decode("utf-8-sig")
        self.assertIn("段号,左侧行号范围,右侧行号范围", text)
        self.assertEqual(text.count("\n"), 4)  # 表头 + 3 条
        self.assertIn("左1", text)

    def test_invalid_pairs_rejected_entirely_keeps_old(self):
        self._import()
        self._pairs("1,1\n2,2\n")
        before = self._segments()
        self.assertEqual(len(before), 2)

        # 行号不存在 + 无法解析：整批退回（PRG 重定向后页面 200，flash 提示原因）
        resp = self._pairs("99,1\n只写了一个,2\n", expect_status=200)
        self.assertIn("整批退回", resp.text)
        after = self._segments()
        self.assertEqual([s["id"] for s in after], [s["id"] for s in before])

        # 旧确认清单仍可下载
        self.client.post(f"/segments/{before[0]['id']}/confirm",
                         data={"fingerprint": before[0]["fingerprint"]})
        csv_resp = self.client.get("/export.csv")
        self.assertIn("左1", csv_resp.data.decode("utf-8-sig"))

    def test_stale_page_confirmation_rejected_but_unchanged_segment_ok(self):
        self._import()
        # 4 个独立段，修订只涉及前两段相关行，最后一段 (4,4) 的内容在修订后原样保留
        self._pairs("1,1\n2,2\n3,3\n4,4\n")
        old = self._segments()
        stale_fp_seg2 = old[1]["fingerprint"]
        unchanged_fp = old[3]["fingerprint"]   # 第 4 段 (4,4) 内容不会变
        stale_id_seg2 = old[1]["id"]
        stale_id_seg4 = old[3]["id"]

        # 修订对应关系：前两段相关行被改写，全部段回到待确认
        self._pairs("1,1\n2,2\n2,3\n3,3\n4,4\n")
        new = self._segments()
        self.assertTrue(all(not s["confirmed"] for s in new))

        # 旧页面确认「变过的段」：旧 id 行的指纹已变，且旧指纹在新表中不存在 -> 拒绝
        resp = self.client.post(f"/segments/{stale_id_seg2}/confirm",
                                data={"fingerprint": stale_fp_seg2},
                                follow_redirects=True)
        self.assertIn("已经变化", resp.text)
        self.assertTrue(all(not s["confirmed"] for s in self._segments()))

        # 一直未变的段：即使旧页面里的段 id 已被重建、段号改变，
        # 只要指纹仍能在新表中匹配到，就允许用旧页面确认
        resp = self.client.post(f"/segments/{stale_id_seg4}/confirm",
                                data={"fingerprint": unchanged_fp},
                                follow_redirects=True)
        self.assertIn("已确认", resp.text)
        target = next(s for s in self._segments() if s["fingerprint"] == unchanged_fp)
        self.assertEqual(target["confirmed"], 1)

        # 改回原样后：指纹值虽与最初相同，但确认状态已被清空，仍须重审
        self._pairs("1,1\n2,2\n3,3\n4,4\n")
        self.assertTrue(all(not s["confirmed"] for s in self._segments()))

    def test_change_back_still_requires_review(self):
        self._import()
        self._pairs("1,1\n2,2\n")
        first = self._segments()
        self.client.post(f"/segments/{first[0]['id']}/confirm",
                         data={"fingerprint": first[0]["fingerprint"]})
        # 改一次
        self._pairs("1,1\n2,2\n3,3\n")
        # 再改回原样
        self._pairs("1,1\n2,2\n")
        again = self._segments()
        self.assertTrue(all(not s["confirmed"] for s in again))

    def test_reimport_subtitles_resets_confirmation(self):
        self._import()
        self._pairs("1,1\n2,2\n")
        seg = self._segments()[0]
        self.client.post(f"/segments/{seg['id']}/confirm",
                         data={"fingerprint": seg["fingerprint"]})

        # 重新导入字幕（行号仍有效），确认状态清空、段按新文本重建
        new_l1 = "\n".join(["左1-改"] + L1[1:])
        self._import(l1=new_l1)
        segs = self._segments()
        self.assertTrue(all(not s["confirmed"] for s in segs))
        self.assertIn("左1-改", segs[0]["l1_text"])

        # 新字幕导致旧对应越界 -> 整批退回，旧数据保留
        short_l1 = "\n".join(L1[:1])
        resp = self._import(l1=short_l1)
        self.assertIn("新字幕未保存", resp.text)
        kept = self._segments()
        self.assertEqual(len(kept), 2)

    def test_missing_subtitle_rejected(self):
        resp = self.client.post("/import", data={"l1_text": "", "l2_text": "x"},
                                follow_redirects=True)
        self.assertIn("至少需要一行", resp.text)

    def test_pairs_without_subtitles_rejected(self):
        resp = self.client.post("/pairs", data={"pairs_text": "1,1"},
                                follow_redirects=True)
        self.assertIn("请先粘贴", resp.text)

    def test_reset_clears_workspace(self):
        self._import()
        self._pairs("1,1\n")
        self.client.post("/reset", follow_redirects=True)
        resp = self.client.get("/")
        self.assertIn("工作区为空", resp.text)
        self.assertEqual(self.client.get("/export.csv").data.decode("utf-8-sig").count("\n"), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
