"""Offline contract for keeping one user request and all its tool rounds.

Run python -m unittest test_active_turn. Only the synthetic inputs below
are in scope: plain questions, dedicated tool results and no system prompt.
For mixed user text and results, keep the application's own turn boundary.
"""
import unittest

from toolturn import check
from toolturn_contracts import verify_active_turn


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
