"""Check one compaction at a time, before rendering the summary.

Use synthetic Chat Completions rows. Capture the exact rows sent to the
summarizer and the retained history, with no overlap or new operations.
Callers must snapshot the input before any in-place edits. We only track
tool batches, not prose, the generated summary or assistant metadata.
"""

import json
import unittest
from copy import deepcopy

from toolturn import check


def _batches(messages, label):
    if not isinstance(messages, list):
        raise TypeError(f"{label}: pass a list of message dictionaries")
    report = check(messages, "openai")
    if report.findings:
        first = report.findings[0]
        raise AssertionError(f"{label}: {first.code} at {first.path}")
    for turn in report.turns:
        calls = messages[turn.start]["tool_calls"]
        results = messages[turn.start + 1:turn.stop]
        # Compare JSON, not Python values (True and 1 compare equal).
        yield json.dumps([calls, results], sort_keys=True, allow_nan=False)


def check_compaction(before, sent, kept, *, protected_rows=0):
    """Read the batches in order: fixed head, summarizer input, retained tail.

    Count the protected head in message rows. Include it in before and
    kept, never in sent. Use a fixed boundary outside any tool batch.
    """
    if type(protected_rows) is not int or protected_rows < 0:
        raise ValueError("protected_rows must be a non-negative integer")
    if protected_rows:
        if not isinstance(before, list) or not isinstance(kept, list):
            raise TypeError("pass lists of message dictionaries")
        if protected_rows > min(len(before), len(kept)):
            raise AssertionError("protected head is incomplete")
        head = list(_batches(before[:protected_rows], "protected input"))
        if head != list(_batches(kept[:protected_rows], "protected output")):
            raise AssertionError("protected batches changed")
        before, kept = before[protected_rows:], kept[protected_rows:]
    original = list(_batches(before, "input"))
    actual = list(_batches(sent, "summarizer")) + list(_batches(kept, "retained"))
    for i, (expected, observed) in enumerate(zip(original, actual)):
        if expected != observed:
            raise AssertionError(f"batch {i} changed or moved out of order")
    if len(original) != len(actual):
        raise AssertionError(f"expected {len(original)} batches, got {len(actual)}")


def batch(value):
    # Deliberately reuse IDs in later rounds. Results arrive in reverse.
    return [
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": key, "type": "function",
             "function": {"name": "lookup", "arguments": "{}"}}
            for key in ("a", "b")
        ]},
        {"role": "tool", "tool_call_id": "b", "content": value},
        {"role": "tool", "tool_call_id": "a", "content": "second"},
    ]


class CompactionTests(unittest.TestCase):
    def setUp(self):
        self.history = batch("old") + batch("middle") + batch("new")
        self.retained = deepcopy(self.history[3:])
        self.retained[0]["content"] = "Previous summary"
        check_compaction(self.history, self.history[:3], self.retained)

    def test_second_pass_can_keep_or_summarize_the_carrier(self):
        for cut in (0, 3, 6):
            with self.subTest(cut=cut):
                rows = deepcopy(self.retained)
                rows[0]["content"] = ""
                check_compaction(self.retained, rows[:cut], rows[cut:])

    def test_pairing_and_result_id_sets_miss_a_lost_round(self):
        before = self.retained
        kept = before[3:]
        self.assertFalse(check(kept, "openai").findings)

        def result_ids(rows):
            return {m["tool_call_id"] for m in rows if m["role"] == "tool"}

        self.assertEqual(result_ids(before), result_ids(kept))
        with self.assertRaisesRegex(AssertionError, "batch 0"):
            check_compaction(before, [], kept)

    def test_duplicate_and_missing_last_round(self):
        for kept in (self.retained[:3], self.retained + self.retained[3:]):
            with self.assertRaisesRegex(AssertionError, "expected 2 batches"):
                check_compaction(self.retained, [], kept)

    def test_cross_boundary_pair_is_invalid_even_if_concatenation_matches(self):
        with self.assertRaisesRegex(AssertionError, "summarizer: missing-result"):
            check_compaction(self.retained, self.retained[:2], self.retained[2:])

    def test_protected_head_stays_in_front_of_the_new_summary(self):
        head = [{"role": "system", "content": "test"}] + batch("pinned")
        before = head + self.retained
        sent, tail = self.retained[:3], self.retained[3:]
        check_compaction(before, sent, head + tail, protected_rows=len(head))
        # Concatenation alone would accept moving the pinned batch to the model.
        with self.assertRaisesRegex(AssertionError, "protected"):
            check_compaction(before, head, self.retained, protected_rows=len(head))
        with self.assertRaisesRegex(AssertionError, "incomplete"):
            check_compaction(before, head + sent, tail, protected_rows=len(head))
        with self.assertRaisesRegex(AssertionError, "protected"):
            check_compaction(before, [], head[:1] + self.retained, protected_rows=4)
        with self.assertRaisesRegex(AssertionError, "missing-result"):
            check_compaction(before, sent, head + tail, protected_rows=2)
        with self.assertRaises(ValueError):
            check_compaction(before, sent, head + tail, protected_rows=-1)

    def test_empty_history_and_invalid_inputs(self):
        check_compaction([], [], [])
        with self.assertRaises(TypeError):
            check_compaction({"messages": []}, [], [])
        with self.assertRaisesRegex(AssertionError, "retained: orphan-result"):
            check_compaction(self.retained, [], self.retained[1:])
        with self.assertRaisesRegex(AssertionError, "input: missing-result"):
            check_compaction(self.retained[:-1], [], [])

    def test_order_call_arguments_and_result_content_matter(self):
        for mode in ("order", "arguments", "content"):
            with self.subTest(mode=mode):
                changed = deepcopy(self.retained)
                if mode == "order":
                    changed = changed[3:] + changed[:3]
                elif mode == "arguments":
                    changed[0]["tool_calls"][0]["function"]["arguments"] = '{"n":1}'
                else:
                    changed[1]["content"] = "replaced"
                with self.assertRaisesRegex(AssertionError, "batch 0"):
                    check_compaction(self.retained, changed[:3], changed[3:])
