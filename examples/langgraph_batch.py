"""Optional local LangGraph example. Run python -m examples.langgraph_batch."""

import operator
import unittest
from typing import Annotated

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage, convert_to_openai_messages
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, ToolRuntime
from langgraph.types import Command, Overwrite, Send

from toolturn import check


class State(MessagesState):
    pending: Annotated[list[str], operator.add]


@tool
def preview(runtime: ToolRuntime):
    """Return a result and queue a synthetic attachment marker."""
    key = runtime.tool_call_id
    if not key:
        raise ValueError("Expected a call ID")
    return Command(update={
        "messages": [ToolMessage(content=f"result-{key}", tool_call_id=key)],
        "pending": [key],
    })


@tool
def lookup():
    """Return an ordinary tool result."""
    return "found"


def dispatch(state):
    return [Send("tools", [call]) for call in state["messages"][-1].tool_calls]


def flush(state):
    # A single join runs after all tools. Only this node drains pending markers.
    return {
        "messages": [HumanMessage(content=f"preview-{key}") for key in state["pending"]],
        "pending": Overwrite([]),
    }


def build(saver, *, split):
    graph = StateGraph(State)
    graph.add_node("tools", ToolNode([preview, lookup]))
    graph.add_node("flush", flush)
    if split:
        graph.add_conditional_edges(START, dispatch, ["tools"])
    else:
        graph.add_edge(START, "tools")
    graph.add_edge("tools", "flush")
    graph.add_edge("flush", END)
    return graph.compile(checkpointer=saver)


def request(order):
    return AIMessage(content="", tool_calls=[
        {"name": "lookup" if key == "B" else "preview", "args": {}, "id": key}
        for key in order
    ])


def findings(messages):
    wire = convert_to_openai_messages(messages)
    return [item.code for item in check(wire, "openai").findings]


class BatchTests(unittest.IsolatedAsyncioTestCase):
    def test_interleaved_control(self):
        messages = [request("AB"), ToolMessage(content="result-A", tool_call_id="A"),
                    HumanMessage(content="preview-A"), ToolMessage(content="found", tool_call_id="B")]
        self.assertEqual(findings(messages), ["missing-result", "orphan-result"])

    async def test_checkpoint(self):
        for split in (False, True):
            for order in ("AB", "BA", "ACB", "B", "A"):
                for use_async in (False, True):
                    with self.subTest(split=split, order=order, use_async=use_async):
                        await self.exercise(split, order, use_async)

    async def exercise(self, split, order, use_async):
        saver = InMemorySaver()
        config = {"configurable": {"thread_id": "synthetic"}}
        expected = []
        for keys in (order, "D"):
            # Recompile on the same thread. Old results and markers must survive once.
            graph = build(saver, split=split)
            start = {"messages": [HumanMessage(content="next"), request(keys)]}
            if use_async:
                result = await graph.ainvoke(start, config)
            else:
                result = graph.invoke(start, config)

            expected.extend([("human", None, "next"), ("ai", None, "")])
            expected.extend(("tool", k, "found" if k == "B" else f"result-{k}") for k in keys)
            expected.extend(("human", None, f"preview-{k}") for k in keys if k != "B")
            for state in (result, graph.get_state(config).values):
                self.assertEqual(state["pending"], [])
                messages = state["messages"]
                self.assertEqual(findings(messages), [])
                self.assertEqual(
                    [(m.type, getattr(m, "tool_call_id", None), m.content) for m in messages],
                    expected,
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
