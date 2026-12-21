"""Offline contract for keeping one user request and all its tool rounds.

Run python -m unittest test_active_turn. Only the synthetic inputs below
are in scope: plain questions, dedicated tool results and no system prompt.
For mixed user text and results, keep the application's own turn boundary.
"""
import unittest
from copy import deepcopy
from itertools import product

from toolturn import check


def batch(provider, ids):
    if provider == "openai":
        calls = [{"id": i, "type": "function",
                  "function": {"name": "lookup", "arguments": "{}"}} for i in ids]
        return [
            {"role": "assistant", "content": None, "tool_calls": calls},
            *[{"role": "tool", "tool_call_id": i, "content": "value " + i}
              for i in reversed(ids)],
        ]
    return [
        {"role": "assistant", "content": [
            {"type": "tool_use", "id": i, "name": "lookup", "input": {}} for i in ids
        ]},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": i, "content": "value " + i}
            for i in reversed(ids)
        ]},
    ]


def verify_active_turn(candidate, provider):
    """Check an adapter taking a message list and returning only the current turn."""
    if provider not in ("openai", "anthropic"):
        raise ValueError("unknown provider")
    previous = [{"role": "user", "content": "Earlier question"},
                *batch(provider, ["old"]),
                {"role": "assistant", "content": "Done"}]
    for widths in ((), (1,), *product((1, 2), repeat=2)):
        current = [{"role": "user", "content": "Compare the options"}]
        for prefix, width in zip("AB", widths):
            current.extend(batch(provider, [prefix + str(i) for i in range(width)]))
        for older in ([], previous):
            original = older + current
            messages = deepcopy(original)
            result = candidate(messages)
            label = f"{provider} previous={bool(older)} widths={widths}"
            if messages != original:
                raise AssertionError(f"{label}: mutated input")
            if not isinstance(result, list) or check(result, provider).findings:
                raise AssertionError(f"{label}: invalid pairing")
            if result != current:
                raise AssertionError(f"{label}: expected exactly the active turn")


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
