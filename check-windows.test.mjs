import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { verify, verifyCases } from './check-windows.mjs';

// Table-backed callbacks exercise the runner, not a second pairing algorithm.
const { cases } = JSON.parse(readFileSync(new URL('./pairing-cases.json', import.meta.url), 'utf8'));
const key = (provider, messages) => JSON.stringify([provider, messages]);
const byInput = new Map(cases.map(row => [key(row.provider, row.request.messages), row]));
function accepts(request, provider) {
  return byInput.get(key(provider, request.messages)).findings.length === 0;
}
function trim(messages, cap, provider) {
  const { starts } = byInput.get(key(provider, messages));
  return messages.slice(starts.find(i => messages.length - i <= cap));
}

test('a consumer can import verifyRepair without running the example tests', () => {
  const script = `
    import { verifyRepair } from './check-windows.mjs';
    console.log(JSON.stringify({ verifyRepair: typeof verifyRepair }));
  `;
  const env = { ...process.env };
  delete env.NODE_TEST_CONTEXT;
  const output = execFileSync(process.execPath, ['--input-type=module', '-e', script], {
    cwd: new URL('.', import.meta.url), encoding: 'utf8', env,
  });
  assert.deepEqual(JSON.parse(output), { verifyRepair: 'function' });
});

test('existing two-callback and trim-only calls still run the full corpus', () => {
  assert.deepEqual(verify(trim, accepts), { windows: 105, validated: 33 });
  assert.deepEqual(verify(trim), { windows: 105, validated: 0 });
});

test('a validator can run by itself on just one provider', () => {
  const counts = verifyCases({
    provider: 'openai',
    accepts(request, provider) {
      assert.equal(provider, 'openai');
      return accepts(request, provider);
    },
  });
  assert.deepEqual(counts, { windows: 0, validated: 13 });
  assert.deepEqual(verifyCases({ accepts }), { windows: 0, validated: 33 });
});

test('filter applies to both callbacks, including invalid histories', () => {
  const counts = verifyCases({ provider: 'anthropic', trim, accepts });
  assert.deepEqual(counts, { windows: 62, validated: 20 });
  assert.deepEqual(verifyCases({ provider: 'openai', trim }), { windows: 43, validated: 0 });
  assert.throws(() => verifyCases({ provider: 'anthropic', accepts: () => true }),
    /anthropic-duplicate-call/);
});

test('rejects typos and missing callbacks instead of passing with no cases', () => {
  assert.throws(() => verifyCases({ provider: 'open-ai', accepts }), /provider/);
  assert.throws(() => verifyCases({}), /callback/);
  assert.throws(() => verify(undefined, accepts), /trim/);
  assert.throws(() => verifyCases({ trim: true, accepts }), /trim/);
  assert.throws(() => verifyCases({ trim, accepts: 'yes' }), /accepts/);
});

test('catches mutation even if the answer is correct and isolates later runs', () => {
  const destructive = (request, provider) => {
    const result = accepts(request, provider);
    request.messages.length = 0;
    return result;
  };
  assert.throws(() => verifyCases({ accepts: destructive }), /openai-parallel-reversed mutated input/);
  assert.deepEqual(verifyCases({ accepts }), { windows: 0, validated: 33 });
});
