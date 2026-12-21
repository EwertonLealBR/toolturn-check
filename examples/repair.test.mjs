// Offline contract for an async OpenAI history repairer (Node 18+).
// Run `node --test` from the repository root or `node --test examples/repair.test.mjs`.
// To check your own callback, replace `makeStub(...)` in the first test or import `verifyRepair`.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { isDeepStrictEqual } from 'node:util';

const corpus = JSON.parse(readFileSync(new URL('../pairing-cases.json', import.meta.url), 'utf8'));
assert.equal(corpus.version, 1);

function getMessages(id) {
  const row = corpus.cases.find(c => c.id === id);
  assert.ok(row, `Missing fixture ${id}`);
  return row.request.messages;
}

const duplicateOriginal = getMessages('openai-duplicate-result');
const controlOriginal = getMessages('openai-parallel-reversed');
const cancelA = { role: 'tool', tool_call_id: 'A', content: '[cancelled]' };
const cancelB = { role: 'tool', tool_call_id: 'B', content: '[cancelled]' };

async function runClean(repair, original, label) {
  const input = structuredClone(original);
  const output = await repair(input);
  assert.deepEqual(input, original, `${label}: mutated input`);
  return output;
}

/**
 * Verify an `async repair(messages)` callback against `openai-duplicate-result`
 * and the `openai-parallel-reversed` control fixture without mutating inputs.
 */
export async function verifyRepair(repair) {
  if (typeof repair !== 'function') {
    throw new TypeError('repair must be a function');
  }

  // Tricky fixture: assistant calls A and B, then gets two identical copies of B.
  // Keep user and assistant messages intact, preserve one original B, and cancel only A.
  const repaired = await runClean(repair, duplicateOriginal, 'openai-duplicate-result');
  assert.ok(Array.isArray(repaired), 'openai-duplicate-result: expected an array');
  assert.equal(repaired.length, duplicateOriginal.length, 'openai-duplicate-result: unexpected length');
  assert.deepEqual(
    repaired.slice(0, 2),
    duplicateOriginal.slice(0, 2),
    'openai-duplicate-result: user or assistant message changed',
  );

  const originalB = duplicateOriginal[2];
  const tail = repaired.slice(2);
  const preservedB =
    isDeepStrictEqual(tail, [cancelA, originalB]) ||
    isDeepStrictEqual(tail, [originalB, cancelA]);
  assert.ok(
    preservedB,
    'openai-duplicate-result: expected original B result and [cancelled] A result in either order',
  );

  // The callback may reuse its output buffer on the next call.
  const snapshot = structuredClone(repaired);
  const pass2 = await runClean(repair, snapshot, 'openai-duplicate-result pass 2');
  assert.deepEqual(pass2, snapshot, 'openai-duplicate-result pass 2: unstable repair');

  // Control fixture: valid (B, A) parallel results and the final assistant reply survive unchanged.
  const controlRepaired = await runClean(repair, controlOriginal, 'openai-parallel-reversed');
  assert.deepEqual(
    controlRepaired,
    controlOriginal,
    'openai-parallel-reversed: valid B, A pair and reply must survive unchanged',
  );
}

function makeStub(cancelFirst) {
  return async function stubRepair(messages) {
    const out = structuredClone(messages);
    if (isDeepStrictEqual(out, duplicateOriginal)) {
      const originalB = out[2];
      return [
        ...out.slice(0, 2),
        ...(cancelFirst ? [structuredClone(cancelA), originalB] : [originalB, structuredClone(cancelA)]),
      ];
    }
    return out;
  };
}

test('keeps original B and cancels A in either order while leaving control intact', async () => {
  // Replace `makeStub(...)` with your own `async repair(messages)` callback here.
  await verifyRepair(makeStub(true));
  await verifyRepair(makeStub(false));
});

test('catches a callback that cancels both calls and loses the real B result', async () => {
  async function cancelBoth(messages) {
    const out = structuredClone(messages);
    if (isDeepStrictEqual(out, duplicateOriginal)) {
      return [...out.slice(0, 2), structuredClone(cancelA), structuredClone(cancelB)];
    }
    return out;
  }

  await assert.rejects(
    () => verifyRepair(cancelBoth),
    /openai-duplicate-result: expected original B result/,
  );
});

test('catches replacing B content even when tool_call_id stays B', async () => {
  async function overwriteB(messages) {
    const out = structuredClone(messages);
    if (isDeepStrictEqual(out, duplicateOriginal)) {
      return [
        ...out.slice(0, 2),
        { role: 'tool', tool_call_id: 'B', content: 'Value B (edited)' },
        structuredClone(cancelA),
      ];
    }
    return out;
  }

  await assert.rejects(
    () => verifyRepair(overwriteB),
    /openai-duplicate-result: expected original B result/,
  );
});

test('checks the second pass against a snapshot even if the callback reuses its output array', async () => {
  function reuseBuffer(change) {
    const repair = makeStub(false);
    const buffer = [];
    return async messages => {
      const output = await repair(messages);
      buffer.splice(0, buffer.length, ...output);
      if (messages[3]?.content === '[cancelled]') change(messages, buffer);
      return buffer;
    };
  }

  await verifyRepair(reuseBuffer(() => {}));
  await assert.rejects(
    () => verifyRepair(reuseBuffer((input, output) => { output[2].content = 'lost'; })),
    /pass 2: unstable repair/,
  );
  // Both the input and the previous output now say "lost". Neither is a baseline.
  await assert.rejects(
    () => verifyRepair(reuseBuffer((input, output) => {
      input[2].content = 'lost';
      output[2].content = 'lost';
    })),
    /pass 2: mutated input/,
  );
});

test('catches no-op, input mutation, altered prefix, and modified control history', async () => {
  await assert.rejects(() => verifyRepair(async messages => messages), /openai-duplicate-result/);

  await assert.rejects(
    () => verifyRepair(async messages => {
      if (isDeepStrictEqual(messages, duplicateOriginal)) {
        messages[3] = structuredClone(cancelA);
        return messages;
      }
      return structuredClone(messages);
    }),
    /mutated input/,
  );

  await assert.rejects(
    () => verifyRepair(async messages => {
      const out = structuredClone(messages);
      if (isDeepStrictEqual(out, duplicateOriginal)) {
        out[0] = { role: 'user', content: 'Changed' };
        return [...out.slice(0, 2), structuredClone(cancelA), out[2]];
      }
      return out;
    }),
    /user or assistant message changed/,
  );

  const validStub = makeStub(true);
  await assert.rejects(
    () => verifyRepair(async messages => {
      if (isDeepStrictEqual(messages, controlOriginal)) {
        return structuredClone(messages.slice(0, -1));
      }
      return validStub(messages);
    }),
    /openai-parallel-reversed: valid B, A pair and reply must survive unchanged/,
  );
});
