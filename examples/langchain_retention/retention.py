"""Optional LangChain Core 1.9.6 example using toolturn-check 0.5.0 or 0.6.0rc1.

Only complete synchronous tool exchanges and text content are supported.
No model, database, history store or provider credentials are needed.
"""
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from toolturn import check


class InsufficientBudget(ValueError):
    """No eligible suffix fits together with the pinned system message."""


def _project(messages):
    # Keep one row per original object. Do not serialize prompts, arguments or artifacts.
    for pos, msg in enumerate(messages):
        if type(msg) not in (SystemMessage, HumanMessage, AIMessage, ToolMessage):
            raise ValueError(f"unsupported message type at {pos}")
        if not isinstance(msg.content, str):
            raise ValueError(f"expected text content at {pos}")
        if msg.additional_kwargs.get("function_call") is not None:
            raise ValueError(f"legacy function call at {pos}")
        raw = msg.additional_kwargs.get("tool_calls")
        if raw is not None:
            if (type(msg) is not AIMessage or not isinstance(raw, list)
                    or any(not isinstance(c, dict) for c in raw)
                    or [c.get("id") for c in raw] != [c.get("id") for c in msg.tool_calls]):
                raise ValueError(f"inconsistent tool metadata at {pos}")
        if type(msg) is AIMessage:
            if msg.invalid_tool_calls:
                raise ValueError(f"unparsed tool calls at {pos}")
            yield {"role": "assistant", "tool_calls": [{"id": c.get("id")} for c in msg.tool_calls]}
        elif type(msg) is ToolMessage:
            yield {"role": "tool", "tool_call_id": msg.tool_call_id}
        elif type(msg) is HumanMessage:
            yield {"role": "user"}
        elif type(msg) is SystemMessage and pos == 0:
            yield {"role": "system"}
        else:
            raise ValueError(f"unexpected system message at {pos}")


def cutoff(messages, limit, *, count=len, whole_turn=True):
    """Return the earliest eligible start index in the ORIGINAL list.

    Always pin an initial system message. Keep at least one other message.
    With whole_turn=True start at a human question and keep its entire suffix.
    False is for storage only: an answer alone can then be retained.
    Supply a pure counter over native messages, including the pinned prefix.
    For custom costs, scan every eligible suffix until one fits. This can be
    quadratic for long histories. No additivity or monotonicity is assumed.
    """
    if not isinstance(messages, list):
        raise TypeError("expected a list of native messages")
    if type(limit) is not int or limit < 0:
        raise ValueError("limit must be a non-negative integer")
    if type(whole_turn) is not bool:
        raise TypeError("whole_turn must be a boolean")
    prefix = int(bool(messages) and type(messages[0]) is SystemMessage)
    report = check(list(_project(messages)), "openai")
    if report.findings:
        finding = report.findings[0]
        raise ValueError(f"{finding.code} at {finding.path}")
    start = prefix
    if count is len:
        start = max(prefix, report.at_most(max(0, limit - prefix)))
    for i in range(start, len(messages)):
        if whole_turn and type(messages[i]) is not HumanMessage:
            continue
        if type(messages[i]) is ToolMessage:
            continue  # The original was validated. Every result belongs to an earlier call.
        if count is len:
            return i  # at_most has already enforced the message limit.
        cost = count(messages[:prefix] + messages[i:])
        if type(cost) is not int or cost < 0:
            raise ValueError("invalid counter result")
        if cost <= limit:
            return i
    raise InsufficientBudget("no nonempty eligible suffix fits the budget")


if __name__ == "__main__":
    from langchain_core.messages.utils import count_tokens_approximately

    history = [
        SystemMessage("Keep the units."),
        HumanMessage("Earlier request"), AIMessage("Done"),
        HumanMessage("Compare both readings."),
        AIMessage("", tool_calls=[dict(name="lookup", args={}, id=k) for k in ("A", "B")]),
        ToolMessage("2 m", tool_call_id="B"), ToolMessage("1 m", tool_call_id="A"),
        AIMessage("B is longer."),
    ]
    try:
        cutoff(history, 3)
    except InsufficientBudget:
        print("3 messages: keep the original history and reconsider the budget")
    start = cutoff(history, 6)
    print("6 messages: keep index 0 and the suffix from", start)
    # Round an 80% allocation down to an integer. Token counts are estimates.
    start = cutoff(history, 128 * 80 // 100, count=count_tokens_approximately)
    print("102 estimated tokens: keep index 0 and the suffix from", start)
