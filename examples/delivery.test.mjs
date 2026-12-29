import assert from 'node:assert/strict';
import test from 'node:test';
import { verifyDelivery } from './delivery.mjs';

const flatten = ({ groups }) => groups.flat();

test('compares exact content by ID across layouts and output orders', async () => {
  const layouts = new Set();
  const total = await verifyDelivery(async batch => {
    layouts.add(batch.groups.map(row => row.length).join(','));
    return flatten(batch).reverse();
  });
  assert.equal(total, 24);
  assert.ok(layouts.has('8'));
  assert.ok(layouts.has('1,1,1,1,1,1,1,1'));
  assert.ok(layouts.has('2,2,2,2'));
});

test('an intact ID and count can hide the missing eighth result', async () => {
  await assert.rejects(verifyDelivery(({ groups }) => {
    if (groups.length > 7) groups[7][0].value = 'PRIVATE stub';
    return groups.flat();
  }), err => {
    assert.match(err.message, /8 calls.*8 rows.*changed value/);
    assert.doesNotMatch(err.message, /PRIVATE/);
    return true;
  });
});

test('detects swapped values even if the input is modified in place', async () => {
  await assert.rejects(verifyDelivery(batch => {
    const rows = flatten(batch);
    [rows[0].value, rows[1].value] = [rows[1].value, rows[0].value];
    return rows;
  }), /changed value/);
});

test('rejects missing, duplicate or foreign results and malformed returns', async () => {
  await assert.rejects(verifyDelivery(batch => flatten(batch).slice(1)), /missing result/);
  await assert.rejects(verifyDelivery(batch => [...flatten(batch), flatten(batch)[0]]), /duplicate/);
  await assert.rejects(verifyDelivery(batch => [...flatten(batch), { id: 'other' }]), /unknown/);
  for (const invalid of [null, {}, [undefined], [42]]) {
    await assert.rejects(verifyDelivery(() => invalid), /invalid/);
  }
});
