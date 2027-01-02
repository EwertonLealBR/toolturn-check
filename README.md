# toolturn-check

[Português do Brasil](README.pt-BR.md) · Python 3.10+ · No runtime dependencies

**Which messages can I drop without leaving a tool result behind?** Check an outgoing OpenAI Chat Completions or Anthropic Messages history before replay. Plan a suffix cut that keeps parallel calls and results together. No API key or network needed.

**[Compare cuts in the browser](https://ewertonlealbr.github.io/toolturn-check/#en/openai-parallel-reversed/2)** · [Try a Claude follow-up that disappears](https://ewertonlealbr.github.io/toolturn-check/#en/anthropic-with-followup-BA/1)

Change the message limit and copy the test JSON. For a valid history, `cut.simple`, `cut.atMost` and `cut.atLeast` are zero-based start indices in `request.messages`. For example, `messages.slice(cut.atMost)` keeps the longest intact suffix within the limit. A broken history has findings and no cut. The page loads only synthetic examples from this repository.

To replay a case, expand **Run this case in the terminal**. Download the request and use the displayed command in that folder after installing the CLI. **Copy test JSON** includes expected results for tests. The CLI reads only the request.

### Try it without cloning this repository

In a fresh virtual environment, use the [0.6.1 install command with SHA-256 verification](https://github.com/EwertonLealBR/toolturn-check/blob/v0.6.1/INSTALL.md). The checks below run offline in Bash or PowerShell 7.

Two tools reply in reverse order. Their IDs still match. This minimal pairing example should print `"findings": []` and exit 0.

```sh
echo '{"messages":[{"role":"assistant","tool_calls":[{"id":"a"},{"id":"b"}]},{"role":"tool","tool_call_id":"b","content":"2"},{"role":"tool","tool_call_id":"a","content":"1"}]}' | python -I -m toolturn openai - --json
```

Now drop the reply to A. Run this check separately. It should exit 1 and report `missing-result` at `/messages/0/tool_calls/0/id`.

```sh
echo '{"messages":[{"role":"assistant","tool_calls":[{"id":"a"},{"id":"b"}]},{"role":"tool","tool_call_id":"b","content":"2"}]}' | python -I -m toolturn openai - --json
```

[Check your own history in CI](#check-a-history-in-ci) or import the four test helpers from the library.

### Run the latest examples

For the Pydantic AI, Responses API, [selective pruning](test_selective_pruning.py) and LangChain examples, download the [current source ZIP](https://github.com/EwertonLealBR/toolturn-check/archive/refs/heads/main.zip). The 0.5.0 release predates these examples. Open the extracted folder containing this README and run the first three with Python alone.

```sh
python -m unittest -v test_pydantic_stream test_responses_round test_selective_pruning
```

### Can a gateway swap two results without breaking the IDs?

Yes. A gateway can shorten both call IDs correctly, then attach the first answer to the wrong call. Each ID still appears once on each side. [This test](test_id_rewrite.py) gives each lookup a distinct input and answer so the mismatch is visible even when the replies arrive out of order.

Run `python -m unittest -v test_id_rewrite` from the current source ZIP. To test your adapter, pass `batch(sources, replies)` through it and call `verify_batch(outgoing_messages, sources)` on the resulting Chat Completions messages. Use one synthetic batch with distinct source strings and a permutation of those strings as replies. The example assumes the gateway preserves the lookup arguments and answer text. It needs no API key.

**Recovering a missing result ID.** If your adapter supports this, import `verify_reply_recovery` from `test_id_rewrite` in the checkout and run `verify_reply_recovery(convert)`. The callback takes a fresh list of messages and returns a complete Chat Completions batch. Keep incomplete input offline. For two or three lookups, the helper tries every reply order with all IDs present (8 controls) and with one reply ID omitted (22 cases). If the second reply explicitly belongs to A, the first cannot take A just because it arrived first. IDs may change and replies may move. Each lookup must still take only the same source. JSON whitespace may change. Preserve the answer text. Skip this example if your adapter intentionally rejects missing IDs. It cannot infer the owner of arbitrary real results.

### Can the second summary lose a tool round?

Run `python -m unittest -v test_compaction` from the same source ZIP. In [this example](test_compaction.py) the previous summary shares a message with two tool calls. Dropping that message and its results leaves a valid history. Even the set of result IDs stays the same because a later round reuses them.

For each pass, call `check_compaction(before, sent, kept)` with a snapshot taken before editing, the exact rows sent to the summarizer and the rows kept. If the first four messages stay pinned, include them in both `before` and `kept` and pass `protected_rows=4`. Count messages, not tool calls.

Use synthetic Chat Completions rows. The check expects whole batches in order, with no overlap or rewriting of tool results. It ignores prose and cannot distinguish identical batches. [Related report in Hermes Agent](https://github.com/NousResearch/hermes-agent/issues/123625).

### Try it offline

The [0.6.1 offline ZIP](https://github.com/EwertonLealBR/toolturn-check/releases/tag/v0.6.1) includes the two-pass compaction test and the examples from that release. Install the optional libraries separately to run the Pydantic AI and LangChain integrations.

- **ZIP** with the examples, 35 conversations and tests for Python, Node and Go. Extract it and open the folder containing this README. Try `python toolturn.py openai examples/parallel.json --at-most 2` or `node check-windows.mjs`. The Node demo catches a cut through a parallel batch.
- **Python wheel** for the library, test helpers and CLI. Run `python -m pip install --no-index --no-deps ./toolturn_check-0.6.1-py3-none-any.whl` in the download folder.

### Check your own Python code

The wheel includes four offline checks. Import them in your tests without copying files from this repository. Each raises `AssertionError` on the first mismatch. This example keeps the latest plain question and its tool rounds in the synthetic messages.

```python
from toolturn_contracts import verify_active_turn

def current_turn(messages):
    start = max(i for i, m in enumerate(messages)
                if m["role"] == "user" and isinstance(m["content"], str))
    return messages[start:]

for provider in ("openai", "anthropic"):
    verify_active_turn(current_turn, provider)
```

Replace `current_turn` with your function. Try `lambda messages: messages[-1:]` to see a failure. See [toolturn_contracts.py](toolturn_contracts.py) for `verify_repair` and `verify_owners`.

### Did a streamed reply survive storage?

With Pydantic AI, a restored run can have the right output but a missing reply in its conversation. [Compare a snapshot with the restored turn](test_pydantic_stream.py) after a JSON round trip. The example checks tool IDs and the complete sequence of parts, so it also catches a missing text reply or a whole lost round. Run `python -m unittest -v test_pydantic_stream` without the SDK. The example covers dedicated user prompts, text, tool calls and returns. Mixed messages and retries are outside its scope.

The storage check also distinguishes nested JSON values such as `false` and `0` in tool arguments and results. Python considers them equal by default. For this example, `1` and `1.0` also count as a change. It does not parse JSON embedded in strings.

If IDs match, the example still checks the parts after the last user prompt. It distinguishes a missing final text message from identical parts grouped differently. Both fail the strict check. Part numbers start at 1 and count across messages in that turn. The error omits the content and IDs.

With `pydantic-ai-slim` installed, run `python test_pydantic_stream.py --compare-reads` from the checkout. You can also copy the linked file beside your tests with toolturn-check 0.6.1 installed. The wheel omits the example. It uses a local `FunctionModel` and eight synthetic conversations. No API key is needed.

In 2.83.0, 2.84.0 and 2.85.0, both failures involved trimming history and first reading `stream.result` inside the block. Text lost its last reply and structured output left an orphan result. All four cases that waited until after the block passed. Every case saves JSON after exit. The comparison exits with 1 on a mismatch and 0 if all eight pass.

### Did the second response ask for another function?

With the [Responses API](https://developers.openai.com/api/docs/guides/function-calling), a lookup can return enough information for the model to request a cost estimate. If the loop exits after the lookup, the estimate stays unanswered. Run `python -m unittest -v test_responses_round` from a checkout or copy [this test](test_responses_round.py) beside your own tests with toolturn-check 0.5.0 installed.

```python
from test_responses_round import check_round

output = [{"type": "reasoning"}, {"type": "function_call", "id": "fc_2", "call_id": "cost"}]
print(check_round(output, []))  # missing-result at /output/1/call_id
print(check_round(output, [{"type": "function_call_output", "call_id": "cost", "output": "42"}]))  # ()
```

Check each completed `response.output` separately against only the new results for that round. Use an empty list if your loop stops. The example reads dictionaries and Python SDK objects, ignores reasoning and messages for pairing, and rejects async calls and unsupported item types. It projects IDs into the Chat checker internally. Keep the original items for your API requests. It cannot verify result contents, detect a whole omitted round or distinguish a stale result with the same ID. The CLI still takes message histories.

**What if every ID matches but the tool type is wrong?** The [custom tool result](https://github.com/openai/openai-python/blob/main/src/openai/types/responses/response_custom_tool_call_output_param.py) uses `custom_tool_call_output`. A gateway that sends a custom tool as a function must convert the result too. Check both sides after conversion.

```python
from test_responses_round import check_round

calls = [{"type": "custom_tool_call", "call_id": "a", "name": "patch", "input": "demo"}]
reply = {"type": "function_call_output", "call_id": "a", "output": "ok"}
assert check_round(calls, [reply])[0].code == "wrong-output-type"
reply["type"] = "custom_tool_call_output"
assert check_round(calls, [reply]) == ()
```

Use the current source for this example. The checker reports ID problems first. If two calls collapse to the same ID when shortened, fix that collision before comparing types. Results can arrive in either order. This check assumes unique IDs in one synchronous batch.

**Can a later call accidentally validate an earlier output?** A filter that collects every call ID up front can keep a leftover answer after trimming. Test your filter on eight small, self-contained [Responses inputs](https://developers.openai.com/api/docs/guides/function-calling). Save [replay-order.mjs](examples/replay-order.mjs) next to your Node 18+ test.

```js
import { verifyReplayOrder } from './replay-order.mjs';

await verifyReplayOrder(items => filterReplay(items)); // your offline filter
```

The test expects an array back, with the first matching output after each call and everything else in its original order. It checks reversed parallel replies, duplicate outputs, and the same ID in two complete rounds with different answers. Leave the input unchanged. This policy is for filtering stray outputs in full, synchronous function histories. Skip it for ID rewriting, missing replies, async tools or continuations using `previous_response_id`, where the server may already hold the call.

### Test another implementation without Python

[35 synthetic conversations](pairing-cases.json) · [Node test adapter](check-windows.mjs) · No model or credentials

Two calls, A and B, get three results, B, C and A. Checking only that A and B got answers lets C slip through. See where C appears in [OpenAI](https://ewertonlealbr.github.io/toolturn-check/#en/openai-extra-result) and [Anthropic](https://ewertonlealbr.github.io/toolturn-check/#en/anthropic-extra-result). Remove just C to get a valid history.

Use the JSON directly in any language. Each case names the provider and gives a request fragment, expected pairing findings (code and JSON Pointer), and `starts`. These are the legal suffix start indices in `request.messages`, including the empty suffix. Invalid inputs have `starts: null`. Top-level system instructions stay outside the count. The fixtures only test pairing.

For example, `anthropic-with-followup-BA` has two results followed by “Which costs less?” in one user message. A one-message cap leaves an empty suffix. Stop and adjust the budget if you need that question. Sending just the last message would leave both results without their calls.

Run `node check-windows.mjs` on Node 18+ to see a naive slice fail. Save both files together to check your own synchronous adapter in 105 windows over 17 valid histories. The optional validator also gets all 18 broken histories.

```js
import { verify } from './check-windows.mjs';
import { trim, accepts } from './my-adapter.mjs'; // your functions

// trim(messages, cap, provider) returns a new array with the longest intact suffix.
// accepts(request, provider) returns true if all synchronous tool pairs are intact.
console.log(verify(trim, accepts)); // { windows: 105, validated: 35 }
```

If you only validate OpenAI histories, you can skip trimming and the Anthropic cases.

```js
import { verifyCases } from './check-windows.mjs';
import { accepts } from './my-adapter.mjs';

console.log(verifyCases({ provider: 'openai', accepts })); // { windows: 0, validated: 14 }
```

Pass `trim`, `accepts`, or both. Omit `provider` to run both formats. For example, `verifyCases({ provider: 'anthropic', trim })` tests 62 cuts. Both callbacks must leave their input unchanged. Run `node --test check-windows.test.mjs` to test the runner itself.

The duplicate-ID regression comes from [Pocket Agent](https://github.com/kiol4691/pocket-agent/pull/3). The mixed user message cases exercise a [Frayproof design question](https://github.com/ImadC9/frayproof/issues/3). Both use invented examples.

Two more cases come from [the image ordering test](https://github.com/EwertonLealBR/toolturn-check/pull/3). Move the image between the two results and the second result is out of place at `/messages/1/content/2`. The empty image payload is a placeholder for offline pairing tests. In [the reused ID test](https://github.com/EwertonLealBR/toolturn-check/pull/4), a cap of five keeps the developer message at index 2. A cap of four starts at index 3, even though all three batches use the same ID.

### Can a whole tool round disappear without a pairing error?

Yes. A question triggers lookup A, then lookup B. Dropping A and its result keeps B paired and the last message unchanged. This [ChatFlow design case](https://github.com/GustavoBaranda/chatflow-agent/issues/275#issuecomment-7909168595) needs a separate check for the entire current turn.

Run `python -m unittest test_active_turn` from the extracted ZIP. In [the example](test_active_turn.py), replace `latest` in `verify_active_turn(latest, provider)` with your function. It receives a message list and should return just the latest question and all its tool rounds without mutating the input. The 12 cases per provider use plain questions and separate result messages. If a Claude message mixes results and a new question, use your application's turn boundaries. Handle system prompts separately.

### Can I keep the system message and trim an older turn?

Test a synchronous transform on your application's own messages. Mark real user questions before provider conversion. A Claude tool result can also have role `user`.

```python
from toolturn_contracts import verify_turn_transform

history = [("system", "policy"), ("question", "old"), ("reply", "done"),
           ("question", "compare"), ("call", "A"), ("result", "A"),
           ("call", "B"), ("result", "B")]

def trim(messages):
    return messages[:1] + messages[3:]

result = verify_turn_transform(trim, history, is_user=lambda m: m[0] == "question")
assert result == history[:1] + history[3:]
```

Try returning `messages[:1] + messages[3:4] + messages[6:]`. B is paired, but the check raises `AssertionError` because A disappeared. The transform gets a deep copy of a non-empty list. Its result must be a non-empty list ending with the unchanged current turn. Without a question, the whole list must match. Use synthetic objects with value equality and deepcopy support. Check the retained prefix separately for system instructions, duplicates and orphan results.

**Compare JSON types.** Python treats `True` and `1` as equal. For JSON messages with string keys, import `json` and pass `message_key=lambda m: json.dumps(m, sort_keys=True, allow_nan=False)` to `verify_turn_transform` to catch a flag changing to a number. The key replaces default equality and must preserve every field you care about. Use a pure function. Run `python -m unittest test_active_turn.NativeTurnTests` from this checkout.

**Optional Pydantic AI example.** In a test environment with the wheel and `pydantic-ai-slim` 2.57.0, 2.83.0 or 2.84.0 already installed, run `python examples/pydantic_history.py` from the ZIP. The [example](examples/pydantic_history.py) uses a simulated model and two local tools. The `control` case silently loses A. Both `drop` and `rewrite` catch the change before the third model call, even after resuming a simulated approval. Both tools have already run at that point. The check cannot undo their effects or tell you it is safe to retry.

### Does a repair keep the real result?

After calls A and B, two identical copies of B arrive. Cancelling both calls would pass a pairing check but lose B. The [repair example](test_repair.py) checks that B survives exactly once and only A gets a cancellation. See the [parallel case in Deep Agents JS](https://github.com/langchain-ai/deepagentsjs/issues/1166#issuecomment-7908120213).

Run `python -m unittest test_repair` from a checkout to test the example. To test your own code, call `verify_repair(repair)` from `toolturn_contracts`. Your adapter takes an OpenAI-style message list and returns a new list. Represent synthetic cancellations as tool results with content `[cancelled]`. The six offline cases also check input mutation and whether a second pass changes the output. This policy assumes completed calls and identical duplicates. Never rerun tools to fill gaps.

On Node 18+, keep [check-windows.mjs](check-windows.mjs) and [pairing-cases.json](pairing-cases.json) together from the source or the 0.5.0 ZIP. Import the helper in your project without starting a test runner.

```js
import { verifyRepair } from './check-windows.mjs';
import { repair } from './my-adapter.mjs';

await verifyRepair(repair);
```

Your async function receives a fresh message list. Keep one copy of the real result, cancel the missing call with `[cancelled]`, and leave the input unchanged. The check repeats the repair and tries an intact conversation with results in reverse order. To see examples that pass and fail, run `node --test examples/repair.test.mjs` in the checkout. Importing [that test file](examples/repair.test.mjs) also runs its tests.

### Did all eight results survive?

A renderer can keep eight matching IDs but replace the eighth answer with a placeholder. Try [delivery.mjs](examples/delivery.mjs) with Node 18+ to check exact output by ID. Save it next to your test. This control just flattens the rows.

```js
import { verifyDelivery } from './delivery.mjs';

const checked = await verifyDelivery(async ({ calls, groups }) => {
  return groups.flat();
});
console.log(checked); // 24
```

To see a silent failure, insert `if (groups.length > 7) groups[7][0].value = 'unavailable';` just before the return. The result count stays the same. The check stops at eight calls stored separately.

Replace the callback body with your offline renderer. Store `calls` together, then store each group as one message. Return the rendered results as an array of `{ id, value }` in any order. Each call has an ID, the name `read` and an input object. Values are synthetic strings. Do not execute the calls.

The 24 cases combine 3, 7, 8 and 12 calls, forward and reverse arrivals, and results stored together, in pairs or individually. The first discrepancy stops the check. Use this for a complete batch that should fit without rewriting IDs or text. It checks result delivery only. Test call preservation, message order and budget handling separately.

### What if a turn stops after only B replies?

A, B and C were requested. B already finished. Adding a closing message still leaves A and C unanswered. This [NimbleBrain case](https://github.com/NimbleBrainInc/nimblebrain-agent/issues/63) inspired a standalone test for [LanguageModelV4Prompt](https://github.com/vercel/ai/blob/1a82df1c7b6239f4cefe9fb73c357b3a6529c629/packages/provider/src/language-model/v4/language-model-v4-prompt.ts) in `@ai-sdk/provider` 4.0.17.

Save just [interrupted-batch.mjs](examples/interrupted-batch.mjs) next to your test. On Node 18+, adapt a function that updates the message list in place. Use an offline history editor only. Never execute a tool to fill a gap.

```js
import { verifyInterruptedBatch } from './interrupted-batch.mjs';
import { closeBatch } from './my-adapter.mjs';

const summary = await verifyInterruptedBatch(async messages => {
  const copy = structuredClone(messages);
  await closeBatch(copy);
  return copy;
});
console.log(summary); // { interrupted: 10, complete: 6 }
```

The check tries all 16 arrival orders and subsets for three client calls. Return the unchanged question and calls, then a single tool message. Preserve real results in arrival order and add one nonempty `error-text` result per missing call. An optional assistant text marker may follow. The callback must leave its input unchanged and a second pass must return the same history. This tests a repair policy, not whether a tool ran or whether a provider will accept a request.

### Can a summary put a result under the wrong call?

Four calls reuse one ID. An earlier completed pair changes where a late result lands, and one real output disappears. [The DeerFlow example](https://github.com/bytedance/deer-flow/pull/9132#issuecomment-7912368220) has just one complete match.

Run `python -m unittest test_result_owners` from the checkout. To check your own summarizer, import `verify_owners` from [toolturn_contracts](toolturn_contracts.py) and call `verify_owners(assign)`. Your callback receives two lists of `(position, name)` pairs, calls first and results second. Return a list of call positions in result order. For example, calls `[(0, "read"), (1, "search")]` and results `[(2, None), (3, "read")]` require `[1, 0]`.

The 1,664 synthetic cases assume one stored result per call, possibly delayed, with an optional name. Every result follows its call. Ambiguous histories, duplicates and interrupted calls are excluded. This checks stored history before rendering a summary. The CLI still checks synchronous messages.

The next option requires the current source or the [0.7.0rc1 prerelease](https://github.com/EwertonLealBR/toolturn-check/releases). The 0.6.1 package only supports the default call. The missing-ID example needs the test file in the ZIP.

If your summarizer promises to retain every result even when several assignments fit, run `verify_owners(assign, include_ambiguous=True)`. This checks 7,940 histories in total. For example, three calls named `search, read, read` followed by results named `read, None, read` allow both `[1, 0, 2]` and `[2, 0, 1]`. The unnamed result must take the search slot to leave both reads available. Passing proves compatibility on these fixtures only. It cannot tell which read actually produced which result. Keep the default if your system intentionally rejects ambiguous histories.

### Did the model get the right image for each result?

Two tools return B, then A. Your renderer prints A, then B. Both call IDs match and both image slots are filled. If the server still gets images B, A, each caption describes the other image.

Run `python -m unittest test_media_order` from the current checkout. The [example](test_media_order.py) tries 183 layouts with one to three parallel calls, zero to two images per result and an image on either side of the batch. It uses invented labels, no image files. This is a stored history format. The CLI only checks the call pairs.

To test your adapter, call `verify_media_order(your_adapter)` from that file. It supplies messages and a flat list of image labels in arrival order. Capture the **final** request with a fake server. Return the groups read from the rendered prompt as `(text_marker, image_count)` pairs and the image labels actually forwarded, as in `render`. Both arrival and call order can pass. Reading the image list from an intermediate processor can hide a later swap.

### Test a Go trimmer offline

From the repository root, run `go test -v examples/window_test.go` (Go 1.21+, standard library only). The [example](examples/window_test.go) checks 43 windows across six valid OpenAI histories and 62 across eleven Anthropic histories.

In `anthropic-with-followup-BA`, the last user message contains both results and a follow-up question. With room for one message, return an empty slice. Keeping that message alone loses the calls. The test catches this and the split batch at `openai-parallel-reversed cap=2`.

To check your own `trim func([]message, int) []message`, add this test beside the example:

```go
func TestMyTrimmer(t *testing.T) {
    _, failures := checkProviderWindows(t, "anthropic", trim)
    for _, failure := range failures {
        t.Error(failure)
    }
}
```

Use `"openai"` for OpenAI histories, or keep calling `checkWindows(t, trim)`. A provider with no matching windows returns a failure. Leave the input unchanged, including nested blocks.

### A two-message window that needs four

```text
index   0             1                2            3            4
        user          call A + B       result B     result A     answer
                                                  ↑ naive cut
                      ↑ turn-safe cut
```

Run from a checkout. Everything under [examples](examples) is synthetic.

```sh
python toolturn.py openai examples/parallel.json --keep 2
# 5 messages, 1 tool turn, 0 findings
# Keep messages[1:] (4 messages)
python toolturn.py anthropic examples/broken.json
# 2 messages, 1 tool turn, 2 findings
# /1/content/1 result-after-content: Place all tool results before other user content.
# /0/content/1/id missing-result: Keep the matching result next to its assistant turn.
```

See [the corrected history](examples/valid-claude.json). Recover actual results from your tool runner. Replaying a side-effecting call can duplicate a payment or a message.

### When two messages are a hard limit

```sh
python toolturn.py openai examples/parallel.json --at-most 2
# Keep messages[4:] (1 message)
```

Use `report.at_most(2)` for the longest safe suffix within two messages. The cut skips the whole tool exchange, leaving only the final assistant answer. The earlier `--keep 2` example expands the window to four messages instead. Choose one policy. A hard limit can yield an empty suffix if the last exchange is too large. Check the starting role and context before sending, and count tokens separately.

### Keep parallel LangGraph results together

If a tool returns a preview after its result, that preview can separate two parallel replies. A sort inside one `ToolNode` invocation cannot see the other reply when each call runs in a separate `Send`. The [offline example](examples/langgraph_batch.py) queues synthetic preview IDs in a separate state field and emits their markers once, after the tools join. It checks both the returned history and the in-memory checkpoint across two rounds. A deliberately interleaved history must trigger `missing-result` and `orphan-result`.

From the repository root, use a separate Python 3.14 environment with `langgraph==1.3.6`, `langgraph-prebuilt==1.2.0`, `langgraph-checkpoint==4.4.2` and `langchain-core==1.9.6`. Run `python -m examples.langgraph_batch`. The test checks an OpenAI Chat Completions projection using text markers only. It does not call a model, repair existing checkpoints or handle interrupts. Keep untrusted tool output in tool messages.

### Test a trimmer with a pinned system message

For native messages, the optional [LangChain example](examples/langchain_retention/README.md) returns a cutoff index or reports when no full question and its tool rounds fit. It keeps the first system message in the budget. Use a checkout and a separate test environment with LangChain Core.

Run `python -m unittest test_history_window` from a checkout. The [offline example](test_history_window.py) reproduces a [history window problem](https://github.com/atharvapatil115/Nova-Agent/issues/1). Keeping the system prompt plus the last 29 messages can leave two results without their calls. Here the longest safe window contains 28 messages including the prompt.

To check your own implementation, replace `trim` in `verify_window(self, trim)` with a local adapter. It receives a list and a limit, and returns the pinned prompt followed by the longest safe suffix. Return `None` to stop if only the system message fits. The test uses 192 synthetic histories and checks exact order as well as pairing. This example assumes a completed batch and a message budget. A token budget or a requirement to start with a user message needs its own policy.

### Add to a compactor

```python
from toolturn import check

def keep_recent(messages, minimum=12):
    report = check(messages, "openai")
    if report.findings:
        raise ValueError(report.findings)
    start = report.suffix(minimum)
    return messages[start:]
```

Pass an array of messages or a request object with `messages`. The function never mutates input. `Report.turns` records zero-based half-open ranges. `suffix(n)` is the latest legal start retaining at least `n` messages, capped at history size. Zero requests an empty suffix. Invalid histories have no plan. Check your token budget, leading user role, system instructions and conversational context separately. This library only protects tool pairs.

### Summarize the middle of a conversation

With toolturn-check 0.5.0 or later, call `check(messages, "openai").expand_range(start, stop)` **before** editing. If two rounds reuse a call ID, cutting out the first result and the second call can silently attach the newer answer to the older call. A pairing check after the edit can pass.

`expand_range(1, 4)` returns `(0, 5)` for this [five-message example](test_toolturn.py) in either format.

| Index | 0 | 1 | 2 | 3 | 4 |
| --- | --- | --- | --- | --- | --- |
| Message | Call x | Old result | Check again | Call x | New result |

The returned slice is the smallest one covering the request without splitting a tool exchange. The end is exclusive. Inspect any extra messages first, including text that shares a Claude message with a result. If they must stay, skip the edit. Nothing is removed automatically. Invalid histories and empty, reversed or out-of-bounds ranges raise `ValueError`. Use integer message indices from the same unmodified history.

### Check a history in CI

After the install step above, have your test save the synthetic request it would send to the model as `request.json`. Supply a UTF-8 object with `messages` or the message array itself. For Anthropic Messages, run this command as its own CI step and preserve its exit code.

```sh
python -I -m toolturn anthropic request.json --json
```

For Chat Completions, replace `anthropic` with `openai`. Use `-` instead of a filename for stdin. Exit codes are 0 for intact pairs, 1 for findings and 2 for usage or invalid input. From a checkout, run `python -m unittest` to test the library.

JSON includes `messages` (count), `turns`, `findings` and `start` (null without a valid plan). Each finding has a stable code, JSON Pointer and optional related pointer. Outputs omit prompts, IDs, arguments and results. Load only files that fit in memory. CLI rejects duplicate JSON keys.

### Why these checks?

[History compression](https://github.com/sipeed/picoclaw/issues/475) and [summarization](https://github.com/langchain-ai/deepagents/issues/270) can split tool turns. A simple count misses mismatched IDs and misplaced blocks. The tests enumerate every result permutation for one through five calls in each dialect and compare every suggested cut with independently rechecking all possible suffixes.

| Dialect | Pairing rule |
| --- | --- |
| [OpenAI Chat Completions](https://developers.openai.com/api/docs/guides/function-calling?api-mode=chat) | One assistant `tool_calls` array followed by consecutive `tool` messages, matching `tool_call_id` in any order. |
| [Anthropic Messages](https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-tool-calls) | Assistant `tool_use` blocks followed by a single user message with all `tool_result` blocks before other content. |

Scope is complete, synchronous client tool exchanges. A final unanswered call is a finding, even if still in flight. IDs are local to each group. Legacy functions, async follow-ups, server tools, Responses API items, stream deltas and raw agent session logs are outside scope. Some unsupported shapes are flagged explicitly. Passing does not imply provider acceptance, valid tool arguments or valid message content. Work is linear in inspected blocks and messages on average.

[Help extend the regression cases](CONTRIBUTING.md) · [MIT](LICENSE)
