"""Check a synthetic Chat Completions batch after an adapter rewrites its IDs.

Use distinct markers because the tool name alone cannot tell two lookups apart.
Run python -m unittest -v test_id_rewrite from the source checkout.
"""

import json
import unittest
from itertools import permutations

from toolturn import check


def batch(sources, replies):
    calls = [
        {"id": source, "type": "function", "function": {
            "name": "lookup", "arguments": json.dumps({"source": source}),
        }}
        for source in sources
    ]
    results = [
        {"role": "tool", "tool_call_id": source, "content": "answer:" + source}
        for source in replies
    ]
    return [{"role": "assistant", "tool_calls": calls}, *results]


def verify_batch(messages, sources):
    """Check one complete batch with distinct synthetic sources, in any order."""
    findings = check(messages, "openai").findings
    if findings:
        raise AssertionError(f"{findings[0].code} at {findings[0].path}")
    if not sources or len(messages) != len(sources) + 1 or messages[0]["role"] != "assistant":
        raise AssertionError("expected one assistant message and all replies")
    calls = messages[0].get("tool_calls", [])
    if len(calls) != len(sources) or any(m["role"] != "tool" for m in messages[1:]):
        raise AssertionError("expected one tool message per lookup")
    results = {m["tool_call_id"]: m["content"] for m in messages[1:]}
    remaining = set(sources)
    for call in calls:
        fn = call["function"]
        try:
            args = json.loads(fn["arguments"])
        except (KeyError, TypeError, ValueError):
            raise AssertionError("invalid lookup arguments") from None
        if not isinstance(args, dict) or set(args) != {"source"} or not isinstance(args["source"], str):
            raise AssertionError("unexpected lookup arguments")
        source = args["source"]
        if fn["name"] != "lookup" or source not in remaining:
            raise AssertionError("unexpected or repeated lookup")
        remaining.remove(source)
        if results[call["id"]] != "answer:" + source:
            raise AssertionError("wrong result owner")


def verify_reply_recovery(convert):
    """Exercise adapters that promise to recover one missing result ID.

    Pass a fresh internal batch to convert, never to a provider. The output
    must be a complete Chat Completions batch. Reordering and new IDs are OK.
    """
    checked = 0
    for count in (2, 3):
        sources = ("west", "east", "north")[:count]
        ids = dict(zip(sources, ("call_72", "call_19", "call_51")))
        for order in permutations(sources):
            for missing in (None, *range(count)):
                messages = batch(sources, order)
                for call in messages[0]["tool_calls"]:
                    call["id"] = ids[call["id"]]
                for reply in messages[1:]:
                    reply["tool_call_id"] = ids[reply["tool_call_id"]]
                if missing is not None:
                    del messages[missing + 1]["tool_call_id"]
                outgoing = convert(messages)
                try:
                    verify_batch(outgoing, sources)
                except AssertionError as exc:
                    label = f"replies={order}, missing_position={missing}"
                    raise AssertionError(f"{label}: {exc}") from exc
                checked += 1
    return checked


class ReplyRecoveryTests(unittest.TestCase):
    def test_remaining_id_after_reserving_explicit_replies(self):
        def recover(messages):
            calls = {call["id"] for call in messages[0]["tool_calls"]}
            used = {m.get("tool_call_id") for m in messages[1:]}
            for reply in messages[1:]:
                if "tool_call_id" not in reply:
                    (reply["tool_call_id"],) = calls - used
            return [messages[0], *reversed(messages[1:])]

        self.assertEqual(verify_reply_recovery(recover), 30)

    def test_first_free_id_can_steal_a_later_reply(self):
        def first_free(messages):
            free = [call["id"] for call in messages[0]["tool_calls"]]
            for reply in messages[1:]:
                if reply.get("tool_call_id") not in free:
                    reply["tool_call_id"] = free[0]
                free.remove(reply["tool_call_id"])
            self.assertFalse(check(messages, "openai").findings)
            return messages

        with self.assertRaisesRegex(AssertionError, "missing_position=0: wrong result owner"):
            verify_reply_recovery(first_free)

    def test_unrepaired_history_is_rejected(self):
        with self.assertRaisesRegex(AssertionError, "missing_position=0: invalid-result"):
            verify_reply_recovery(lambda rows: rows)


class RewriteTests(unittest.TestCase):
    sources = ("lookup_shared_1", "lookup_shared_2", "ready0003")

    def test_rewrite_keeps_each_answer_in_any_delivery_order(self):
        for calls in permutations(self.sources):
            for replies in permutations(self.sources):
                messages = batch(calls, replies)
                # Replace this mapping with the adapter under test.
                ids = dict(zip(calls, ("new000001", "new000002", "new000003")))
                for call in messages[0]["tool_calls"]:
                    call["id"] = ids[call["id"]]
                for reply in messages[1:]:
                    reply["tool_call_id"] = ids[reply["tool_call_id"]]
                verify_batch(messages, self.sources)

    def test_changed_lookup_arguments_do_not_pass_as_a_rewrite(self):
        messages = batch(self.sources, self.sources)
        fn = messages[0]["tool_calls"][0]["function"]
        original = json.loads(fn["arguments"])
        fn["arguments"] = json.dumps(original, indent=2)
        verify_batch(messages, self.sources)
        for changed in ({**original, "limit": 1}, {}, [], {"source": []}):
            fn["arguments"] = json.dumps(changed)
            with self.assertRaisesRegex(AssertionError, "lookup arguments"):
                verify_batch(messages, self.sources)

    def test_malformed_arguments_report_the_case_without_showing_data(self):
        def corrupt(messages):
            messages[0]["tool_calls"][0]["function"]["arguments"] = "private"
            return messages

        with self.assertRaisesRegex(AssertionError, "missing_position=None: invalid lookup arguments") as error:
            verify_reply_recovery(corrupt)
        self.assertNotIn("private", str(error.exception))

    def test_shared_prefix_loses_a_call(self):
        messages = batch(self.sources, self.sources)
        for call in messages[0]["tool_calls"]:
            call["id"] = call["id"][:9]
        for reply in messages[1:]:
            reply["tool_call_id"] = reply["tool_call_id"][:9]
        with self.assertRaisesRegex(AssertionError, "duplicate-call"):
            verify_batch(messages, self.sources)

    def test_pairing_alone_accepts_swapped_results(self):
        messages = batch(self.sources, reversed(self.sources))
        a, b = messages[1:3]
        a["tool_call_id"], b["tool_call_id"] = b["tool_call_id"], a["tool_call_id"]
        self.assertFalse(check(messages, "openai").findings)
        with self.assertRaisesRegex(AssertionError, "wrong result owner"):
            verify_batch(messages, self.sources)

    def test_dropping_a_whole_pair_is_not_a_valid_rewrite(self):
        messages = batch(self.sources, self.sources)
        messages[0]["tool_calls"].pop()
        messages.pop()
        self.assertFalse(check(messages, "openai").findings)
        with self.assertRaisesRegex(AssertionError, "all replies"):
            verify_batch(messages, self.sources)
