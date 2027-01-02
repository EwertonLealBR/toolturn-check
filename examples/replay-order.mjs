// Standalone Node 18+ test for a full-history filter, never a live tool runner.
// Item shapes: https://developers.openai.com/api/docs/guides/function-calling
import { isDeepStrictEqual } from 'node:util';

function fixtures() {
  const question = content => ({ type: 'message', role: 'user', content });
  const call = call_id => ({ type: 'function_call', call_id, name: 'lookup', arguments: '{}' });
  const result = (call_id, output) => ({ type: 'function_call_output', call_id, output });
  const q = question('First'), next = question('Next');
  const a = call('a'), b = call('b');
  const old = result('a', 'old'), fresh = result('a', 'fresh'), other = result('b', 'other');
  return [
    ['clean', [q, a, fresh], []],
    ['before-call', [q, old, a, fresh], [1]],
    ['duplicate', [q, a, fresh, old], [3]],
    ['earlier-question', [q, old, next, a, fresh], [1]],
    ['later-question', [q, a, fresh, next, old], [4]],
    ['reused', [q, a, old, next, call('a'), fresh], []],
    ['parallel', [q, a, b, other, fresh], []],
    ['parallel-stale', [q, b, old, other, next, a, fresh], [2]],
  ];
}

/**
 * Test a non-mutating filter for complete, self-contained Responses replays.
 * Keep the first matching output in order and remove unpaired outputs only.
 * Reuse across questions is intentional. No server-side history or async calls.
 */
export async function verifyReplayOrder(filter) {
  if (typeof filter !== 'function') throw new TypeError('filter must be a function');
  const cases = fixtures();
  for (const [label, original, remove] of cases) {
    const input = structuredClone(original);
    const actual = await filter(input);
    if (!isDeepStrictEqual(original, input)) throw new Error(label + ': mutated input');
    if (!Array.isArray(actual)) throw new TypeError(label + ': expected an array');
    const expected = original.filter((_, i) => !remove.includes(i));
    if (!isDeepStrictEqual(expected, actual)) {
      const index = expected.findIndex((item, i) => !isDeepStrictEqual(item, actual[i]));
      throw new Error(label + ': unexpected replay at item ' + (index < 0 ? expected.length : index));
    }
  }
  return cases.length;
}
