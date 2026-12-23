// The fixture's legal starts are checked against the Python library in test_pairing_cases.py.
export function compare(row, limit) {
  if (row.starts === null) return null;
  if (!Number.isInteger(limit) || limit < 0) throw new RangeError('Invalid message count');
  const n = row.request.messages.length;
  const simple = Math.max(0, n - limit);
  const atMost = row.starts.find(i => i >= simple);
  const atLeast = row.starts.filter(i => i <= simple).pop();
  if (atMost === undefined || atLeast === undefined) throw new Error('Missing boundary');
  return { limit, simple, atMost, atLeast };
}

export function cliExample(row, limit) {
  if (!['openai', 'anthropic'].includes(row.provider) || typeof row.id !== 'string' ||
      !/^[a-zA-Z0-9][a-zA-Z0-9-]*$/.test(row.id) || !Number.isSafeInteger(limit) || limit < 0) {
    throw new Error('Invalid CLI example');
  }
  const filename = row.id + '.json';
  const flag = row.starts === null ? '' : ' --at-most ' + limit;
  return {
    filename,
    href: 'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(row.request, null, 2)),
    command: 'toolturn-check ' + row.provider + ' ' + filename + flag + ' --json',
  };
}

export function selection(hash, cases) {
  const [lang, id, raw] = hash.replace(/^#/, '').split('/');
  const row = cases.find(c => c.id === id) ?? cases[0];
  const max = row.request.messages.length;
  const limit = /^\d+$/.test(raw) ? Math.min(Number(raw), max) : Math.min(2, max);
  return { pt: lang === 'pt', row, limit };
}

const labels = {
  'parallel-reversed': ['Parallel calls, B first', 'Paralelas, B antes de A'],
  'only-batch': ['One batch with no reply', 'Grupo sem resposta final'],
  'id-reused-later': ['Reused ID', 'ID reutilizado'],
  'consecutive-batches': ['Back-to-back batches', 'Grupos consecutivos'],
  'text-only': ['Text only', 'Apenas texto'],
  'with-followup-BA': ['Results B, A and a question', 'Respostas B, A e pergunta'],
  'with-followup-AB': ['Results A, B and a question', 'Respostas A, B e pergunta'],
  'results-only-BA': ['Results B, A', 'Respostas B, A'],
  'results-only-AB': ['Results A, B', 'Respostas A, B'],
  'error-still-answers': ['A tool reports an error', 'Ferramenta retorna erro'],
  'image-after-results': ['Image after results', 'Imagem depois das respostas'],
  'id-reused-around-developer': ['ID across an instruction', 'ID repetido entre turnos'],
  'duplicate-call': ['Duplicate call', 'Chamada duplicada'],
  'duplicate-result': ['Duplicate result', 'Resposta duplicada'],
  'extra-result': ['Unexpected result C', 'Resposta C sem chamada'],
  'orphan': ['Result without a call', 'Resposta sem chamada'],
  'pending': ['Missing result', 'Resposta ausente'],
  'interrupted': ['Interrupted batch', 'Grupo interrompido'],
  'wrong-id': ['Wrong ID', 'ID incorreto'],
  'text-between-BA': ['Text between B and A', 'Texto entre B e A'],
  'text-between-AB': ['Text between A and B', 'Texto entre A e B'],
  'developer-boundary': ['Instruction before result', 'Instrução antes da resposta'],
  'image-between-results': ['Image between results', 'Imagem entre as respostas'],
};

export function label(row, pt) {
  const key = row.id.slice(row.provider.length + 1);
  return labels[key]?.[Number(pt)] ?? row.id;
}

const $ = id => document.getElementById(id);
const translations = {
  'Compare two routes.': 'Compare duas rotas.',
  'Route B is shorter.': 'A rota B é mais curta.',
  'Keep answers short.': 'Responda de forma breve.',
  'Looking.': 'Consultando.',
  'Which costs less?': 'Qual custa menos?',
};
const hints = {
  'duplicate-call': ['Two calls share an ID in one batch.', 'Duas chamadas do grupo usam o mesmo ID.'],
  'duplicate-result': ['A call received two results.', 'A mesma chamada recebeu duas respostas.'],
  'missing-result': ['A call did not receive its result.', 'Uma chamada ficou sem resposta.'],
  'orphan-result': ['This result has no matching call.', 'Esta resposta ficou sem a chamada correspondente.'],
  'result-after-content': ['Put every tool result before text and images.', 'Coloque todas as respostas de ferramentas antes de textos e imagens.'],
};
function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

// Use the fixture's pointers, not an ID lookup. Duplicate IDs can occur in the same message.
export function messageParts(m, index, findings, pt) {
  const t = (en, br) => pt ? br : en;
  const translate = text => t(text, translations[text] ?? text);
  const call = t('Call ', 'Chamada ');
  const result = t('Result ', 'Resposta ');
  function part(text, suffix) {
    const path = '/messages/' + index + suffix;
    const finding = findings.find(f => f.path === path || f.path.startsWith(path + '/'));
    return { text, finding };
  }
  if (m.tool_calls) return m.tool_calls.map((p, i) => part(call + p.id, '/tool_calls/' + i));
  if (m.role === 'tool') return [part(result + m.tool_call_id, '/tool_call_id')];
  if (!Array.isArray(m.content)) return [part(translate(m.content), '/content')];
  return m.content.map((p, i) => {
    const path = '/content/' + i;
    if (p.type === 'tool_use') return part(call + p.id, path);
    if (p.type === 'tool_result') {
      const error = p.is_error ? t(' (error)', ' (erro)') : '';
      return part(result + p.tool_use_id + error, path);
    }
    return part(p.type === 'image' ? t('Image', 'Imagem') : translate(p.text), path);
  });
}

function messageLine(tag, m, index, findings, pt) {
  const line = element(tag, '', 'message');
  const body = element('span', '');
  messageParts(m, index, findings, pt).forEach(({ text, finding }, i) => {
    if (i) body.append(' · ');
    body.append(finding ? element('mark', (pt ? 'Erro: ' : 'Error: ') + text) : text);
  });
  line.append(element('span', index, 'index'), element('span', m.role, 'role'), body);
  return line;
}

export async function start() {
  const response = await fetch('./pairing-cases.json', { credentials: 'omit' });
  if (!response.ok) throw new Error('Cannot load history fixtures');
  const corpus = await response.json();
  if (corpus.version !== 1 || !corpus.cases.length) throw new Error('Unknown corpus');
  const cases = corpus.cases;
  let { pt, row, limit } = selection(location.hash, cases);
  const t = (en, br) => pt ? br : en;
  const set = (id, text) => { $(id).textContent = text; };
  function setup() {
    document.documentElement.lang = pt ? 'pt-BR' : 'en';
    document.title = t('History cuts', 'Cortes de histórico') + ' · toolturn-check';
    set('language', t('PT-BR', 'English'));
    $('language').lang = pt ? 'en' : 'pt-BR';
    set('title', t('Which messages can stay?', 'Quais mensagens podem ficar?'));
    set('caseLabel', t('Synthetic conversation', 'Conversa fictícia'));
    set('limitLabel', t('Message limit', 'Limite de mensagens'));
    $('less').setAttribute('aria-label', t('One fewer message', 'Uma mensagem a menos'));
    $('more').setAttribute('aria-label', t('One more message', 'Uma mensagem a mais'));
    set('copy', t('Copy test JSON', 'Copiar teste JSON'));
    set('link', t('Copy link', 'Copiar link'));
    set('run', t('Run this case in the terminal', 'Testar este caso no terminal'));
    set('how', t('With toolturn-check installed, run this in the folder where you saved the file.',
                 'Com o toolturn-check instalado, rode o comando na pasta onde salvou o arquivo.'));
    set('toggle', t('Inspect the input and expected result', 'Ver a entrada e o resultado esperado'));
    set('note', t('This checks tool pairing only. Verify the starting role, token budget and context separately. All inputs are synthetic.',
                  'O teste verifica só o pareamento. Confira também o papel inicial, os tokens e o contexto. Os exemplos são fictícios e o JSON mantém o texto original em inglês.'));
    set('kit', t('Download offline kit', 'Baixar kit offline'));
    set('guide', t('GitHub guide', 'Guia no GitHub'));
    $('guide').href = 'https://github.com/EwertonLealBR/toolturn-check' + (pt ? '/blob/main/README.pt-BR.md' : '');
    set('cases', t('All cases', 'Todos os casos') + ' (JSON)');
    $('example').replaceChildren();
    for (const invalid of [false, true]) {
      for (const provider of ['openai', 'anthropic']) {
        const group = document.createElement('optgroup');
        const name = provider === 'openai' ? 'OpenAI' : 'Anthropic';
        group.label = name + ' · ' + (invalid ? t('Pairing errors', 'Erros de pareamento') : t('History cuts', 'Cortes de histórico'));
        for (const c of cases.filter(c => c.provider === provider && !!c.findings.length === invalid)) {
          group.append(new Option(name + ' · ' + label(c, pt), c.id));
        }
        $('example').append(group);
      }
    }
  }

  function render() {
    const messages = row.request.messages;
    const plan = compare(row, limit);
    const split = plan && plan.simple !== plan.atMost;
    $('example').value = row.id;
    $('adjust').hidden = !plan;
    $('limit').max = messages.length;
    $('limit').value = limit;
    $('less').disabled = limit === 0;
    $('more').disabled = limit === messages.length;
    set('count', limit);
    set('feedback', '');
    $('summary').classList.toggle('warn', !plan || split);
    $('grid').hidden = $('key').hidden = !plan;
    $('trace').hidden = $('issues').hidden = !!plan;
    $('trace').replaceChildren();
    $('issues').replaceChildren();
    $('rows').replaceChildren();
    $('heads').replaceChildren();
    if (!plan) {
      set('intro', t('Inspect a broken conversation and copy the test or download the original request.',
                     'Veja o problema e copie o teste ou baixe a entrada original.'));
      set('result', t('Fix the history before trimming', 'Corrija o histórico antes do corte'));
      const hint = hints[row.findings[0].code];
      set('explain', hint ? t(...hint) : t('Check the paths below.', 'Confira os caminhos abaixo.'));
      messages.forEach((m, i) => $('trace').append(messageLine('li', m, i, row.findings, pt)));
      for (const f of row.findings) $('issues').append(element('li', f.code + ' · ' + f.path));
    } else {
      set('intro', t('Adjust the limit to see when a result loses its tool call.',
                     'Ajuste o limite para ver quando uma resposta perde a chamada original.'));
      const { simple, atMost, atLeast } = plan;
      const n = messages.length;
      set('result', split ? t('A simple cut breaks the batch', 'O corte simples quebra o grupo')
                          : t('This cut keeps the pairs intact', 'Este corte preserva os pares'));
      const kept = n - atMost;
      let note = split
        ? t('A hard cap keeps ' + kept + (kept === 1 ? ' message.' : ' messages.') + ' For a minimum of ' + limit + ', keep ' + (n - atLeast) + '.',
            'Com o limite máximo, ' + (kept === 1 ? 'fica 1 mensagem.' : 'ficam ' + kept + ' mensagens.') + ' Para manter pelo menos ' + limit + ', guarde ' + (n - atLeast) + '.')
        : t('All three choices start at index ' + simple + '.', 'As três opções começam no índice ' + simple + '.');
      if (atMost === n) note = t('The capped history is empty.', 'Com esse limite, o histórico fica vazio.') +
        (split ? t(' Keep ' + (n - atLeast) + ' to include the batch.', ' Guarde ' + (n - atLeast) + ' para incluir o grupo.') : '');
      if (split && row.id.includes('with-followup')) {
        note += t(' The follow-up question goes with the results.', ' A pergunta seguinte sai junto com as respostas.');
      }
      set('explain', note);
      const header = document.createElement('tr');
      const first = element('th', t('Original messages', 'Mensagens originais'));
      first.scope = 'col';
      header.append(first);
      const starts = [simple, atMost, atLeast];
      [t('Simple', 'Simples'), t('At most', 'Máximo'), t('At least', 'Mínimo')].forEach((name, k) => {
        const th = element('th', name);
        th.scope = 'col';
        th.append(element('b', n - starts[k], split && k === 0 ? 'split' : ''));
        header.append(th);
      });
      $('heads').append(header);
      messages.forEach((m, i) => {
        const tr = document.createElement('tr');
        const cell = document.createElement('th');
        cell.scope = 'row';
        cell.append(messageLine('span', m, i, row.findings, pt));
        tr.append(cell);
        starts.forEach((start, k) => {
          const td = document.createElement('td');
          const broken = split && k === 0 && i >= simple && i < atMost;
          const mark = element('span', i < start ? '–' : broken ? '!' : '✓',
                               i < start ? '' : broken ? 'mark split' : 'mark');
          mark.setAttribute('role', 'img');
          mark.setAttribute('aria-label', i < start ? t('Dropped', 'Fora') : broken
            ? t('Kept without its call', 'Mantida sem a chamada') : t('Kept', 'Mantida'));
          td.append(mark);
          tr.append(td);
        });
        $('rows').append(tr);
      });
      set('key', t('✓ kept   ·   – dropped   ·   ! result kept without its call',
                   '✓ mantida   ·   – fora   ·   ! resposta sem a chamada'));
    }
    set('json', JSON.stringify(plan ? { ...row, cut: plan } : row, null, 2));
    const input = cliExample(row, limit);
    $('request').download = input.filename;
    $('request').href = input.href;
    set('request', t('Download ', 'Baixar ') + input.filename);
    set('command', input.command);
    set('expected', plan
      ? t('The start field should be ', 'O campo start deve ser ') + plan.atMost + '.'
      : t('Expect exit code 1 and the findings above.', 'O comando deve retornar o código 1 e os erros acima.'));
    const hash = '#' + t('en', 'pt') + '/' + row.id + (plan ? '/' + limit : '');
    if (location.hash !== hash) history.replaceState(null, '', hash);
  }

  $('example').onchange = e => {
    row = cases.find(c => c.id === e.target.value);
    limit = Math.min(row.request.messages.length, 2);
    render();
  };
  $('limit').oninput = e => { limit = e.target.valueAsNumber; render(); };
  $('more').onclick = () => { limit++; render(); };
  $('less').onclick = () => { limit--; render(); };
  $('language').onclick = () => { pt = !pt; setup(); render(); };
  window.addEventListener('hashchange', () => {
    ({ pt, row, limit } = selection(location.hash, cases));
    setup();
    render();
  });
  async function copy(text, isLink) {
    try {
      await navigator.clipboard.writeText(text);
      set('feedback', isLink ? t('Link copied', 'Link copiado') : t('Test copied', 'Teste copiado'));
    } catch {
      if (!isLink) {
        $('data').open = true;
        $('json').focus();
      }
      set('feedback', isLink ? t('Copy the address from your browser.', 'Copie o endereço do navegador.')
                             : t('Select the JSON below to copy it.', 'Selecione o JSON abaixo para copiar.'));
    }
  }
  $('copy').onclick = () => copy($('json').textContent, false);
  $('link').onclick = () => copy(location.origin + location.pathname + location.hash, true);
  setup();
  render();
  $('language').hidden = $('panel').hidden = false;
}

if (typeof document !== 'undefined') {
  start().catch(() => {
    $('intro').textContent = 'Could not load the cases. Download the kit below. / Não foi possível carregar os casos. Baixe o kit abaixo.';
  });
}
