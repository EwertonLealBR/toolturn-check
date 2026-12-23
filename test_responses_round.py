"""Offline example for synchronous function calls in one completed response.

Run with: python -m unittest -v test_responses_round
Guide: https://developers.openai.com/api/docs/guides/function-calling
"""

from collections.abc import Mapping
from types import SimpleNamespace
import unittest

from toolturn import Finding, check


def _field(item, key):
    return item.get(key) if isinstance(item, Mapping) else getattr(item, key, None)


def check_round(output, results):
    """Check response.output against just the new function_call_output items.

    Pass [] for results if the loop stopped. Paths refer to {output, results}.
    Only IDs are checked. Preserve the original items for the actual request.
    """
    if not isinstance(output, list) or not isinstance(results, list):
        raise TypeError("expected output and results lists")

    calls = []
    messages = [{"role": "assistant", "tool_calls": calls}]
    paths = {None: None}
    for index, item in enumerate(output):
        kind = _field(item, "type")
        if kind in ("reasoning", "message"):
            continue
        if (kind != "function_call" or _field(item, "status") not in (None, "completed")
                or _field(item, "async") or _field(item, "async_")):
            raise ValueError(f"unsupported or unfinished item at /output/{index}")
        paths[f"/0/tool_calls/{len(calls)}/id"] = f"/output/{index}/call_id"
        calls.append({"id": _field(item, "call_id")})

    for index, item in enumerate(results):
        if (_field(item, "type") != "function_call_output"
                or _field(item, "status") not in (None, "completed")):
            raise ValueError(f"expected a finished function output at /results/{index}")
        paths[f"/{len(messages)}/tool_call_id"] = f"/results/{index}/call_id"
        messages.append({"role": "tool", "tool_call_id": _field(item, "call_id")})

    return tuple(Finding(f.code, paths[f.path], paths[f.related])
                 for f in check(messages, "openai").findings)


def _call(key):
    return SimpleNamespace(type="function_call", id="fc_" + key, call_id=key)


def _result(key):
    return {"type": "function_call_output", "call_id": key, "output": "ok"}


class ResponsesRound(unittest.TestCase):
    def test_second_response_can_request_another_function(self):
        self.assertEqual(check_round([_call("event")], [_result("event")]), ())
        second = [{"type": "reasoning"}, _call("cost")]
        self.assertEqual(check_round(second, []), (Finding("missing-result", "/output/1/call_id"),))
        self.assertEqual(check_round(second, [_result("cost")]), ())
        self.assertEqual(check_round([{"type": "message"}], []), ())

    def test_parallel_results_can_arrive_in_reverse_order(self):
        output = [_call("a"), {"type": "message"}, vars(_call("b"))]
        results = [_result("b"), _result("a")]
        self.assertEqual(check_round(output, results), ())
        self.assertEqual([r["call_id"] for r in results], ["b", "a"])

    def test_item_id_is_not_the_call_id(self):
        self.assertEqual(check_round([_call("a")], [_result("fc_a")]), (
            Finding("orphan-result", "/results/0/call_id"),
            Finding("missing-result", "/output/0/call_id"),
        ))

    def test_duplicate_paths_refer_to_original_positions(self):
        output = [{"type": "reasoning"}, _call("a"), _call("a")]
        self.assertEqual(check_round(output, [_result("a"), _result("a")]), (
            Finding("duplicate-call", "/output/2/call_id", "/output/1/call_id"),
            Finding("duplicate-result", "/results/1/call_id", "/results/0/call_id"),
        ))

    def test_resending_an_old_result_with_a_different_id(self):
        result = _result("a")
        self.assertEqual(check_round([_call("a")], [result]), ())
        self.assertEqual(check_round([_call("b")], [result, _result("b")]),
                         (Finding("orphan-result", "/results/0/call_id"),))
        self.assertEqual(check_round([], [result]), (Finding("orphan-result", "/results/0/call_id"),))

    def test_ids_are_scoped_to_the_given_round(self):
        self.assertEqual(check_round([_call("a")], [_result("a")]), ())
        self.assertEqual(check_round([_call("a")], []), (Finding("missing-result", "/output/0/call_id"),))

    def test_missing_ids_do_not_fall_back_to_item_ids(self):
        self.assertEqual(check_round([{"type": "function_call", "id": "x"}], [_result("")]), (
            Finding("invalid-call", "/output/0/call_id"),
            Finding("invalid-result", "/results/0/call_id"),
        ))

    def test_rejects_unknown_items_and_partial_calls_without_echoing_data(self):
        for output, results in [
            ([{"type": "other"}], []),
            ([{"type": "function_call", "status": "in_progress"}], []),
            ([{"type": "function_call", "async": True}], []),
            ([SimpleNamespace(type="function_call", async_=True)], []),
            ([], [{"type": "function_call_output", "status": "incomplete"}]),
            ([], [{"type": "message", "content": "private"}]),
        ]:
            with self.assertRaises(ValueError) as error:
                check_round(output, results)
            self.assertNotIn("private", str(error.exception))
        with self.assertRaises(TypeError):
            check_round({}, [])
