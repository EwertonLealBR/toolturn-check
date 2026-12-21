import assert from 'node:assert/strict';
import test from 'node:test';
import { verifyInterruptedBatch } from './interrupted-batch.mjs';

// Only a test double for these fixtures. It never invokes the tools.
function fill(messages) {
  const [user, assistant, tool] = messages;
  const content = [...(tool?.content ?? [])];
  for (const { toolName, toolCallId } of assistant.content) {
    if (!content.some(part => part.toolCallId === toolCallId)) {
      content.push({ type: 'tool-result', toolName, toolCallId,
        output: { type: 'error-text', value: 'No result recorded.' } });
    }
  }
  return [user, assistant, { role: 'tool', content }];
}

test('checks each ordered subset, with and without a marker', async () => {
  const observed = new Set();
  const summary = await verifyInterruptedBatch(async messages => {
    const results = messages[2]?.content ?? [];
    if (results.every(p => p.output.type === 'text')) {
      observed.add(results.map(p => p.toolCallId).join(''));
    }
    return fill(messages);
  });
  assert.deepEqual(summary, { interrupted: 10, complete: 6 });
  assert.deepEqual(observed, new Set(['', 'a', 'b', 'c', 'ab', 'ba', 'ac', 'ca', 'bc', 'cb',
    'abc', 'acb', 'bac', 'bca', 'cab', 'cba']));
  await verifyInterruptedBatch(messages => [
    ...fill(messages), { role: 'assistant', content: [{ type: 'text', text: 'Closed.' }] },
  ]);
});

test('rejects missing results, fabricated success and replacement of a real result', async () => {
  await assert.rejects(verifyInterruptedBatch(m => m), /received=none: missing tool/);
  await assert.rejects(verifyInterruptedBatch(m => {
    const out = fill(m);
    out[2].content[0].output.type = 'text';
    return out;
  }), /expected an error/);
  await assert.rejects(verifyInterruptedBatch(m => {
    if (m[2]?.content.length === 1) return fill(m.slice(0, 2));
    return fill(m);
  }), /received=a: changed or reordered/);
});

test('rejects duplicate results, reordered replies and extra messages', async () => {
  await assert.rejects(verifyInterruptedBatch(m => {
    const out = fill(m);
    out[2].content[1] = out[2].content[0];
    return out;
  }), /duplicate or unknown/);
  await assert.rejects(verifyInterruptedBatch(m => {
    const out = fill(m);
    if (m[2]?.content.length === 2) out[2].content.reverse();
    return out;
  }), /changed or reordered/);
  await assert.rejects(verifyInterruptedBatch(m => [...fill(m), m[1]]), /closing text marker/);
});

test('catches in-place edits and an unstable second pass using a shared buffer', async () => {
  await assert.rejects(verifyInterruptedBatch(m => {
    m[1].content[0].input.key = 'changed';
    return fill(m);
  }), /mutated input/);
  const buffer = [];
  await assert.rejects(verifyInterruptedBatch(m => {
    buffer.splice(0, buffer.length, ...fill(m));
    if (m[2]) buffer[2].content = [...buffer[2].content].reverse();
    return buffer;
  }), /unstable repair/);
});
