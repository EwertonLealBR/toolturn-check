// Standalone Node 18+ contract for @ai-sdk/provider 4.0.17, LanguageModelV4Prompt.
// https://github.com/vercel/ai/blob/1a82df1c7b6239f4cefe9fb73c357b3a6529c629/packages/provider/src/language-model/v4/language-model-v4-prompt.ts
// Synthetic client calls only. Never execute a tool to fill a gap.
import assert from 'node:assert/strict';

function* arrivals(remaining, seen = []) {
  yield seen;
  for (const id of remaining) {
    yield* arrivals(remaining.filter(other => other !== id), [...seen, id]);
  }
}

function history(ids) {
  const calls = ['a', 'b', 'c'].map(id => ({
    type: 'tool-call', toolCallId: id, toolName: 'lookup_' + id, input: { key: id },
  }));
  const messages = [
    { role: 'user', content: [{ type: 'text', text: 'Compare three options.' }] },
    { role: 'assistant', content: calls },
  ];
  if (ids.length) {
    messages.push({ role: 'tool', content: ids.map(id => ({
      type: 'tool-result', toolCallId: id, toolName: 'lookup_' + id,
      output: { type: 'text', value: 'value ' + id },
    })) });
  }
  return messages;
}

async function run(repair, original, label) {
  const input = structuredClone(original);
  const output = await repair(input);
  assert.deepEqual(input, original, label + ': mutated input');
  assert.ok(Array.isArray(output), label + ': expected a message array');
  return output;
}

/**
 * Try every ordered subset of three completed results. Return one tool
 * message, optionally followed by a text marker that closes the turn.
 * A missing result is an error, not proof that a tool never ran.
 */
export async function verifyInterruptedBatch(repair) {
  if (typeof repair !== 'function') throw new TypeError('repair must be a function');
  let interrupted = 0;
  let complete = 0;
  for (const ids of arrivals(['a', 'b', 'c'])) {
    const label = 'received=' + (ids.join(',') || 'none');
    const original = history(ids);
    const out = await run(repair, original, label);
    assert.deepEqual(out.slice(0, 2), original.slice(0, 2), label + ': changed request');
    assert.equal(out[2]?.role, 'tool', label + ': missing tool message');
    const results = out[2].content;
    assert.ok(Array.isArray(results) && results.length === 3, label + ': expected three results');
    const real = [];
    const pending = new Set(['a', 'b', 'c']);
    for (const result of results) {
      const id = result?.toolCallId;
      assert.ok(pending.delete(id), label + ': duplicate or unknown result');
      assert.equal(result.type, 'tool-result', label + ': expected a tool result');
      assert.equal(result.toolName, 'lookup_' + id, label + ': wrong tool name');
      if (ids.includes(id)) real.push(result);
      else {
        const error = result.output;
        assert.ok(error?.type === 'error-text' && typeof error.value === 'string'
          && error.value.trim(), label + ': expected an error for ' + id);
      }
    }
    assert.deepEqual(real, original[2]?.content ?? [], label + ': changed or reordered real results');
    if (out.length !== 3) {
      const marker = out[3];
      assert.ok(out.length === 4 && marker?.role === 'assistant' && Array.isArray(marker.content)
        && marker.content.length === 1 && marker.content[0]?.type === 'text'
        && typeof marker.content[0].text === 'string' && marker.content[0].text.trim(),
        label + ': expected at most one closing text marker');
    }
    const snapshot = structuredClone(out);
    const second = await run(repair, snapshot, label + ' pass 2');
    assert.deepEqual(second, snapshot, label + ': unstable repair');
    if (ids.length === 3) complete++;
    else interrupted++;
  }
  return { interrupted, complete };
}
