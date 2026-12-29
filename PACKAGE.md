# toolturn-check

Keep a tool call and its answers together when trimming a chat history.
Check synchronous OpenAI Chat Completions or Anthropic Messages before replay.
Python 3.10+, no runtime dependencies, no API key. All checks run locally.

[Install from a verified release](https://github.com/EwertonLealBR/toolturn-check/releases) · [Português](https://github.com/EwertonLealBR/toolturn-check/blob/main/README.pt-BR.md) · [Interactive examples](https://ewertonlealbr.github.io/toolturn-check/)

## Checking ambiguous tool results

The default `verify_owners(assign)` checks 1,664 histories with one valid assignment.
Use `verify_owners(assign, include_ambiguous=True)` to check 7,940 histories when the adapter promises to keep every result even if several assignments fit.
This verifies a possible assignment. It cannot prove which call originally produced a result.
The separate missing-ID example needs the source archive.

## A cut that loses a call

The last two messages look like a pair of results. Keeping just those two
would discard the assistant message that requested them.

```python
from toolturn import check

messages = [
    {"role": "assistant", "tool_calls": [{"id": "a"}, {"id": "b"}]},
    {"role": "tool", "tool_call_id": "b", "content": "2"},
    {"role": "tool", "tool_call_id": "a", "content": "1"},
]
report = check(messages, "openai")
assert not report.findings
assert report.suffix(2) == 0   # keep all three to retain at least two
assert report.at_most(2) == 3  # none of this group fits a hard limit of two
```

Both methods return a start index. An empty suffix is possible. Decide how
your application should handle it. Fix any findings before planning cuts.

## Locate a missing answer

```python
from toolturn import check

history = [
    {"role": "assistant", "content": [
        {"type": "tool_use", "id": "a", "name": "lookup", "input": {}}
    ]}
]
finding, = check(history, "anthropic").findings
assert finding.code == "missing-result"
print(finding.path)
```

For a UTF-8 file containing a list or a request with a messages field,
run `python -m toolturn openai history.json --json`. Use `anthropic` for
Anthropic Messages. Exit codes are 0 for no findings, 1 for findings and
2 for invalid input or command usage.

These are minimal pairing examples. The checker does not validate complete
provider schemas, match answer contents to questions, count tokens or support
asynchronous tool lifecycles. A whole group can disappear with no orphan.
See the [history contracts](https://github.com/EwertonLealBR/toolturn-check/blob/main/toolturn_contracts.py)
for tests that protect the current user turn.

Report problems with a small invented history in
[GitHub Issues](https://github.com/EwertonLealBR/toolturn-check/issues).
Do not paste real conversations, credentials or customer data.
