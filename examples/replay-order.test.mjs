import test from 'node:test';
import assert from 'node:assert/strict';
import { verifyReplayOrder } from './replay-order.mjs';

// A reference for these tiny synchronous fixtures only.
function scoped(items) {
  const pending = new Set();
  return items.filter(item => {
    if (item.role === 'user') pending.clear();
    if (item.type === 'function_call') pending.add(item.call_id);
    return item.type !== 'function_call_output' || pending.delete(item.call_id);
  });
}

test('a fresh ID can be reused after a question', async () => {
  assert.equal(await verifyReplayOrder(async items => scoped(items)), 8);
});

test('a set built from the entire input accepts a result before its call', async () => {
  await assert.rejects(verifyReplayOrder(items => {
    const ids = new Set(items.filter(i => i.type === 'function_call').map(i => i.call_id));
    return items.filter(i => i.type !== 'function_call_output' || ids.has(i.call_id));
  }), /before-call/);
});

test('one call cannot authorize two replies', async () => {
  await assert.rejects(verifyReplayOrder(items => {
    const ids = new Set();
    return items.filter(i => {
      if (i.role === 'user') ids.clear();
      if (i.type === 'function_call') ids.add(i.call_id);
      return i.type !== 'function_call_output' || ids.has(i.call_id);
    });
  }), /duplicate/);
});

test('keeping the last duplicate can overwrite a real result', async () => {
  await assert.rejects(verifyReplayOrder(items => {
    const out = structuredClone(scoped(items));
    if (items.at(-1).output === 'old' && items.at(-2).output === 'fresh') {
      out.at(-1).output = 'old';
    }
    return out;
  }), /duplicate: unexpected replay at item 2/);
});

test('the next question does not justify a stale parallel output', async () => {
  await assert.rejects(verifyReplayOrder(items => {
    if (items[1].call_id === 'b' && items[2].call_id === 'a') return items;
    return scoped(items);
  }), /parallel-stale/);
});

test('two complete rounds cannot trade answers even if IDs match', async () => {
  await assert.rejects(verifyReplayOrder(items => {
    const out = structuredClone(scoped(items));
    const replies = out.filter(i => i.type === 'function_call_output' && i.call_id === 'a');
    if (replies.length === 2) [replies[0].output, replies[1].output] = [replies[1].output, replies[0].output];
    return out;
  }), /reused/);
});

test('a correct count can hide the loss of a parallel sibling', async () => {
  await assert.rejects(verifyReplayOrder(items => {
    const out = structuredClone(scoped(items));
    for (const i of out) if (i.type === 'function_call_output' && i.call_id === 'b') i.call_id = 'a';
    return out;
  }), /parallel/);
});

test('rejects mutated input and diagnostics exclude payloads', async () => {
  await assert.rejects(verifyReplayOrder(items => {
    items[0].content = 'PRIVATE';
    return scoped(items);
  }), /mutated/);
  await assert.rejects(verifyReplayOrder(() => [{ private: 'PRIVATE' }]), e =>
    /clean/.test(e.message) && !e.message.includes('PRIVATE'));
});

test('requires a callback and an array, including for async adapters', async () => {
  await assert.rejects(verifyReplayOrder(null), TypeError);
  await assert.rejects(verifyReplayOrder(async () => undefined), /array/);
});
