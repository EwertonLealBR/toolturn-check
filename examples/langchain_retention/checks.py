"""Run with python -m unittest -v from the example directory."""
from copy import deepcopy
import json
from itertools import permutations, product
from unittest import TestCase

from langchain_core.messages import (
    AIMessage, AIMessageChunk, HumanMessage, SystemMessage, ToolMessage, trim_messages,
    messages_from_dict, messages_to_dict,
)
from langchain_core.messages.utils import count_tokens_approximately
from retention import InsufficientBudget, cutoff


def batch(order):
    return [AIMessage("", tool_calls=[
        dict(name="lookup", args={"city": k}, id=k) for k in sorted(order)
    ]), *[ToolMessage(k, tool_call_id=k, artifact={"extra": [k]}) for k in order]]


class RetentionTests(TestCase):
    def setUp(self):
        self.rows = [SystemMessage("units"), HumanMessage("compare"),
                     *batch("BA"), AIMessage("done")]

    def test_native_controls(self):
        options = dict(include_system=True, max_tokens=3, token_counter=len)
        partial = trim_messages(self.rows, **options)
        self.assertEqual([m.type for m in partial], ["system", "tool", "ai"])
        self.assertEqual(trim_messages(self.rows, start_on="human", **options), self.rows[:1])
        with self.assertRaises(InsufficientBudget):
            cutoff(self.rows, 3)
        self.assertEqual(cutoff(self.rows, 3, whole_turn=False), 5)
        self.assertEqual(cutoff(self.rows, 6), 1)

    def test_estimator_includes_system_and_prefix_does_not_mutate(self):
        history = self.rows[:1] + [HumanMessage("old " * 100), AIMessage("old")] + self.rows[1:]
        before = deepcopy(history)
        limit = count_tokens_approximately(self.rows)
        self.assertEqual(cutoff(history, limit, count=count_tokens_approximately), 3)
        with self.assertRaises(InsufficientBudget):
            cutoff(history, limit - 1, count=count_tokens_approximately)
        self.assertEqual(before, history)

    def test_native_json_round_trip_with_reused_calls_and_reversed_results(self):
        history = self.rows[:1] + [HumanMessage("old"), *batch("A")] + self.rows[1:]
        for i, m in enumerate(history):
            m.id = f"m-{i}"
        history[3].artifact = {"extra": ["old A"]}
        history[-2].artifact = {"extra": ["fresh A"]}
        encoded = json.dumps(messages_to_dict(history))
        restored = messages_from_dict(json.loads(encoded))
        self.assertEqual(restored, history)
        start = cutoff(restored, 6)
        self.assertEqual(start, 4)
        retained = restored[:1] + restored[start:]
        self.assertEqual([m.id for m in retained], ["m-0", "m-4", "m-5", "m-6", "m-7", "m-8"])
        self.assertEqual([m.tool_call_id for m in retained if isinstance(m, ToolMessage)], ["B", "A"])
        self.assertEqual(retained[-2].artifact, {"extra": ["fresh A"]})
        self.assertEqual(restored, history)

    def test_cost_can_increase_when_one_more_message_is_removed(self):
        messages = [HumanMessage("a"), HumanMessage("b"), HumanMessage("c")]
        def cost(rows):
            return {3: 8, 2: 2, 1: 9}[len(rows)]
        self.assertEqual(cutoff(messages, 2, count=cost), 1)

    def test_pairing_error_in_discarded_prefix_is_not_silently_hidden(self):
        cases = [
            ("missing-result", batch("A")[:-1]),
            ("orphan-result", [ToolMessage("secret", tool_call_id="X")]),
            ("duplicate-call", batch("AA")),
            ("duplicate-result", [*batch("A"), ToolMessage("twice", tool_call_id="A")]),
        ]
        for code, rows in cases:
            for counter in (len, lambda messages: len(messages)):
                with self.subTest(code=code, builtin=counter is len):
                    with self.assertRaisesRegex(ValueError, f"^{code} at /") as error:
                        cutoff([*rows, HumanMessage("latest")], 1, count=counter)
                    self.assertNotIn("secret", str(error.exception))

    def test_reject_unsupported_inputs(self):
        for bad in [
            {"role": "user", "content": "wrong format"},
            SystemMessage("late"), AIMessageChunk("partial"),
            AIMessage([{"type": "text", "text": "block"}]),
            AIMessage("", invalid_tool_calls=[dict(name="lookup", args="{", id="C", error="bad")]),
            AIMessage("", additional_kwargs={"function_call": {"name": "old"}}),
        ]:
            with self.assertRaisesRegex(ValueError, "at 1"):
                cutoff([HumanMessage("q"), bad], 2)
        bad = batch("A")
        bad[0].additional_kwargs["tool_calls"] = [{"id": "B"}]
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            cutoff(bad, 2)
        for n in (-1, 1.5, False):
            with self.assertRaisesRegex(ValueError, "limit"):
                cutoff(self.rows, n)
            with self.assertRaisesRegex(ValueError, "counter"):
                cutoff(self.rows, 6, count=lambda rows: n)
        for rows in ([], [SystemMessage("only")], batch("AB")):
            with self.assertRaises(InsufficientBudget):
                cutoff(rows, 6)

    def test_every_budget_against_boundaries_known_at_construction(self):
        # Generate groups before flattening. No toolturn methods in the oracle.
        orders = ["".join(order) for n in range(1, 4) for order in permutations("ABC"[:n])]
        for pinned, old, first, second in product([0, 1], [0, 1], orders, orders):
            turns = ([[[HumanMessage("old")], batch("A"), [AIMessage("old")]]] if old else [])
            turns.append([[HumanMessage("compare")], batch(first), batch(second), [AIMessage("end")]])
            rows = [SystemMessage("units")] if pinned else []
            starts, questions = [], []
            for turn in turns:
                questions.append(len(rows))
                for group in turn:
                    starts.append(len(rows))
                    rows.extend(group)
            before = deepcopy(rows)
            for whole, valid in [(True, questions), (False, starts)]:
                for limit in range(len(rows) + 2):
                    expected = next((i for i in valid if pinned + len(rows) - i <= limit), None)
                    for counter in (len, lambda native: len(native)):
                        if expected is None:
                            with self.assertRaises(InsufficientBudget):
                                cutoff(rows, limit, count=counter, whole_turn=whole)
                        else:
                            self.assertEqual(cutoff(rows, limit, count=counter, whole_turn=whole), expected)
            self.assertEqual(rows, before)
