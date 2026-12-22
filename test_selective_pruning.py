"""Offline contract for removing one tool call from a particular OpenAI batch.

Run python -m unittest test_selective_pruning; replace prune_batch with a
local history editor with the same signature.
"""

import json
import unittest
from copy import deepcopy
from pathlib import Path

from toolturn import check


def _remove_call(message, call_id):
    return dict(message, tool_calls=[
        call for call in message["tool_calls"] if call["id"] != call_id
    ])


def prune_batch(messages, batch_index, call_id):
    """Remove one call and its matching result from a parallel batch.

    This example covers completed multi-call batches with separate tool
    messages, not removal of the final call or partially completed batches.
    """
    end = batch_index + 1
    while end < len(messages) and messages[end]["role"] == "tool":
        end += 1

    results = [
        result for result in messages[batch_index + 1:end]
        if result["tool_call_id"] != call_id
    ]
    return [
        *messages[:batch_index],
        _remove_call(messages[batch_index], call_id),
        *results,
        *messages[end:],
    ]


def _fixture(reverse):
    cases = json.loads(Path(__file__).with_name("pairing-cases.json").read_bytes())["cases"]
    first = deepcopy(next(
        case["request"]["messages"] for case in cases
        if case["id"] == "openai-parallel-reversed"
    ))
    question, calls, b, a, reply = first
    second_question = dict(deepcopy(question), content="Check again.")
    second_calls = deepcopy(calls)
    updated_a = dict(deepcopy(a), content="Updated value for A")
    updated_b = dict(deepcopy(b), content="Updated value for B")
    first_results = [b, a] if reverse else [a, b]
    second_results = [updated_a, updated_b] if reverse else [updated_b, updated_a]

    before = [
        question, calls, *first_results, reply,
        second_question, second_calls, *second_results,
    ]
    expected = [
        question, dict(calls, tool_calls=[deepcopy(calls["tool_calls"][1])]), b, reply,
        second_question, second_calls, *second_results,
    ]
    return before, deepcopy(expected)


def verify_pruning(candidate, reverse):
    """A candidate must preserve all unrelated messages and not edit its input."""
    before, expected = _fixture(reverse)
    original = deepcopy(before)
    if check(before, "openai").findings:
        raise AssertionError("invalid input fixture")
    actual = candidate(before, 1, "A")
    if before != original:
        raise AssertionError("candidate mutated its input")
    if actual != expected:
        raise AssertionError("candidate changed the wrong call, result or message")
    if check(actual, "openai").findings:
        raise AssertionError("invalid output pairing")


class SelectivePruningTests(unittest.TestCase):
    def test_your_history_editor(self):
        for reverse in (False, True):
            with self.subTest(reversed_results=reverse):
                verify_pruning(prune_batch, reverse)

    def test_global_id_filter_is_caught_even_if_pairs_still_match(self):
        def global_filter(messages, batch_index, call_id):
            return [
                _remove_call(message, call_id) if message.get("tool_calls") else message
                for message in messages
                if message.get("tool_call_id") != call_id
            ]

        for reverse in (False, True):
            with self.subTest(reversed_results=reverse):
                before, _ = _fixture(reverse)
                self.assertFalse(check(global_filter(before, 1, "A"), "openai").findings)
                with self.assertRaisesRegex(AssertionError, "changed the wrong"):
                    verify_pruning(global_filter, reverse)

    def test_result_order_assumption_is_caught(self):
        def positional_filter(messages, batch_index, call_id):
            # Incorrectly assumes the first result belongs to the first call.
            return [
                *messages[:batch_index],
                _remove_call(messages[batch_index], call_id),
                *messages[batch_index + 2:],
            ]

        verify_pruning(positional_filter, False)
        with self.assertRaisesRegex(AssertionError, "changed the wrong"):
            verify_pruning(positional_filter, True)

    def test_in_place_edit_is_caught(self):
        def mutating_editor(messages, batch_index, call_id):
            result = prune_batch(messages, batch_index, call_id)
            messages[:] = result
            return result

        with self.assertRaisesRegex(AssertionError, "mutated its input"):
            verify_pruning(mutating_editor, True)
