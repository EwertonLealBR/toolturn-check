import copy
import itertools
import json
import subprocess
import sys
import unittest
from pathlib import Path

from toolturn import check


def parallel(ids, returned, provider="openai"):
    if provider == "openai":
        calls = [{"id": i} for i in ids]
        return [{"role": "assistant", "tool_calls": calls}] + [
            {"role": "tool", "tool_call_id": i} for i in returned
        ]
    return [
        {"role": "assistant", "content": [{"type": "tool_use", "id": i} for i in ids]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": i} for i in returned]},
    ]


def codes(data, provider="openai"):
    return [item.code for item in check(data, provider).findings]


class TurnTests(unittest.TestCase):
    def test_middle_cut_can_silently_swap_results(self):
        for provider in ("openai", "anthropic"):
            with self.subTest(provider=provider):
                first = parallel("x", "x", provider)
                second = parallel("x", "x", provider)
                for batch, value in ((first, "old"), (second, "new")):
                    if provider == "openai":
                        batch[0]["content"] = value
                    else:
                        batch[0]["content"][0]["input"] = {"query": value}
                    result = batch[1] if provider == "openai" else batch[1]["content"][0]
                    result["content"] = value
                question = {"role": "user", "content": "Check again."}
                rows = first + [question] + second
                # Removing [1, 4) attaches the new result to the old call.
                self.assertNotEqual(first[1], second[1])
                self.assertFalse(check(rows[:1] + rows[4:], provider).findings)
                report = check(rows, provider)
                self.assertEqual(report.expand_range(1, 4), (0, 5))
                self.assertEqual(report.expand_range(1, 2), (0, 2))
                self.assertEqual(report.expand_range(2, 3), (2, 3))

    def test_smallest_cover_preserves_both_edges(self):
        for provider in ("openai", "anthropic"):
            plain = [{"role": "user", "content": "lookup"}]
            rows = plain + parallel("ab", "ba", provider) + parallel("a", "a", provider) + plain
            before = copy.deepcopy(rows)
            report = check(rows, provider)
            # Check each side separately so reused IDs cannot mask a bad cut.
            legal = [i for i in range(len(rows) + 1)
                     if not codes(rows[:i], provider) and not codes(rows[i:], provider)]
            for start, stop in itertools.combinations(range(len(rows) + 1), 2):
                with self.subTest(provider=provider, start=start, stop=stop):
                    expected = max(i for i in legal if i <= start), min(i for i in legal if i >= stop)
                    lo, hi = report.expand_range(start, stop)
                    self.assertEqual((lo, hi), expected)
                    self.assertEqual(report.expand_range(lo, hi), expected)
                    self.assertFalse(codes(rows[lo:hi], provider))
                    self.assertFalse(codes(rows[:lo] + rows[hi:], provider))
            self.assertEqual(rows, before)

    def test_range_rejects_bad_input_before_planning(self):
        report = check(parallel("a", "a"), "openai")
        for bounds in ((-1, 1), (0, 3), (1, 1), (2, 1), (False, 1), (0, True), (0.0, 2), (1, None)):
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                report.expand_range(*bounds)
        with self.assertRaises(ValueError):
            check(parallel("a", ""), "openai").expand_range(0, 1)

    def test_hard_limit_matches_longest_valid_suffix(self):
        for provider in ("openai", "anthropic"):
            text = [{"role": "user", "content": "hi"}]
            rows = text + parallel("ab", "ba", provider) + text + parallel("c", "c", provider)
            report = check(rows, provider)
            for limit in range(len(rows) + 3):
                earliest = next(i for i in range(max(0, len(rows) - limit), len(rows) + 1)
                                if not check(rows[i:], provider).findings)
                self.assertEqual(report.at_most(limit), earliest)
            for limit in (-1, 1.5, False):
                with self.assertRaises(ValueError):
                    report.at_most(limit)
            with self.assertRaises(ValueError):
                check(parallel("a", "", provider), provider).at_most(0)

    def test_cli_retained_message_count(self):
        for cap, expected in [(0, "0 messages"), (2, "1 message"), (4, "4 messages")]:
            with self.subTest(cap=cap):
                p = subprocess.run([sys.executable, "toolturn.py", "openai",
                                    "examples/parallel.json", "--at-most", str(cap)],
                                   cwd=Path(__file__).parent, capture_output=True, text=True)
                self.assertEqual(p.returncode, 0)
                self.assertTrue(p.stdout.rstrip().endswith(f"({expected})"), p.stdout)

    def test_cli_hard_limit_and_minimum_are_mutually_exclusive(self):
        def run(*flags):
            return subprocess.run([sys.executable, "toolturn.py", "openai",
                                   "examples/parallel.json", "--json", *flags],
                                  cwd=Path(__file__).parent, capture_output=True)
        for limit, start in [(0, 5), (2, 4), (4, 1), (8, 0)]:
            completed = run("--at-most", str(limit))
            self.assertEqual(completed.returncode, 0)
            self.assertEqual(json.loads(completed.stdout)["start"], start)
        self.assertEqual(run("--keep", "2", "--at-most", "2").returncode, 2)
        self.assertEqual(run("--at-most", "-1").returncode, 2)

    def test_every_parallel_permutation_and_cut(self):
        for provider in ("openai", "anthropic"):
            for size in range(1, 6):
                ids = list(map(str, range(size)))
                for perm in itertools.permutations(ids):
                    group = parallel(ids, perm, provider)
                    text = [{"role": "user", "content": "hello"}]
                    rows = text + group + text + group
                    before = copy.deepcopy(rows)
                    report = check(rows, provider)
                    self.assertFalse(report.findings)
                    self.assertEqual(len(report.turns), 2)
                    self.assertEqual(report.turns[0].calls, size)
                    legal = [i for i in range(len(rows) + 1) if not codes(rows[i:], provider)]
                    for keep in range(len(rows) + 1):
                        expected = max(i for i in legal if i <= len(rows) - keep)
                        self.assertEqual(report.suffix(keep), expected)
                    self.assertEqual(rows, before)

    def test_result_order_and_positions(self):
        rows = parallel("ab", "bb")
        errors = check({"messages": rows}, "openai").findings
        self.assertEqual(errors[0].related, "/messages/1/tool_call_id")
        self.assertEqual(errors[1].path, "/messages/0/tool_calls/0/id")
        self.assertEqual(codes(rows), ["duplicate-result", "missing-result"])

    def test_missing_and_wrong_results(self):
        for provider in ("openai", "anthropic"):
            for actual, expected in [
                ("a", ["missing-result"]),
                ("ac", ["orphan-result", "missing-result"]),
                ("aba", ["duplicate-result"]),
            ]:
                self.assertEqual(codes(parallel("ab", actual, provider), provider), expected)
            self.assertEqual(codes(parallel("aa", "a", provider), provider), ["duplicate-call"])
            self.assertEqual(codes(parallel("a", "", provider)[:1], provider), ["missing-result"])

    def test_reused_id_across_a_developer_boundary(self):
        rows = (parallel("a", "a")
                + [{"role": "developer", "content": "Keep answers short."}]
                + parallel("a", "a") + parallel("a", "a"))
        report = check(rows, "openai")
        self.assertFalse(report.findings)
        # The developer message at index 2 can be kept or dropped on its own.
        # A cut inside any call/result pair must move to that pair's boundary.
        for size, soft_start, hard_start in [
            (6, 0, 2), (5, 2, 2), (4, 3, 3), (3, 3, 5), (1, 5, 7),
        ]:
            with self.subTest(size=size):
                self.assertEqual(report.suffix(size), soft_start)
                self.assertEqual(report.at_most(size), hard_start)

    def test_interleaving_is_not_a_match(self):
        for provider in ("anthropic", "openai"):
            rows = parallel("a", "a", provider)
            rows.insert(1, {"role": "user", "content": "wait"})
            self.assertEqual(codes(rows, provider), ["missing-result", "orphan-result"])

    def test_no_plan_if_invalid(self):
        with self.assertRaises(ValueError):
            check(parallel("a", ""), "openai").suffix(0)
        clean = check([], "openai")
        for invalid in (-1, True, 1.5, "a"):
            with self.assertRaises(ValueError):
                clean.suffix(invalid)
        self.assertEqual(clean.suffix(100), 0)

    def test_content_order(self):
        rows = parallel("a", "a", "anthropic")
        rows[1]["content"].append({"type": "text", "text": "go"})
        self.assertEqual(codes(rows, "anthropic"), [])
        rows[1]["content"].reverse()
        self.assertEqual(codes(rows, "anthropic"), ["result-after-content"])

    def test_image_and_tool_results_in_same_anthropic_turn(self):
        image = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": ""}}

        # Image after both tool results: valid pairing, and keeping only the final message pulls in the call.
        valid_rows = parallel("ab", "ba", "anthropic")
        valid_rows[1]["content"].append(image)
        valid_before = json.loads(json.dumps(valid_rows))
        valid_report = check(valid_rows, "anthropic")
        self.assertEqual([f.code for f in valid_report.findings], [])
        self.assertEqual(valid_report.suffix(1), 0)
        self.assertEqual(valid_rows, valid_before)

        # Image interleaved between tool results: result-after-content at /1/content/2 and suffix(1) refuses.
        bad_rows = parallel("ab", "ba", "anthropic")
        bad_rows[1]["content"].insert(1, image)
        bad_before = json.loads(json.dumps(bad_rows))
        bad_report = check(bad_rows, "anthropic")
        self.assertEqual([(f.code, f.path) for f in bad_report.findings],
                         [("result-after-content", "/1/content/2")])
        with self.assertRaises(ValueError):
            bad_report.suffix(1)
        self.assertEqual(bad_rows, bad_before)

    def test_dialects(self):
        async_rows = parallel("a", "a", "anthropic")
        async_rows[1]["content"][0]["status"] = "running"
        self.assertIn("unsupported-tool", codes(async_rows, "anthropic"))
        for provider, wrong in (("anthropic", "openai"), ("openai", "anthropic")):
            self.assertIn("wrong-dialect", codes(parallel("a", "a", provider), wrong))
        self.assertIn("unsupported-tool", codes([
            {"role": "assistant", "content": [{"type": "server_tool_use"}]}
        ], "anthropic"))

    def test_malformed_entries(self):
        for provider in ("openai", "anthropic"):
            self.assertEqual(codes([None, {}, {"role": 3}], provider), ["invalid-message"] * 3)
            for invalid in ([], {}, 3, " ", None):
                self.assertEqual(codes(parallel([invalid], [invalid], provider), provider),
                                 ["invalid-call", "invalid-result"])
        with self.assertRaises(ValueError):
            check({}, "openai")
        with self.assertRaises(ValueError):
            check([], "other")

    def test_cli_redaction(self):
        def run(data):
            return subprocess.run([sys.executable, "toolturn.py", "openai", "-", "--json",
                                   "--keep", "1"], input=data, capture_output=True,
                                  cwd=Path(__file__).parent)

        for data in [b'{', b'\xff', b'{"messages":[],"messages":[]}', b'[NaN]', b'{}']:
            p = run(data)
            self.assertEqual(p.returncode, 2)
            self.assertNotIn(b"Traceback", p.stderr)
        p = run(json.dumps(parallel(["secret-id"], [])).encode())
        self.assertEqual(p.returncode, 1)
        self.assertNotIn(b"secret-id", p.stdout + p.stderr)
        self.assertIsNone(json.loads(p.stdout)["start"])
        p = run(json.dumps(parallel("a", "a")).encode())
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["start"], 0)


if __name__ == "__main__":
    unittest.main()
