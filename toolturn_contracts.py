"""Offline assertions for synchronous history adapters.

Each verifier calls your implementation on test data and raises
AssertionError on the first mismatch. No provider is contacted.
"""

from copy import deepcopy
from itertools import combinations, permutations, product

from toolturn import check

__all__ = ["verify_active_turn", "verify_turn_transform", "verify_repair", "verify_owners"]


def verify_turn_transform(candidate, history, *, is_user, message_key=None):
    """Run a synchronous transform on a private copy of a non-empty list.

    Identify real questions on the application's messages before conversion
    to a provider format. With no question, require the entire list unchanged.
    Return the transformed list for further checks, e.g. earlier tool pairs.
    Snapshot the protected messages before calling the transform. This checks
    the returned history only and cannot undo side effects on external state.
    Messages must support deepcopy. By default, compare by value. Supply a
    pure message_key to compare a domain-specific representation instead.
    """
    if not isinstance(history, list) or not history:
        raise ValueError("expected a non-empty history list")
    start = next((i for i in reversed(range(len(history))) if is_user(history[i])), None)
    # A callback can also reach the session through a closure or bound method.
    expected = deepcopy(history if start is None else history[start:])
    result = candidate(deepcopy(history))
    if not isinstance(result, list) or not result:
        raise AssertionError("expected a non-empty result list")
    actual = result if start is None else result[-len(expected):]
    if message_key is not None:
        expected = [message_key(m) for m in expected]
        actual = [message_key(m) for m in actual]
    if actual != expected:
        if start is None:
            raise AssertionError("expected unchanged history without a user question")
        raise AssertionError("expected unchanged active turn at the end")
    return result


def _batch(provider, ids):
    if provider == "openai":
        calls = [{"id": i, "type": "function",
                  "function": {"name": "lookup", "arguments": "{}"}} for i in ids]
        return [
            {"role": "assistant", "content": None, "tool_calls": calls},
            *[{"role": "tool", "tool_call_id": i, "content": "value " + i}
              for i in reversed(ids)],
        ]
    return [
        {"role": "assistant", "content": [
            {"type": "tool_use", "id": i, "name": "lookup", "input": {}} for i in ids
        ]},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": i, "content": "value " + i}
            for i in reversed(ids)
        ]},
    ]


def verify_active_turn(candidate, provider):
    """Require just the latest question and all its tool rounds.

    For "openai" or "anthropic", use plain questions and dedicated tool
    results. The callback takes a message list and must leave it unchanged.
    """
    if provider not in ("openai", "anthropic"):
        raise ValueError("unknown provider")
    previous = [{"role": "user", "content": "Earlier question"},
                *_batch(provider, ["old"]),
                {"role": "assistant", "content": "Done"}]
    for widths in ((), (1,), *product((1, 2), repeat=2)):
        current = [{"role": "user", "content": "Compare the options"}]
        for prefix, width in zip("AB", widths):
            current.extend(_batch(provider, [prefix + str(i) for i in range(width)]))
        for older in ([], previous):
            original = older + current
            messages = deepcopy(original)
            result = candidate(messages)
            label = f"{provider} previous={bool(older)} widths={widths}"
            if messages != original:
                raise AssertionError(f"{label}: mutated input")
            if not isinstance(result, list) or check(result, provider).findings:
                raise AssertionError(f"{label}: invalid pairing")
            if result != current:
                raise AssertionError(f"{label}: expected exactly the active turn")


def _calls(*ids):
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": key, "type": "function", "function": {"name": "lookup", "arguments": "{}"}}
        for key in ids
    ]}


def _result(key, content):
    return {"role": "tool", "tool_call_id": key, "content": content}


def _repair_cases():
    """Yield (name, input, acceptable outputs). Real results keep their order."""
    user = {"role": "user", "content": "Try again."}
    a, ab = _calls("A"), _calls("A", "B")
    first, second = _result("A", "first"), _result("A", "second")
    b, cancel = _result("B", "value B"), _result("A", "[cancelled]")

    yield "parallel", [user, ab, b, first], [[user, ab, b, first]]
    yield "duplicate", [user, ab, b, b], [[user, ab, cancel, b], [user, ab, b, cancel]]
    yield "early", [first, user, a], [[user, a, cancel]]
    yield "reused", [a, user, a, second], [[a, cancel, user, a, second]]
    yield "balanced", [ab, b, first, first, user, a], [[ab, b, first, user, a, cancel]]
    yield "complete", [a, first, user, a, second], [[a, first, user, a, second]]


def verify_repair(candidate):
    """Check six OpenAI-style repairs and require a stable second pass.

    The callback takes a message list and returns a repaired list without
    mutating its input. Use "[cancelled]" for synthetic tool results.
    """
    for name, original, expected in _repair_cases():
        current = original
        for attempt in (1, 2):
            # Each occurrence is a separate object, even for identical results.
            messages = [deepcopy(message) for message in current]
            output = candidate(messages)
            label = f"{name} pass {attempt}"
            if messages != current:
                raise AssertionError(f"{label}: mutated input")
            if not isinstance(output, list) or check(output, "openai").findings:
                raise AssertionError(f"{label}: invalid pairing")
            if output not in expected:
                raise AssertionError(f"{label}: wrong messages or content")
            if attempt == 2 and output != current:
                raise AssertionError(f"{label}: unstable repair")
            current = deepcopy(output)


_NAMES = ("read", "search")


def _assignments(calls, results):
    """Enumerate complete matches only for these tiny fixtures (at most 4!)."""
    if len(calls) != len(results):
        return
    for order in permutations(calls):
        if all(start < end and (name is None or name == tool)
               for (start, tool), (end, name) in zip(order, results)):
            yield [start for start, _ in order]


def _owner_cases(include_ambiguous):
    for n in range(1, 5):
        for positions in combinations(range(2 * n), n):
            # A prefix with more results than calls cannot have a full match.
            if any(pos > 2 * i for i, pos in enumerate(positions)):
                continue
            ends = [p for p in range(2 * n) if p not in positions]
            for tools in product(_NAMES, repeat=n):
                calls = list(zip(positions, tools))
                for names in product((*_NAMES, None), repeat=n):
                    results = list(zip(ends, names))
                    matches = list(_assignments(calls, results))
                    if len(matches) == 1 or (include_ambiguous and matches):
                        yield calls, results, matches


def verify_owners(assign, *, include_ambiguous=False):
    """Check assignments of delayed results to calls sharing one ID.

    Pass two lists of (position, name) to assign, calls first. A result
    name may be None. Expect call positions in result order. Return the
    number of histories checked. By default only unique matches are tested.
    Set include_ambiguous=True to also accept any complete assignment when
    several are possible. This cannot establish the original call identity.
    """
    checked = 0
    for calls, results, matches in _owner_cases(include_ambiguous):
        left, right = calls.copy(), results.copy()
        actual = assign(left, right)
        label = f"calls={calls} results={results}"
        if left != calls or right != results:
            raise AssertionError(f"{label}: mutated input")
        if (not isinstance(actual, list) or any(type(i) is not int for i in actual)
                or actual not in matches):
            if len(matches) == 1:
                raise AssertionError(f"{label}: expected owners {matches[0]}")
            raise AssertionError(f"{label}: expected a complete assignment from {matches}")
        checked += 1
    return checked
