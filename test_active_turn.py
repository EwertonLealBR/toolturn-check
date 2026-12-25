"""Offline contract for keeping one user request and all its tool rounds.

Run python -m unittest test_active_turn. The provider fixtures use plain
questions and dedicated results. Native messages use an explicit boundary.
"""
from copy import deepcopy
from dataclasses import dataclass
import json
import unittest

from toolturn import check
from toolturn_contracts import verify_active_turn, verify_turn_transform


def latest(messages):
    # These fixtures use strings for questions. Claude tool results
    # also have role=user, but their content is a list of blocks.
    start = max(i for i, m in enumerate(messages)
                if m["role"] == "user" and isinstance(m["content"], str))
    return messages[start:]


class ActiveTurnTests(unittest.TestCase):
    def test_plain_questions_and_dedicated_results(self):
        for provider in ("openai", "anthropic"):
            verify_active_turn(latest, provider)

    def test_pairing_and_last_message_can_both_survive_a_lost_round(self):
        for provider in ("openai", "anthropic"):
            def drop_first_round(messages):
                current = latest(messages)
                turns = check(current, provider).turns
                if len(turns) < 2:
                    return current
                result = [current[0], *current[turns[-1].start:]]
                self.assertEqual(result[-1], messages[-1])
                self.assertFalse(check(result, provider).findings)
                return result

            with self.assertRaisesRegex(AssertionError, "expected exactly the active turn"):
                verify_active_turn(drop_first_round, provider)


@dataclass
class Message:
    kind: str
    content: object


class NativeTurnTests(unittest.TestCase):
    def setUp(self):
        self.history = [
            Message("system", "policy"), Message("question", "old"),
            Message("reply", "earlier"), Message("question", "compare"),
            Message("call", "A"), Message("result", {"value": ["A"]}),
            Message("call", "B"), Message("result", {"value": ["B"]}),
        ]

    def verify(self, transform, history=None):
        return verify_turn_transform(
            transform, self.history if history is None else history,
            is_user=lambda m: m.kind == "question",
        )

    def test_partial_prefix_and_private_copy(self):
        def trim(messages):
            del messages[1:3]
            return messages

        original = deepcopy(self.history)
        actual = self.verify(trim)
        self.assertEqual(actual, original[:1] + original[3:])
        self.assertEqual(self.history, original)
        self.verify(lambda ms: ms)
        self.verify(lambda ms: ms[-1:], original[:4])

    def test_lost_reordered_or_extended_turn(self):
        for transform in (lambda ms: ms[:4] + ms[6:],
                          lambda ms: ms[:4] + ms[6:] + ms[4:6],
                          lambda ms: ms + [Message("reply", "extra")]):
            with self.subTest(transform=transform), self.assertRaises(AssertionError):
                self.verify(transform)

    def test_nested_edit_does_not_rewrite_the_reference(self):
        def rewrite(messages):
            messages[5].content["value"].clear()
            return messages

        with self.assertRaisesRegex(AssertionError, "active turn"):
            self.verify(rewrite)
        self.assertEqual(self.history[5].content, {"value": ["A"]})

    def test_session_reference_cannot_rewrite_expected_turn(self):
        for start in (3, 4):
            for key in (None, lambda m: m.content):
                with self.subTest(start=start, keyed=key is not None):
                    session = deepcopy(self.history[start:])

                    def transform(messages):
                        session[-1].content["value"].clear()
                        return session

                    with self.assertRaisesRegex(AssertionError, "unchanged"):
                        verify_turn_transform(
                            transform, session, is_user=lambda m: m.kind == "question",
                            message_key=key,
                        )

    def test_session_truncation_cannot_shorten_expected_turn(self):
        def transform(messages):
            self.history.pop()
            return self.history

        with self.assertRaisesRegex(AssertionError, "active turn"):
            self.verify(transform)

    def test_no_question_freezes_entire_history(self):
        remaining = self.history[4:]
        self.verify(lambda ms: ms, remaining)
        for transform in (lambda ms: ms[2:], lambda ms: self.history[:1] + ms):
            with self.subTest(transform=transform), self.assertRaises(AssertionError):
                self.verify(transform, remaining)

    def test_json_comparison_distinguishes_flags_and_numbers(self):
        def rewrite(messages):
            messages[-1]["payload"]["enabled"] = 1
            return messages

        def key(row):
            return json.dumps(row, sort_keys=True, allow_nan=False)

        question = {"role": "user", "content": "check"}
        reply = {"role": "result", "payload": {"enabled": True}}
        for rows in ([question, reply], [reply]):
            with self.subTest(size=len(rows)):
                def verify_json(transform):
                    return verify_turn_transform(
                        transform, rows, is_user=lambda m: m["role"] == "user",
                        message_key=key,
                    )

                with self.assertRaisesRegex(AssertionError, "unchanged"):
                    verify_json(rewrite)
                self.assertIs(rows[-1]["payload"]["enabled"], True)
                reordered = verify_json(
                    lambda ms: [dict(reversed(m.items())) for m in ms]
                )
                self.assertEqual(reordered, rows)

    def test_comparison_key_cannot_hide_missing_rows(self):
        with self.assertRaisesRegex(AssertionError, "unchanged"):
            verify_turn_transform(
                lambda ms: ms[-1:], self.history, is_user=lambda m: False,
                message_key=lambda m: "same",
            )

    def test_invalid_inputs_and_outputs(self):
        for bad in ([], None, ()):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify_turn_transform(self.fail, bad, is_user=self.fail)
        for transform in (lambda ms: [], tuple, lambda ms: None):
            with self.subTest(transform=transform), self.assertRaises(AssertionError):
                self.verify(transform)
