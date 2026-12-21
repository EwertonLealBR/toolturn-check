// Offline contract for an async OpenAI history repairer (Node 18+).
// Run `node --test` from the repository root or `node --test examples/repair.test.mjs`.
// To check your own callback, replace `makeStub(...)` in the first test or import `verifyRepair` from ../check-windows.mjs.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { isDeepStrictEqual } from 'node:util';
import { verifyRepair } from '../check-windows.mjs';

// Keep the original example export available to existing callers.
export { verifyRepair };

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
