import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { compare, label, selection } from './cut-lab.mjs';

const { cases } = JSON.parse(readFileSync(new URL('./pairing-cases.json', import.meta.url)));
const first = cases.find(c => c.id === 'openai-parallel-reversed');

test('a two-message slice can leave a result without its call', () => {
  assert.deepEqual(compare(first, 2), { limit: 2, simple: 3, atMost: 4, atLeast: 1 });
  assert.throws(() => compare(first, -1), RangeError);
  assert.throws(() => compare(first, 1.5), RangeError);
});

test('every bilingual deep link selects its case and clamps the count', () => {
  for (const pt of [false, true]) {
    for (const row of cases) {
      assert.notEqual(label(row, pt), row.id);
      const hash = '#' + (pt ? 'pt' : 'en') + '/' + row.id;
      assert.deepEqual(selection(hash + '/0', cases), { pt, row, limit: 0 });
      assert.equal(selection(hash + '/999', cases).limit, row.request.messages.length);
    }
  }
  assert.deepEqual(selection('#unknown/nope/-3', cases), { pt: false, row: cases[0], limit: 2 });
});

test('both policies choose the closest legal starts and never hide errors', () => {
  for (const row of cases) {
    if (row.findings.length) {
      assert.equal(compare(row, 1), null, row.id);
      continue;
    }
    const n = row.request.messages.length;
    for (let limit = 0; limit <= n + 1; limit++) {
      const { simple, atMost, atLeast } = compare(row, limit);
      const lengths = row.starts.map(i => n - i);
      assert.equal(n - simple, Math.min(n, limit));
      assert.equal(n - atMost, Math.max(...lengths.filter(size => size <= limit)));
      assert.equal(n - atLeast, Math.min(...lengths.filter(size => size >= Math.min(n, limit))));
      for (const m of row.request.messages.slice(simple, atMost)) {
        assert.ok(m.role === 'tool' || m.content[0].type === 'tool_result', row.id);
      }
    }
  }
});
