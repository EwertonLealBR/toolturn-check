"""Offline example for synchronous function and custom tool calls in one completed response.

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
    """Check response.output against just the new results for this round.

    Pass [] for results if the loop stopped. Paths refer to {output, results}.
    Check IDs first, then output types when pairing is unambiguous. Preserve the original items for the actual request.
    """
    if not isinstance(output, list) or not isinstance(results, list):
        raise TypeError("expected output and results lists")

    calls = []
    expected = {}
    messages = [{"role": "assistant", "tool_calls": calls}]
    paths = {None: None}
    for index, item in enumerate(output):
        kind = _field(item, "type")
        if kind in ("reasoning", "message"):
            continue
        if (kind not in ("function_call", "custom_tool_call")
                or _field(item, "status") not in (None, "completed")
                or _field(item, "async") or _field(item, "async_")):
            raise ValueError(f"unsupported or unfinished item at /output/{index}")
        paths[f"/0/tool_calls/{len(calls)}/id"] = f"/output/{index}/call_id"
        key = _field(item, "call_id")
        calls.append({"id": key})
        if isinstance(key, str):
            expected[key] = (kind + "_output", index)

    for index, item in enumerate(results):
        if (_field(item, "type") not in ("function_call_output", "custom_tool_call_output")
                or _field(item, "status") not in (None, "completed")):
            raise ValueError(f"expected a finished tool output at /results/{index}")
        paths[f"/{len(messages)}/tool_call_id"] = f"/results/{index}/call_id"
        messages.append({"role": "tool", "tool_call_id": _field(item, "call_id")})

    findings = check(messages, "openai").findings
    if findings:
        return tuple(Finding(f.code, paths[f.path], paths[f.related]) for f in findings)

    mismatches = []
    for index, item in enumerate(results):
        output_type, call_index = expected[messages[index + 1]["tool_call_id"]]
        if _field(item, "type") != output_type:
            mismatches.append(Finding("wrong-output-type", f"/results/{index}/type",
                                      f"/output/{call_index}/type"))
    return tuple(mismatches)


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

    def test_custom_and_function_results_may_arrive_in_reverse_order(self):
        call = SimpleNamespace(type="custom_tool_call", id="ctc_1", call_id="a", async_=False)
        output = [call, {"type": "reasoning"}, _call("b")]
        result = {"type": "custom_tool_call_output", "call_id": "a", "output": "private"}
        self.assertEqual(check_round(output, [_result("b"), result]), ())
        self.assertEqual(check_round(output, [_result("b")]),
                         (Finding("missing-result", "/output/0/call_id"),))
        self.assertEqual(check_round([], [result]), (Finding("orphan-result", "/results/0/call_id"),))

    def test_correct_ids_can_hide_swapped_output_types(self):
        output = [{"type": "reasoning"}, {"type": "custom_tool_call", "call_id": "a"}, _call("b")]
        results = [SimpleNamespace(type="custom_tool_call_output", call_id="b"), _result("a")]
        self.assertEqual(check_round(output, results), (
            Finding("wrong-output-type", "/results/0/type", "/output/2/type"),
            Finding("wrong-output-type", "/results/1/type", "/output/1/type"),
        ))

    def test_shortening_ids_can_make_a_mixed_batch_ambiguous(self):
        prefix = "call_" + "a" * 59
        output = [_call(prefix + "1"), {"type": "custom_tool_call", "call_id": prefix + "2"}]
        results = [{"type": "custom_tool_call_output", "call_id": prefix + "2"}, _result(prefix + "1")]
        self.assertEqual(check_round(output, results), ())
        output[0].call_id = output[1]["call_id"] = prefix
        results[0]["call_id"] = results[1]["call_id"] = prefix
        self.assertEqual(check_round(output, results), (
            Finding("duplicate-call", "/output/1/call_id", "/output/0/call_id"),
            Finding("duplicate-result", "/results/1/call_id", "/results/0/call_id"),
        ))

    def test_custom_items_reject_async_and_unfinished_results(self):
        for call in ({"type": "custom_tool_call", "async": True},
                     SimpleNamespace(type="custom_tool_call", async_=True)):
            with self.assertRaisesRegex(ValueError, "/output/0"):
                check_round([call], [])
        with self.assertRaisesRegex(ValueError, "/results/0"):
            check_round([], [{"type": "custom_tool_call_output", "status": "incomplete"}])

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
