"""Offline contract for a history repairer. Run python -m unittest test_repair.

Pass verify_repair a function taking and returning OpenAI-style message lists.
Normalize synthetic cancellations to tool results with content "[cancelled]".
This example assumes one result per synchronous call and identical duplicates.
Never execute tools to fill gaps. All inputs and outputs here are synthetic.
"""

import unittest

from toolturn_contracts import (
    _calls as calls, _repair_cases as cases, _result as result, verify_repair,
)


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
