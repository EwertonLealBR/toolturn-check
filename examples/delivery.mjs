// A complete parallel turn kept in full. Distinct values catch plausible
// placeholders and swaps that the presence of the IDs alone cannot reveal.
export async function verifyDelivery(render) {
  if (typeof render !== 'function') throw new TypeError('expected a renderer');
  let checked = 0;
  for (const count of [3, 7, 8, 12]) {
    for (const reverse of [false, true]) {
      for (const width of [count, 2, 1]) {
        const calls = Array.from({ length: count }, (_, i) => ({
          id: 'call-' + i, name: 'read', input: { index: i },
        }));
        const expected = new Map(calls.map(({ id }, i) => [id, 'answer ' + (101 + i) + ' 🧩']));
        const rows = Array.from(expected, ([id, value]) => ({ id, value }));
        if (reverse) rows.reverse();
        const groups = [];
        for (let i = 0; i < count; i += width) groups.push(rows.slice(i, i + width));
        const label = count + ' calls, ' + groups.length + ' rows, ' + (reverse ? 'reverse' : 'forward');
        const fail = reason => { throw new Error(label + ': ' + reason); };
        const output = await render({ calls, groups });
        if (!Array.isArray(output)) fail('invalid output');
        const seen = new Set();
        for (const row of output) {
          if (!row || typeof row !== 'object') fail('invalid result');
          const { id, value } = row;
          if (typeof id !== 'string') fail('invalid result');
          if (!expected.has(id)) fail('unknown result');
          if (seen.has(id)) fail('duplicate result');
          if (expected.get(id) !== value) fail('changed value for ' + id);
          seen.add(id);
        }
        if (seen.size !== count) fail('missing result');
        checked++;
      }
    }
  }
  return checked;
}
