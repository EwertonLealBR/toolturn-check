// Node 18+. Run from any directory. No packages or provider calls.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { isDeepStrictEqual } from 'node:util';

const corpus = JSON.parse(readFileSync(new URL('./pairing-cases.json', import.meta.url), 'utf8'));
assert.equal(corpus.version, 1);

// A candidate takes (messages, cap, provider) and returns an array.
// The expected answer is the longest intact suffix within the cap.
// A validator can also take (request, provider) and return a boolean.
export function verify(trim, accepts) {
  if (typeof trim !== 'function') throw new TypeError('trim must be a function');
  return verifyCases({ trim, accepts });
}

// Run a validator, a trimmer, or both against one or both providers.
export function verifyCases({ trim, accepts, provider: only }) {
  if (trim == null && accepts == null) throw new TypeError('Provide a trim or accepts callback');
  if (trim != null && typeof trim !== 'function') throw new TypeError('trim must be a function');
  if (accepts != null && typeof accepts !== 'function') throw new TypeError('accepts must be a function');
  if (only !== undefined && !corpus.cases.some(row => row.provider === only)) {
    throw new RangeError('Unknown provider. Use openai or anthropic');
  }
  let windows = 0;
  let validated = 0;
  for (const { id, request, provider, findings, starts } of corpus.cases) {
    if (only !== undefined && provider !== only) continue;
    if (accepts) {
      const input = structuredClone(request);
      const accepted = accepts(input, provider);
      assert.deepEqual(input, request, id + ' mutated input');
      assert.equal(accepted, findings.length === 0, id);
      validated++;
    }
    if (!trim || starts === null) continue;
    const messages = request.messages;
    for (let cap = 0; cap <= messages.length + 1; cap++) {
      const start = starts.find(i => messages.length - i <= cap);
      const input = structuredClone(messages);
      const got = trim(input, cap, provider);
      assert.deepEqual(input, messages, id + ' mutated input');
      assert.deepEqual(got, messages.slice(start), id + ' cap=' + cap);
      windows++;
    }
  }
  return { windows, validated };
}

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

  function getMessages(id) {
    const row = corpus.cases.find(c => c.id === id);
    assert.ok(row, `Missing fixture ${id}`);
    return row.request.messages;
  }

  const duplicateOriginal = getMessages('openai-duplicate-result');
  const controlOriginal = getMessages('openai-parallel-reversed');
  const cancelA = { role: 'tool', tool_call_id: 'A', content: '[cancelled]' };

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

// Deliberately naive. This demonstrates why a plain slice fails.
function naive(messages, cap) {
  return messages.slice(Math.max(0, messages.length - cap));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  assert.throws(() => verify(naive), /openai-parallel-reversed cap=2/);
  console.log('Caught a split batch at cap=2. Import verify() to test your own trimmer.');
}
