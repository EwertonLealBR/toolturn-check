"""Did a completed turn survive storage? No SDK needed for the fixture tests.

Run python -m unittest -v test_pydantic_stream from the checkout.
With Pydantic AI 2.83 to 2.85, try python test_pydantic_stream.py --compare-reads.
For a new question, take a snapshot after draining the stream.

    from copy import deepcopy
    from test_pydantic_stream import assert_saved_turn

    async with agent.run_stream("Price?", message_history=prior) as stream:
        await stream.get_output()
        expected = deepcopy(stream.new_messages())
    saved = StoredRun(result=stream.result).model_dump_json()
    loaded = StoredRun.model_validate_json(saved)
    assert_saved_turn(expected, loaded.result.conversation.messages)

StoredRun is the wrapper in https://ai.pydantic.dev/message-history/
Keep the first read of stream.result outside the block when trimming
history. See https://github.com/pydantic/pydantic-ai/issues/19859
Use synthetic data. The ID projection is for tests only, never for replay.
"""
from types import SimpleNamespace as Obj
import unittest

from toolturn import check


def _parts(messages, label):
    rows = []
    parts = []
    for i, message in enumerate(messages):
        group = list(message.parts)
        kinds = {p.part_kind for p in group}
        if message.kind == "response" and kinds == {"tool-call"}:
            rows.append({"role": "assistant", "tool_calls": [{"id": p.tool_call_id} for p in group]})
        elif message.kind == "request" and kinds == {"tool-return"}:
            rows.extend({"role": "tool", "tool_call_id": p.tool_call_id} for p in group)
        elif message.kind == "request" and kinds == {"user-prompt"}:
            rows.append({"role": "user"})
        elif message.kind == "response" and kinds == {"text"}:
            rows.append({"role": "assistant"})
        else:
            raise ValueError(f"{label}: unsupported message at index {i}")
        parts.append(group)
    findings = check(rows, "openai").findings
    if findings:
        raise AssertionError(f"{label}: {findings[0].code}")
    return parts


def _same_number_types(a, b):
    """Native equality can hide True -> 1 or 1 -> 1.0 in JSON payloads."""
    if isinstance(a, (bool, int, float)) or isinstance(b, (bool, int, float)):
        return type(a) is type(b)
    if isinstance(a, dict) and isinstance(b, dict):
        return all(_same_number_types(a[key], b[key]) for key in a)
    if isinstance(a, list) and isinstance(b, list):
        return all(_same_number_types(x, y) for x, y in zip(a, b))
    return True


def _same_part(a, b):
    if a != b:
        return False
    field = {"tool-call": "args", "tool-return": "content"}.get(a.part_kind)
    return field is None or _same_number_types(getattr(a, field, None), getattr(b, field, None))


def _difference(expected, saved):
    """Return a content-free diagnostic, or None for the same turn."""
    for start in reversed(range(len(saved))):
        if saved[start][0].part_kind == "user-prompt":
            break
    else:
        return "no user prompt in restored history"
    actual = saved[start:]
    left = [part for group in expected for part in group]
    right = [part for group in actual for part in group]
    for i, (a, b) in enumerate(zip(left, right), 1):
        if not _same_part(a, b):
            return f"first difference at part {i}"
    if expected[-1][0].part_kind == "text" and len(left) - len(right) == len(expected[-1]):
        return "missing final text"
    if len(left) != len(right):
        return f"expected {len(left)} parts, got {len(right)}"
    if list(map(len, expected)) != list(map(len, actual)):
        return "same parts in different groups"
    return None


def assert_saved_turn(emitted, restored):
    """For a completed synchronous turn, require identical parts at the end.

    Use an independent copy of the emitted messages. Parts must compare
    equal after storage, including their metadata. For JSON tool arguments
    and returns, also check bool, int and float types. Older turns may be
    trimmed. Only single-kind messages in the four shapes above are supported.
    """
    expected = _parts(emitted, "emitted")
    if (len(expected) < 2 or expected[0][0].part_kind != "user-prompt"
            or any(group[0].part_kind == "user-prompt" for group in expected[1:])):
        raise ValueError("expected a question and a completed reply")
    saved = _parts(restored, "restored")
    detail = _difference(expected, saved)
    if detail is not None:
        raise AssertionError(f"restored: turn changed or incomplete ({detail})")


def _message(kind, part, *ids):
    return Obj(kind=kind, parts=[Obj(part_kind=part, tool_call_id=i) for i in ids])


class SavedTurn(unittest.TestCase):
    def setUp(self):
        self.ask = Obj(kind="request", parts=[Obj(part_kind="user-prompt", content="Price?")])
        self.reply = Obj(kind="response", parts=[Obj(part_kind="text", content="42")])
        self.calls = _message("response", "tool-call", "a", "b")
        self.returns = _message("request", "tool-return", "b", "a")

    def test_prior_history_can_differ(self):
        turn = [self.ask, self.calls, self.returns]
        assert_saved_turn(turn, [self.ask, self.reply, *turn])

    def test_lost_reply_or_whole_round_has_no_pairing_error(self):
        for turn in ([self.ask, self.reply], [self.ask, self.calls, self.returns]):
            with self.assertRaisesRegex(AssertionError, "turn changed"):
                assert_saved_turn(turn, [self.ask])

    def test_result_without_its_call(self):
        with self.assertRaisesRegex(AssertionError, "restored: orphan-result"):
            assert_saved_turn([self.ask, self.calls, self.returns], [self.ask, self.returns])

    def test_unsupported_parts_are_not_skipped(self):
        with self.assertRaises(ValueError):
            assert_saved_turn([self.ask, self.reply], [_message("request", "retry-prompt", "a")])

    def test_incomplete_baseline_cannot_validate_itself(self):
        for turn in ([], [self.ask], [self.ask, self.ask]):
            with self.assertRaises(ValueError):
                assert_saved_turn(turn, turn)
        with self.assertRaisesRegex(AssertionError, "emitted: missing-result"):
            assert_saved_turn([self.ask, self.calls], [self.ask, self.calls])

    def test_changed_text_does_not_appear_in_error(self):
        other = Obj(kind="response", parts=[Obj(part_kind="text", content="changed value")])
        with self.assertRaises(AssertionError) as caught:
            assert_saved_turn([self.ask, self.reply], [self.ask, other])
        self.assertNotIn("changed value", str(caught.exception))

    def test_json_type_changes_in_tool_payloads_are_not_equal(self):
        from copy import deepcopy
        turn = [self.ask, self.calls, self.returns, self.reply]
        self.calls.parts[0].args = {"flags": [False]}
        self.returns.parts[0].content = [{"private": True, "count": 1}]
        restored = deepcopy(turn)
        restored[2].parts[0].content = [{"count": 1, "private": True}]
        assert_saved_turn(turn, restored)

        for index, part, field, value in (
            (1, 2, "args", {"flags": [0]}),
            (2, 4, "content", [{"private": 1, "count": 1}]),
            (2, 4, "content", [{"private": True, "count": 1.0}]),
        ):
            with self.subTest(part=part, field=field):
                changed = deepcopy(restored)
                setattr(changed[index].parts[0], field, value)
                with self.assertRaisesRegex(AssertionError, f"first difference at part {part}") as err:
                    assert_saved_turn(turn, changed)
                self.assertNotIn("private", str(err.exception))

    def test_regrouped_returns_still_fail_in_either_direction(self):
        together = [self.ask, self.calls, self.returns, self.reply]
        separate = [Obj(kind="request", parts=[p]) for p in self.returns.parts]
        split = [self.ask, self.calls, *separate, self.reply]
        for before, after in ((together, split), (split, together)):
            with self.assertRaisesRegex(AssertionError, "same parts in different groups"):
                assert_saved_turn(before, [self.ask, self.reply, *after])
            with self.assertRaisesRegex(AssertionError, "missing final text"):
                assert_saved_turn(before, after[:-1])

    def test_missing_final_text_after_valid_tool_results(self):
        turn = [self.ask, self.calls, self.returns, self.reply]
        with self.assertRaisesRegex(AssertionError, "missing final text"):
            assert_saved_turn(turn, [self.ask, self.reply, *turn[:-1]])

    def test_changed_return_with_missing_text_is_not_only_a_missing_tail(self):
        turn = [self.ask, self.calls, self.returns, self.reply]
        changed = _message("request", "tool-return", "b", "a")
        changed.parts[0].content = "private"
        with self.assertRaisesRegex(AssertionError, r"first difference at part 4\)$"):
            assert_saved_turn(turn, [self.ask, self.calls, changed])

    def test_reordered_returns_are_not_just_regrouped(self):
        turn = [self.ask, self.calls, self.returns]
        with self.assertRaisesRegex(AssertionError, r"first difference at part 4\)$"):
            assert_saved_turn(turn, [self.ask, self.calls, _message("request", "tool-return", "a", "b")])

    def test_empty_history_and_extra_reply(self):
        turn = [self.ask, self.reply]
        with self.assertRaisesRegex(AssertionError, "no user prompt"):
            assert_saved_turn(turn, [])
        with self.assertRaisesRegex(AssertionError, "expected 2 parts, got 3"):
            assert_saved_turn(turn, [*turn, self.reply])


async def _compare_reads():
    """Vary first access, always save after the stream closes."""
    from copy import deepcopy
    from pydantic import BaseModel
    from pydantic_ai import Agent, AgentRunResult
    from pydantic_ai.capabilities import ProcessHistory
    from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart
    from pydantic_ai.models.function import DeltaToolCall, FunctionModel

    class Count(BaseModel):
        n: int

    async def run(structured, trim, early):
        output = Count if structured else str

        class StoredRun(BaseModel):
            result: AgentRunResult[output]

        async def answer(messages, info):
            if structured:
                name = info.output_tools[0].name
                yield {0: DeltaToolCall(name=name, json_args='{"n":1}', tool_call_id="a")}
            else:
                yield "answer"

        prior = [ModelRequest(parts=[UserPromptPart("old")]), ModelResponse(parts=[TextPart("past")])]
        caps = [ProcessHistory(lambda messages: messages[-1:])] if trim else []
        agent = Agent(FunctionModel(stream_function=answer), capabilities=caps, output_type=output)
        async with agent.run_stream("now", message_history=prior) as stream:
            await stream.get_output()
            expected = deepcopy(stream.new_messages())
            if early:
                _ = stream.result
        saved = StoredRun(result=stream.result).model_dump_json()
        restored = StoredRun.model_validate_json(saved).result.conversation.messages
        try:
            assert_saved_turn(expected, restored)
        except AssertionError as error:
            return str(error)
        return "ok"

    failed = False
    print("output history first-read check")
    for structured in (False, True):
        for trim in (False, True):
            for early in (False, True):
                result = await run(structured, trim, early)
                print("structured" if structured else "text", "trim" if trim else "full",
                      "inside" if early else "after", result)
                failed |= result != "ok"
    return int(failed)


if __name__ == "__main__":
    import sys

    if len(sys.argv) == 1:
        unittest.main()
    if sys.argv[1:] != ["--compare-reads"]:
        print("usage: python test_pydantic_stream.py [--compare-reads]", file=sys.stderr)
        sys.exit(2)
    import asyncio

    try:
        sys.exit(asyncio.run(_compare_reads()))
    except ImportError:
        print("This comparison needs pydantic-ai-slim (tested with 2.83 to 2.85).", file=sys.stderr)
        sys.exit(2)
