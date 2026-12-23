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
        source = json.loads(fn["arguments"])["source"]
        if fn["name"] != "lookup" or source not in remaining:
            raise AssertionError("unexpected or repeated lookup")
        remaining.remove(source)
        if results[call["id"]] != "answer:" + source:
            raise AssertionError("wrong result owner")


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
