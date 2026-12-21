"""Check synchronous client tool turns and plan cuts without exposing content."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys
from typing import Any

FORMATS = ("openai", "anthropic")
HINTS = {
    "invalid-message": "Expected a message with a supported role and content shape.",
    "invalid-call": "Check the assistant call and its non-empty string ID.",
    "invalid-result": "Check the result role and its non-empty string ID.",
    "wrong-dialect": "Check the selected provider and use a single message format.",
    "duplicate-call": "Two calls in this turn have the same ID.",
    "orphan-result": "No open call matches this result. Check the history cut.",
    "duplicate-result": "This call already has a result in the current group.",
    "missing-result": "Keep the matching result next to its assistant turn.",
    "result-after-content": "Place all tool results before other user content.",
    "unsupported-tool": "This checker only handles synchronous client tools.",
}


@dataclass(frozen=True)
class Finding:
    code: str
    path: str
    related: str | None = None


@dataclass(frozen=True)
class Turn:
    """Half-open range [start, stop) of messages that must travel together."""
    start: int
    stop: int
    calls: int


@dataclass(frozen=True)
class Report:
    messages: int
    turns: tuple[Turn, ...]
    findings: tuple[Finding, ...]

    def suffix(self, keep: int) -> int:
        """Earliest message of the smallest turn-safe suffix of at least keep."""
        return self._cut(keep, hard_limit=False)

    def at_most(self, limit: int) -> int:
        """Start of the longest turn-safe suffix with at most limit messages."""
        return self._cut(limit, hard_limit=True)

    def expand_range(self, start: int, stop: int) -> tuple[int, int]:
        """Smallest whole-turn cover of a nonempty message slice [start, stop).

        Inspect any added messages before summarizing or removing the slice.
        """
        if type(start) is not int or type(stop) is not int or not 0 <= start < stop <= self.messages:
            raise ValueError("expected integer bounds with 0 <= start < stop <= messages")
        return self.suffix(self.messages - start), self.at_most(self.messages - stop)

    def _cut(self, keep: int, *, hard_limit: bool) -> int:
        if self.findings:
            raise ValueError("resolve findings before planning a cut")
        if type(keep) is not int or keep < 0:
            raise ValueError("keep must be a non-negative integer")
        start = max(0, self.messages - keep)
        for turn in self.turns:
            if turn.start < start < turn.stop:
                return turn.stop if hard_limit else turn.start
        return start


def _id(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


class _Checker:
    def __init__(self, provider: str):
        self.provider = provider
        self.errors: list[Finding] = []
        self.turns: list[Turn] = []
        self.calls: dict[str, str] = {}
        self.results: dict[str, str] = {}
        self.start = 0

    def error(self, code: str, path: str, related: str | None = None):
        self.errors.append(Finding(code, path, related))

    def close(self, stop: int):
        if not self.calls:
            return
        for key, path in self.calls.items():
            if key not in self.results:
                self.error("missing-result", path)
        self.turns.append(Turn(self.start, stop, len(self.calls)))
        self.calls.clear()
        self.results.clear()

    def call(self, index: int, key: Any, path: str):
        if not _id(key):
            self.error("invalid-call", path)
        elif key in self.calls:
            self.error("duplicate-call", path, self.calls[key])
        else:
            self.start = index
            self.calls[key] = path

    def result(self, key: Any, path: str):
        if not _id(key):
            self.error("invalid-result", path)
        elif key in self.results:
            self.error("duplicate-result", path, self.results[key])
        elif key not in self.calls:
            self.error("orphan-result", path)
        else:
            self.results[key] = path

    def chat(self, i: int, msg: dict, path: str):
        role = msg["role"]
        if role != "tool":
            self.close(i)
        if role not in ("assistant", "tool", "user", "developer", "system"):
            self.error("invalid-message", path)
        content = msg.get("content")
        if isinstance(content, list):
            for j, block in enumerate(content):
                if isinstance(block, dict) and block.get("type") in ("tool_use", "tool_result"):
                    self.error("wrong-dialect", f"{path}/content/{j}")
        if "function_call" in msg and msg["function_call"] is not None:
            self.error("unsupported-tool", path)
        if role == "tool":
            self.result(msg.get("tool_call_id"), path + "/tool_call_id")
        elif "tool_call_id" in msg:
            self.error("invalid-result", path)
        calls = msg.get("tool_calls")
        if calls is None:
            return
        if role != "assistant" or not isinstance(calls, list):
            self.error("invalid-call", path + "/tool_calls")
            return
        for j, call in enumerate(calls):
            key = call.get("id") if isinstance(call, dict) else None
            self.call(i, key, f"{path}/tool_calls/{j}/id")

    def claude(self, i: int, msg: dict, path: str):
        role = msg["role"]
        if role != "user":
            self.close(i)
        if "tool_calls" in msg or "tool_call_id" in msg or role == "tool":
            self.error("wrong-dialect", path)
        if role not in ("assistant", "user"):
            self.error("invalid-message", path)
        blocks = msg.get("content")
        if isinstance(blocks, str):
            blocks = []
        if not isinstance(blocks, list):
            self.error("invalid-message", path + "/content")
            blocks = []
        seen_content = False
        for j, block in enumerate(blocks):
            loc = f"{path}/content/{j}"
            if not isinstance(block, dict) or not _id(block.get("type")):
                self.error("invalid-message", loc)
                seen_content = True
                continue
            kind = block["type"]
            if kind == "tool_result":
                if block.get("status") == "running":
                    self.error("unsupported-tool", loc)
                if role != "user":
                    self.error("invalid-result", loc)
                else:
                    if seen_content:
                        self.error("result-after-content", loc)
                    self.result(block.get("tool_use_id"), loc + "/tool_use_id")
                continue
            seen_content = True
            if kind == "tool_use":
                if role != "assistant":
                    self.error("invalid-call", loc)
                else:
                    self.call(i, block.get("id"), loc + "/id")
            elif kind.endswith(("_tool_use", "_tool_result")):
                self.error("unsupported-tool", loc)
        if role == "user":
            self.close(i + 1)


def check(data: Any, provider: str) -> Report:
    """Accept a messages array or a request containing one. Never mutate data."""
    if provider not in FORMATS:
        raise ValueError("unknown provider")
    wrapped = isinstance(data, dict)
    rows = data.get("messages") if wrapped else data
    if not isinstance(rows, list):
        raise ValueError("expected a messages array or request object")
    checker = _Checker(provider)
    visit = checker.chat if provider == "openai" else checker.claude
    for i, row in enumerate(rows):
        path = ("/messages/" if wrapped else "/") + str(i)
        if not isinstance(row, dict) or not isinstance(row.get("role"), str):
            checker.close(i)
            checker.error("invalid-message", path)
            continue
        visit(i, row, path)
    checker.close(len(rows))
    return Report(len(rows), tuple(checker.turns), tuple(checker.errors))


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def _reject(value):
    raise ValueError("non-JSON number")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=FORMATS)
    parser.add_argument("file", help="UTF-8 JSON file, or - for stdin")
    size = parser.add_mutually_exclusive_group()
    size.add_argument("--keep", type=int, help="plan a turn-safe suffix of at least N messages")
    size.add_argument("--at-most", type=int, help="retain the longest safe suffix within N messages")
    parser.add_argument("--json", action="store_true", help="emit structured diagnostics")
    args = parser.parse_args(argv)
    if args.keep is not None and args.keep < 0:
        parser.error("--keep must be non-negative")
    if args.at_most is not None and args.at_most < 0:
        parser.error("--at-most must be non-negative")
    try:
        raw = sys.stdin.buffer.read() if args.file == "-" else Path(args.file).read_bytes()
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique, parse_constant=_reject)
        report = check(data, args.provider)
    except (OSError, ValueError, RecursionError):
        print("Cannot read a UTF-8 JSON messages array or request. Check syntax and keys.",
              file=sys.stderr)
        return 2
    start = None
    if not report.findings and args.keep is not None:
        start = report.suffix(args.keep)
    if not report.findings and args.at_most is not None:
        start = report.at_most(args.at_most)
    if args.json:
        print(json.dumps({**asdict(report), "start": start}))
    else:
        def count(size, label):
            return f"{size} {label}" + ("" if size == 1 else "s")

        print(", ".join((count(report.messages, "message"),
                         count(len(report.turns), "tool turn"),
                         count(len(report.findings), "finding"))))
        for item in report.findings:
            context = f" (first at {item.related})" if item.related else ""
            print(f"{item.path} {item.code}{context}: {HINTS[item.code]}")
        if start is not None:
            print(f"Keep messages[{start}:] ({count(report.messages - start, 'message')})")
    return int(bool(report.findings))


if __name__ == "__main__":
    sys.exit(main())
