"""Did a completed turn survive storage? No SDK needed for the fixture tests.

Run python -m unittest -v test_pydantic_stream from the checkout.
For Pydantic AI 2.83 and 2.84, take a snapshot after draining the stream.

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


def assert_saved_turn(emitted, restored):
    """For a completed synchronous turn, require identical parts at the end.

    Use an independent copy of the emitted messages. Parts must compare
    equal after storage, including their metadata. Older turns may be
    trimmed. Only single-kind messages in the four shapes above are supported.
    """
    expected = _parts(emitted, "emitted")
    if (len(expected) < 2 or expected[0][0].part_kind != "user-prompt"
            or any(group[0].part_kind == "user-prompt" for group in expected[1:])):
        raise ValueError("expected a question and a completed reply")
    saved = _parts(restored, "restored")
    if saved[-len(expected):] != expected:
        raise AssertionError("restored: turn changed or incomplete")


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
