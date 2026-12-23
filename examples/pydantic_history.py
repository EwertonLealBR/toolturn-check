"""Offline example for toolturn-check 0.6.0 and Pydantic AI 2.57 / 2.83 / 2.84.

Run in an isolated test environment, without Python's -O flag. All data and
tools are synthetic. The approval in this example is for a local stub only.
"""
from copy import deepcopy
from importlib.metadata import version
import sys


def offline(event, args):
    if event == "socket.connect" and args[1][0] in ("127.0.0.1", "::1"):
        return  # asyncio's Windows wakeup socket
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
        raise AssertionError("unexpected external network access")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    sys.addaudithook(offline)

from pydantic_ai import Agent, DeferredToolRequests, DeferredToolResults
from pydantic_ai.capabilities import ProcessHistory
from pydantic_ai.messages import (
    ModelRequest, ModelResponse, UserPromptPart, TextPart, ToolCallPart, ToolReturnPart,
)
from pydantic_ai.models.function import FunctionModel
from toolturn_contracts import verify_turn_transform


def is_question(message):
    # The fixture has one user-prompt part per genuine question.
    return any(isinstance(part, UserPromptPart) for part in message.parts)


def run_case(mode, deferred):
    seen, tools, inputs = [], [], []

    def trim(messages):
        start = max(i for i, m in enumerate(messages) if is_question(m))
        current = messages[start:]
        if len(current) == 5:
            if mode in ("drop", "control"):
                return [current[0], *current[3:]]
            if mode == "rewrite":
                current[2].parts[0].content["value"].clear()
        return current

    def process(messages):
        inputs.append(len(messages))
        if mode == "control":
            return trim(messages)
        original = deepcopy(messages)
        try:
            return verify_turn_transform(trim, messages, is_user=is_question)
        finally:
            assert messages == original, "stored input changed"

    def respond(messages, info):
        pairs = [(p.part_kind, p.tool_call_id) for m in messages for p in m.parts
                 if isinstance(p, (ToolCallPart, ToolReturnPart))]
        seen.append(pairs)
        if len(seen) <= 2:
            name = "first" if len(seen) == 1 else "second"
            return ModelResponse(parts=[ToolCallPart(name, {}, tool_call_id=name)])
        return ModelResponse(parts=[TextPart("done")])

    agent = Agent(FunctionModel(respond), capabilities=[ProcessHistory(process)],
                  output_type=[str, DeferredToolRequests])

    @agent.tool_plain
    def first() -> dict[str, list[str]]:
        tools.append("first")
        return {"value": ["A"]}

    @agent.tool_plain(requires_approval=deferred)
    def second() -> str:
        tools.append("second")
        return "B"

    prior = [ModelRequest(parts=[UserPromptPart("older")]), ModelResponse(parts=[TextPart("done")])]
    original = deepcopy(prior)
    pair_a = [("tool-call", "first"), ("tool-return", "first")]
    pair_b = [("tool-call", "second"), ("tool-return", "second")]
    try:
        result = agent.run_sync("compare", message_history=prior)
        if deferred:
            assert isinstance(result.output, DeferredToolRequests)
            assert [p.tool_call_id for p in result.output.approvals] == ["second"]
            assert tools == ["first"]
            result = agent.run_sync(
                None, message_history=result.all_messages(),
                deferred_tool_results=DeferredToolResults(approvals={"second": True}),
            )
    except AssertionError as exc:
        if mode not in ("drop", "rewrite") or str(exc) != "expected unchanged active turn at the end":
            raise
        assert seen == [[], pair_a]
    else:
        assert mode in ("keep", "control") and result.output == "done"
        assert seen == [[], pair_a, pair_b if mode == "control" else pair_a + pair_b]
        assert len(result.all_messages()) == (4 if mode == "control" else 6)
    assert prior == original
    assert inputs == [3, 3, 5] and tools == ["first", "second"]
    print("deferred", deferred, mode, "model calls", len(seen), "tool runs", len(tools))


if __name__ == "__main__":
    print("Pydantic AI", version("pydantic-ai-slim"))
    for pause in (False, True):
        for case in ("keep", "control", "drop", "rewrite"):
            run_case(case, pause)
