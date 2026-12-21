"""Offline contract for a history repairer. Run python -m unittest test_repair.

Pass verify_repair a function taking and returning OpenAI-style message lists.
Normalize synthetic cancellations to tool results with content "[cancelled]".
This example assumes one result per synchronous call and identical duplicates.
Never execute tools to fill gaps. All inputs and outputs here are synthetic.
"""

import unittest
from copy import deepcopy

from toolturn import check


def calls(*ids):
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": key, "type": "function", "function": {"name": "lookup", "arguments": "{}"}}
        for key in ids
    ]}


def result(key, content):
    return {"role": "tool", "tool_call_id": key, "content": content}


def cases():
    """Yield (name, input, acceptable outputs). Real results keep their order."""
    user = {"role": "user", "content": "Try again."}
    a, ab = calls("A"), calls("A", "B")
    first, second = result("A", "first"), result("A", "second")
    b, cancel = result("B", "value B"), result("A", "[cancelled]")

    yield "parallel", [user, ab, b, first], [[user, ab, b, first]]
    yield "duplicate", [user, ab, b, b], [[user, ab, cancel, b], [user, ab, b, cancel]]
    yield "early", [first, user, a], [[user, a, cancel]]
    yield "reused", [a, user, a, second], [[a, cancel, user, a, second]]
    yield "balanced", [ab, b, first, first, user, a], [[ab, b, first, user, a, cancel]]
    yield "complete", [a, first, user, a, second], [[a, first, user, a, second]]


def verify_repair(candidate):
    """Check preservation, pairing and stability on a second pass."""
    for name, original, expected in cases():
        current = original
        for attempt in (1, 2):
            # Each occurrence is a separate object, even for identical results.
            messages = [deepcopy(message) for message in current]
            output = candidate(messages)
            label = f"{name} pass {attempt}"
            if messages != current:
                raise AssertionError(f"{label}: mutated input")
            if not isinstance(output, list) or check(output, "openai").findings:
                raise AssertionError(f"{label}: invalid pairing")
            if output not in expected:
                raise AssertionError(f"{label}: wrong messages or content")
            if attempt == 2 and output != current:
                raise AssertionError(f"{label}: unstable repair")
            current = deepcopy(output)


class RepairContract(unittest.TestCase):
    def test_accepted_orders(self):
        for index in (0, -1):
            def lookup(messages):
                for _, original, expected in cases():
                    if messages == original:
                        return expected[index]
                return messages

            verify_repair(lookup)

    def test_losing_a_result_can_still_pass_pairing(self):
        def discard(messages):
            if messages[-2:] == [result("B", "value B")] * 2:
                return messages[:2] + [result(key, "[cancelled]") for key in "AB"]
            return messages

        with self.assertRaisesRegex(AssertionError, "duplicate pass 1: wrong messages"):
            verify_repair(discard)

    def test_rejects_incomplete_repairs(self):
        with self.assertRaisesRegex(AssertionError, "duplicate pass 1: invalid pairing"):
            verify_repair(lambda messages: messages)

    def test_rejects_mutation_and_unstable_order(self):
        def mutate(messages):
            return [messages.pop()]

        with self.assertRaisesRegex(AssertionError, "parallel pass 1: mutated input"):
            verify_repair(mutate)

        def flip(messages):
            if len(messages) == 4 and messages[1] == calls("A", "B"):
                b, cancel = result("B", "value B"), result("A", "[cancelled]")
                if messages[-2:] == [b, b]:
                    return messages[:2] + [cancel, b]
                if messages[-2:] == [cancel, b]:
                    return messages[:2] + [b, cancel]
            return messages

        with self.assertRaisesRegex(AssertionError, "duplicate pass 2: unstable repair"):
            verify_repair(flip)
