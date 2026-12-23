import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { cliExample, compare, label, messageParts, selection } from './cut-lab.mjs';

const { cases } = JSON.parse(readFileSync(new URL('./pairing-cases.json', import.meta.url)));
const first = cases.find(c => c.id === 'openai-parallel-reversed');

test('the CLI download contains only the original request, even for invalid histories', () => {
  for (const row of cases) {
    const before = structuredClone(row);
    for (let limit = 0; limit <= row.request.messages.length; limit++) {
      const { filename, href, command } = cliExample(row, limit);
      const prefix = 'data:application/json;charset=utf-8,';
      assert.ok(href.startsWith(prefix));
      assert.deepEqual(JSON.parse(decodeURIComponent(href.slice(prefix.length))), before.request);
      assert.equal(filename, row.id + '.json');
      const flag = row.findings.length ? '' : ' --at-most ' + limit;
      assert.equal(command, 'toolturn-check ' + row.provider + ' ' + filename + flag + ' --json');
    }
    assert.deepEqual(row, before);
  }
});

test('never interpolate untrusted names or limits into a shell command', () => {
  for (const id of ['../other', 'two words', '-option', 'x;cmd', 'x\ny']) {
    assert.throws(() => cliExample({ ...first, id }, 1));
  }
  assert.throws(() => cliExample({ ...first, provider: 'openai;cmd' }, 1));
  assert.throws(() => cliExample(first, '2;cmd'));
  const special = { ...first, request: { messages: [{ content: 'açúcar + 🌱 #&%?' }] } };
  assert.deepEqual(JSON.parse(decodeURIComponent(cliExample(special, 1).href.split(',')[1])),
                   special.request);
});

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

test('each finding points to exactly one displayed part, including missing and duplicate IDs', () => {
  for (const row of cases) {
    const parts = row.request.messages.flatMap((m, i) => messageParts(m, i, row.findings, false));
    const actual = parts.filter(p => p.finding).map(p => p.finding.path).sort();
    assert.deepEqual(actual, row.findings.map(f => f.path).sort(), row.id);
  }
});

test('only C is unexpected when calls A and B get results B, C, A', () => {
  for (const provider of ['openai', 'anthropic']) {
    const row = cases.find(c => c.id === provider + '-extra-result');
    assert.equal(row.starts, null);
    assert.deepEqual(row.findings.map(f => f.code), ['orphan-result']);
    const messages = structuredClone(row.request.messages);
    for (const pt of [true, false]) {
      const parts = messages.flatMap((m, i) => messageParts(m, i, row.findings, pt));
      const errors = parts.filter(p => p.finding);
      assert.deepEqual(errors.map(p => p.text), [pt ? 'Resposta C' : 'Result C']);
    }
    if (provider === 'openai') messages.splice(3, 1);
    else messages[2].content.splice(1, 1);
    const control = provider === 'openai' ? first : cases.find(c => c.id === 'anthropic-results-only-BA');
    assert.deepEqual({ ...row.request, messages }, control.request);
    assert.deepEqual(control.findings, []);
  }
});
