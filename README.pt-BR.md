# toolturn-check

[English](README.md) · Python 3.10 ou superior · Sem dependências de execução

Ao encurtar o histórico de um agente, é fácil guardar a resposta de uma ferramenta e apagar a chamada correspondente. A ferramenta identifica esse corte antes de enviar a conversa para o modelo. Tudo roda localmente.

**[Compare os cortes no navegador](https://ewertonlealbr.github.io/toolturn-check/#pt/openai-parallel-reversed/2)** · [Veja quando a pergunta seguinte some no Claude](https://ewertonlealbr.github.io/toolturn-check/#pt/anthropic-with-followup-BA/1)

Mude o limite de mensagens e copie o teste em JSON. Em históricos válidos, `cut.simple`, `cut.atMost` e `cut.atLeast` indicam índices iniciais em `request.messages`, contados a partir de zero. Por exemplo, `messages.slice(cut.atMost)` mantém o maior trecho final íntegro dentro do limite. Históricos com erro mostram os diagnósticos e ficam sem corte. A página usa apenas os exemplos fictícios do repositório.

Para reproduzir um caso, abra **Testar este caso no terminal**. Baixe a entrada e execute o comando indicado na pasta do arquivo após instalar a ferramenta. **Copiar teste JSON** inclui os resultados esperados para testes. O comando lê apenas a entrada.

## Teste sem clonar o repositório

Em um ambiente virtual novo, use o [comando de instalação da versão 0.6.1 com verificação SHA-256](https://github.com/EwertonLealBR/toolturn-check/blob/v0.6.1/INSTALL.md). Os testes abaixo rodam offline no Bash ou PowerShell 7.

Duas ferramentas respondem na ordem inversa. Os IDs ainda formam pares. Este exemplo mínimo testa só o pareamento e deve devolver `"findings": []` e código de saída 0.

```sh
echo '{"messages":[{"role":"assistant","tool_calls":[{"id":"a"},{"id":"b"}]},{"role":"tool","tool_call_id":"b","content":"2"},{"role":"tool","tool_call_id":"a","content":"1"}]}' | python -I -m toolturn openai - --json
```

Agora retire a resposta de A. Rode este teste separadamente. Ele deve sair com código 1 e apontar `missing-result` em `/messages/0/tool_calls/0/id`.

```sh
echo '{"messages":[{"role":"assistant","tool_calls":[{"id":"a"},{"id":"b"}]},{"role":"tool","tool_call_id":"b","content":"2"}]}' | python -I -m toolturn openai - --json
```

[Use o validador na sua CI](#valide-o-histórico-na-ci) ou importe as quatro funções de teste da biblioteca.

## Teste os exemplos mais recentes

Para os exemplos de Pydantic AI, Responses API, [remoção de uma chamada específica](test_selective_pruning.py) e LangChain, baixe o [ZIP do código atual](https://github.com/EwertonLealBR/toolturn-check/archive/refs/heads/main.zip). Esses exemplos surgiram depois da versão 0.5.0. Abra a pasta extraída que contém este README e rode os três primeiros apenas com Python.

```sh
python -m unittest -v test_pydantic_stream test_responses_round test_selective_pruning
```

## Um gateway pode trocar duas respostas sem quebrar o pareamento dos IDs?

Sim. O gateway pode encurtar os dois IDs corretamente e depois atribuir a primeira resposta à chamada errada. Cada ID continua aparecendo uma vez de cada lado. [Este teste](test_id_rewrite.py) usa uma entrada e uma resposta distintas por consulta para detectar a troca mesmo quando as respostas chegam fora de ordem.

Rode `python -m unittest -v test_id_rewrite` no ZIP do código atual. Para testar seu adaptador, passe `batch(sources, replies)` por ele e chame `verify_batch(outgoing_messages, sources)` com as mensagens resultantes de Chat Completions. Use um lote fictício com textos distintos em `sources` e os mesmos textos em qualquer ordem em `replies`. O exemplo pressupõe que o gateway preserve os argumentos das consultas e o texto das respostas. Dispensa chave de API.

**Recuperação de um ID de resposta ausente.** Se o adaptador oferece essa função, importe `verify_reply_recovery` de `test_id_rewrite` na cópia do código e execute `verify_reply_recovery(convert)`. A função `convert` recebe uma lista nova de mensagens e devolve um lote completo no formato Chat Completions. Mantenha a entrada incompleta fora da rede. Para duas ou três consultas, o teste percorre todas as ordens de resposta com os IDs presentes (8 controles) e com um ID de resposta ausente (22 casos). Se a segunda resposta pertence explicitamente a A, a primeira não pode ficar com A só por chegar antes. Os IDs e a ordem podem mudar. Cada consulta deve receber apenas a mesma fonte. Espaços no JSON podem mudar. Preserve o texto das respostas. Pule o exemplo se o adaptador rejeita IDs ausentes de propósito. O teste não identifica a origem de resultados reais arbitrários.

## Uma rodada de ferramentas pode desaparecer no segundo resumo?

Rode `python -m unittest -v test_compaction` no mesmo ZIP do código. [Neste exemplo](test_compaction.py), a mensagem com o resumo anterior também contém duas chamadas de ferramentas. Se ela e os resultados sumirem juntos, o histórico continua válido. Até o conjunto de IDs dos resultados permanece igual porque outra rodada reutiliza esses IDs.

A cada passagem, chame `check_compaction(before, sent, kept)` com uma cópia do histórico anterior à edição, as mensagens exatas enviadas ao resumidor e as que ficaram. Se as quatro primeiras mensagens forem fixas, inclua essas mensagens em `before` e `kept` e passe `protected_rows=4`. Conte mensagens, não chamadas.

Use mensagens fictícias no formato Chat Completions. O teste exige lotes inteiros na ordem original, sem sobreposição ou reescrita dos resultados. Ele ignora a prosa e não distingue lotes idênticos. [Relato relacionado no Hermes Agent](https://github.com/NousResearch/hermes-agent/issues/123625).

## Experimente sem internet

O [ZIP offline da versão 0.6.1](https://github.com/EwertonLealBR/toolturn-check/releases/tag/v0.6.1) inclui o teste de duas compactações e os exemplos daquela versão. Para executar as integrações com Pydantic AI e LangChain, instale as bibliotecas opcionais separadamente.

- **ZIP** com os exemplos, 35 conversas e testes para Python, Node e Go. Extraia e abra a pasta deste README. Rode `python toolturn.py openai examples/parallel.json --at-most 2` ou `node check-windows.mjs`. A demonstração em Node detecta um corte que separa chamadas paralelas das respostas.
- **Wheel do Python** com a biblioteca, as funções de teste e o comando de terminal. Rode `python -m pip install --no-index --no-deps ./toolturn_check-0.6.1-py3-none-any.whl` na pasta do download.

### Teste seu próprio código em Python

O pacote inclui quatro verificações locais. Importe as funções nos seus testes sem copiar arquivos do repositório. Cada uma lança `AssertionError` na primeira divergência. Este exemplo preserva a última pergunta em texto simples e suas rodadas de ferramentas nas mensagens sintéticas.

```python
from toolturn_contracts import verify_active_turn

def current_turn(messages):
    start = max(i for i, m in enumerate(messages)
                if m["role"] == "user" and isinstance(m["content"], str))
    return messages[start:]

for provider in ("openai", "anthropic"):
    verify_active_turn(current_turn, provider)
```

Substitua `current_turn` pela sua função. Experimente `lambda messages: messages[-1:]` para ver uma falha. Consulte [toolturn_contracts.py](toolturn_contracts.py) para usar `verify_repair` e `verify_owners`.

## A resposta por streaming ficou no histórico?

No Pydantic AI, o resultado restaurado pode mostrar a resposta certa mesmo que ela tenha sumido da conversa. [Compare uma cópia do turno com o histórico restaurado](test_pydantic_stream.py) depois de salvar e ler o JSON. O exemplo confere os IDs das ferramentas e a sequência completa das partes. Assim ele também detecta a perda de uma resposta de texto ou de uma rodada inteira. Rode `python -m unittest -v test_pydantic_stream` sem o SDK. O exemplo cobre mensagens separadas de pergunta, texto, chamada e retorno. Mensagens mistas e novas tentativas ficam fora do escopo.

A conferência também distingue valores em estruturas JSON aninhadas, como `false` e `0`, nos argumentos e resultados das ferramentas. Por padrão, o Python considera os dois iguais. Neste exemplo, a troca de `1` por `1.0` também conta como alteração. A verificação não interpreta JSON dentro de textos.

Mesmo com os IDs corretos, o exemplo confere as partes a partir da última pergunta do usuário. Ele distingue a falta da mensagem final de texto de uma mudança no agrupamento de partes idênticas. Os dois casos falham na comparação estrita. A numeração começa em 1 e segue entre as mensagens desse turno. O aviso omite o conteúdo e os IDs.

Com `pydantic-ai-slim` instalado, rode `python test_pydantic_stream.py --compare-reads` na raiz do projeto. Também dá para copiar o arquivo do link para a pasta de testes com o toolturn-check 0.6.1 instalado. O pacote não inclui o exemplo. Ele usa um `FunctionModel` local e oito conversas simuladas. Dispensa chave de API.

Nas versões 2.83.0, 2.84.0 e 2.85.0, as duas falhas ocorreram ao reduzir o histórico e ler `stream.result` pela primeira vez dentro do bloco. Na saída de texto, sumiu a última resposta. Na saída estruturada, sobrou um resultado sem chamada. Os quatro casos que esperaram o fim do bloco passaram. Todos salvam o JSON após a saída. A comparação retorna 1 se houver divergência e 0 se os oito casos passarem.

## A segunda resposta pediu outra função?

Na [Responses API](https://developers.openai.com/api/docs/guides/function-calling), uma consulta pode trazer os dados de que o modelo precisa para pedir uma estimativa de custo. Se o laço parar depois da consulta, a estimativa fica sem resposta. Na raiz do projeto, rode `python -m unittest -v test_responses_round` ou copie [este teste](test_responses_round.py) para sua pasta de testes com o toolturn-check 0.5.0 instalado.

```python
from test_responses_round import check_round

output = [{"type": "reasoning"}, {"type": "function_call", "id": "fc_2", "call_id": "cost"}]
print(check_round(output, []))  # missing-result em /output/1/call_id
print(check_round(output, [{"type": "function_call_output", "call_id": "cost", "output": "42"}]))  # ()
```

Confira cada `response.output` concluído separadamente, passando apenas os resultados novos daquela rodada. Use uma lista vazia se o laço parar. O exemplo lê dicionários e objetos do SDK Python, ignora itens de raciocínio e mensagens ao formar os pares e recusa chamadas assíncronas e tipos de item sem suporte. Internamente, adapta os IDs ao verificador de Chat. Preserve os itens originais nas requisições à API. O teste não verifica o conteúdo das respostas, não detecta uma rodada inteira omitida nem distingue um resultado antigo com o mesmo ID. A linha de comando continua recebendo históricos de mensagens.

**E se o ID estiver certo e o tipo da resposta estiver errado?** O [resultado de uma ferramenta personalizada](https://github.com/openai/openai-python/blob/main/src/openai/types/responses/response_custom_tool_call_output_param.py) usa `custom_tool_call_output`. Se um intermediário enviar a chamada como função, também precisa converter o resultado. Confira os dois lados depois da conversão.

```python
from test_responses_round import check_round

calls = [{"type": "custom_tool_call", "call_id": "a", "name": "patch", "input": "demo"}]
reply = {"type": "function_call_output", "call_id": "a", "output": "ok"}
assert check_round(calls, [reply])[0].code == "wrong-output-type"
reply["type"] = "custom_tool_call_output"
assert check_round(calls, [reply]) == ()
```

Use o código atual para este exemplo. O verificador mostra primeiro os problemas de ID. Se duas chamadas ficarem com o mesmo ID após um corte, resolva essa colisão antes de comparar os tipos. Os resultados podem chegar em qualquer ordem. A verificação pressupõe IDs únicos em um lote síncrono.

**Uma chamada futura pode validar um resultado antigo por engano?** Um filtro que reúna todos os IDs de antemão pode conservar uma resposta que sobrou depois de cortar o histórico. Teste o filtro com oito [entradas de Responses](https://developers.openai.com/api/docs/guides/function-calling) pequenas e independentes. Salve [replay-order.mjs](examples/replay-order.mjs) ao lado do teste em Node 18 ou superior.

```js
import { verifyReplayOrder } from './replay-order.mjs';

await verifyReplayOrder(items => filterReplay(items)); // seu filtro local
```

O teste espera receber uma lista com o primeiro resultado correspondente após cada chamada, preservando a ordem dos demais itens. Verifica respostas paralelas em ordem inversa, resultados duplicados e o mesmo ID em duas rodadas completas com respostas diferentes. Mantenha a entrada intacta. Essa regra serve para remover resultados avulsos em históricos completos de funções síncronas. Evite usá-la se houver reescrita de IDs, respostas faltantes, ferramentas assíncronas ou continuações com `previous_response_id`, nas quais o servidor pode já ter a chamada.

## Teste outra implementação sem Python

[35 conversas fictícias](pairing-cases.json) · [Adaptador para Node](check-windows.mjs) · Sem modelo nem credenciais

Duas chamadas, A e B, recebem três respostas, B, C e A. Conferir apenas se A e B foram respondidas deixa C passar. Veja onde C aparece em [OpenAI](https://ewertonlealbr.github.io/toolturn-check/#pt/openai-extra-result) e [Anthropic](https://ewertonlealbr.github.io/toolturn-check/#pt/anthropic-extra-result). Remova só C para obter um histórico válido.

O JSON funciona em qualquer linguagem. Cada caso informa o provedor, parte de uma requisição, os erros esperados com código e caminho JSON Pointer e os índices `starts` em que é possível começar o trecho final de `request.messages` sem separar chamadas e respostas. Inclui o trecho vazio. Históricos inválidos têm `starts: null`. Instruções de sistema fora da lista de mensagens não entram na conta. Os casos verificam apenas o pareamento.

Em `anthropic-with-followup-BA`, a mesma mensagem do usuário contém duas respostas de ferramentas e a pergunta “Qual é mais barato?”. Com limite de uma mensagem, só cabe o trecho vazio. Se precisar manter a pergunta, pare e ajuste o limite. Enviar apenas a última mensagem deixaria as duas respostas sem suas chamadas.

Execute `node check-windows.mjs` no Node 18 ou superior para ver a falha de um corte simples. Salve os dois arquivos juntos para testar seu adaptador síncrono em 105 janelas de 17 históricos válidos. O validador opcional também recebe os 18 históricos com erros.

```js
import { verify } from './check-windows.mjs';
import { trim, accepts } from './meu-adaptador.mjs'; // suas funções

// trim(messages, cap, provider) devolve um novo array com o maior trecho final íntegro dentro do limite.
// accepts(request, provider) devolve true se os pares de ferramentas síncronas estiverem íntegros.
console.log(verify(trim, accepts)); // { windows: 105, validated: 35 }
```

Se você só valida históricos da OpenAI, pode pular os cortes e os casos da Anthropic.

```js
import { verifyCases } from './check-windows.mjs';
import { accepts } from './meu-adaptador.mjs';

console.log(verifyCases({ provider: 'openai', accepts })); // { windows: 0, validated: 14 }
```

Passe `trim`, `accepts` ou ambos. Omita `provider` para testar os dois formatos. Por exemplo, `verifyCases({ provider: 'anthropic', trim })` testa 62 cortes. As duas funções devem preservar a entrada. Rode `node --test check-windows.test.mjs` para testar o próprio adaptador.

O caso de identificador repetido vem do [Pocket Agent](https://github.com/kiol4691/pocket-agent/pull/3). Os casos com conteúdo misto exercitam uma [questão de projeto do Frayproof](https://github.com/ImadC9/frayproof/issues/3). Todos usam exemplos inventados.

Dois casos vêm do [teste de ordem da imagem](https://github.com/EwertonLealBR/toolturn-check/pull/3). Se a imagem ficar entre as duas respostas, a segunda estará fora de ordem em `/messages/1/content/2`. O conteúdo da imagem fica vazio porque o teste local verifica apenas o pareamento. No [teste de reutilização de ID](https://github.com/EwertonLealBR/toolturn-check/pull/4), o limite de cinco mensagens preserva a instrução de desenvolvedor no índice 2. Com quatro, o trecho começa no índice 3. Os três grupos usam o mesmo ID.

## Uma rodada inteira pode sumir mesmo com os pares corretos?

Sim. Uma pergunta exige uma consulta A e depois uma consulta B. Apagar A e sua resposta mantém o par B completo e a última mensagem intacta. Esse [caso discutido no ChatFlow](https://github.com/GustavoBaranda/chatflow-agent/issues/275#issuecomment-7909168595) exige conferir tudo o que aconteceu desde a pergunta atual.

Rode `python -m unittest test_active_turn` na pasta extraída do ZIP. No [exemplo](test_active_turn.py), substitua `latest` em `verify_active_turn(latest, provider)` pela sua função. Ela recebe uma lista de mensagens e deve devolver apenas a última pergunta e todas as rodadas de ferramentas dessa pergunta, sem alterar a entrada. Os 12 casos por provedor usam perguntas em texto simples e mensagens de resultado separadas. Quando o Claude reúne resultados e uma nova pergunta na mesma mensagem, use os limites de turno do seu aplicativo. Trate as instruções de sistema à parte.

## Posso manter a instrução de sistema e cortar um turno anterior?

Teste uma transformação síncrona nas mensagens do próprio aplicativo. Identifique a pergunta antes de converter para o formato do provedor. No Claude, a resposta de uma ferramenta também pode ter o papel `user`.

```python
from toolturn_contracts import verify_turn_transform

history = [("system", "policy"), ("question", "old"), ("reply", "done"),
           ("question", "compare"), ("call", "A"), ("result", "A"),
           ("call", "B"), ("result", "B")]

def trim(messages):
    return messages[:1] + messages[3:]

result = verify_turn_transform(trim, history, is_user=lambda m: m[0] == "question")
assert result == history[:1] + history[3:]
```

Experimente devolver `messages[:1] + messages[3:4] + messages[6:]`. O par B continua válido, mas a verificação lança `AssertionError` porque A desapareceu. A função recebe uma cópia profunda de uma lista não vazia. Ela deve devolver uma lista não vazia que termine com o turno atual intacto. Sem pergunta, a lista inteira deve permanecer igual. Use objetos fictícios que aceitem cópia profunda e comparação por valor. Verifique à parte as instruções de sistema, duplicações e respostas órfãs no trecho anterior.

**Compare os tipos no JSON.** O Python considera `True` e `1` iguais. Para detectar a troca de um booleano por um número em mensagens JSON com chaves de texto, importe `json` e passe `message_key=lambda m: json.dumps(m, sort_keys=True, allow_nan=False)` para `verify_turn_transform`. A chave substitui a comparação padrão e precisa preservar todos os campos que importam para você. Use uma função sem efeitos colaterais. Rode `python -m unittest test_active_turn.NativeTurnTests` nesta cópia do código.

**Exemplo opcional com Pydantic AI.** Em um ambiente de teste que já tenha a wheel e `pydantic-ai-slim` 2.57.0, 2.83.0 ou 2.84.0, rode `python examples/pydantic_history.py` a partir do ZIP. O [exemplo](examples/pydantic_history.py) usa um modelo simulado e duas ferramentas locais. O caso `control` perde A sem perceber. `drop` e `rewrite` detectam o erro antes da terceira chamada ao modelo, inclusive após retomar uma aprovação simulada. As duas ferramentas já executaram nesse ponto. O teste não desfaz efeitos de ferramentas nem autoriza repeti-las.

## O reparo preserva a resposta verdadeira?

Depois das chamadas A e B, chegam duas cópias idênticas da resposta de B. Cancelar as duas chamadas passaria na validação de pares, mas apagaria a resposta de B. O [exemplo de reparo](test_repair.py) exige que uma cópia de B seja preservada e que só A receba o cancelamento. Veja o [caso paralelo no Deep Agents JS](https://github.com/langchain-ai/deepagentsjs/issues/1166#issuecomment-7908120213).

Na raiz do repositório, rode `python -m unittest test_repair` para testar o exemplo. Para testar seu código, importe `verify_repair` de `toolturn_contracts` e chame `verify_repair(repair)`. O adaptador recebe uma lista de mensagens no formato OpenAI e devolve uma nova lista. Represente os cancelamentos sintéticos como respostas de ferramenta com conteúdo `[cancelled]`. Os seis casos locais também verificam se a entrada foi alterada e se uma segunda execução muda o resultado. O exemplo trata de chamadas encerradas e duplicatas idênticas. Nunca execute uma ferramenta de novo para preencher uma lacuna.

No Node 18 ou superior, mantenha juntos [check-windows.mjs](check-windows.mjs) e [pairing-cases.json](pairing-cases.json) do código-fonte ou do ZIP 0.5.0. Importe a função no seu projeto sem iniciar o executor de testes.

```js
import { verifyRepair } from './check-windows.mjs';
import { repair } from './my-adapter.mjs';

await verifyRepair(repair);
```

Sua função assíncrona recebe uma nova lista de mensagens. Mantenha uma cópia da resposta real, cancele a chamada sem resposta com `[cancelled]` e preserve a entrada. A verificação repete o reparo e testa uma conversa intacta com as respostas em ordem inversa. Para ver exemplos que passam e falham, rode `node --test examples/repair.test.mjs` na raiz do repositório. Importar [esse arquivo de teste](examples/repair.test.mjs) também executa os testes dele.

## Os oito resultados chegaram inteiros?

O histórico pode ter oito IDs certos e um aviso genérico no lugar da oitava resposta. Para conferir cada texto pelo ID, salve [delivery.mjs](examples/delivery.mjs) ao lado do teste e use Node 18 ou superior. Este controle só reúne os grupos.

```js
import { verifyDelivery } from './delivery.mjs';

const checked = await verifyDelivery(async ({ calls, groups }) => {
  return groups.flat();
});
console.log(checked); // 24
```

Para ver uma falha silenciosa, insira `if (groups.length > 7) groups[7][0].value = 'unavailable';` antes do retorno. A quantidade de resultados continua igual. O teste para em oito chamadas com respostas separadas.

Troque o corpo da função pelo processamento local do seu histórico. Grave `calls` em uma mensagem e cada grupo em uma mensagem separada. Devolva os resultados finais como uma lista de `{ id, value }`, em qualquer ordem. Cada chamada tem um ID, o nome `read` e um objeto de entrada. Os textos são simulados. Não execute as chamadas.

Os 24 casos combinam 3, 7, 8 e 12 chamadas, entregas na ordem original e inversa e respostas guardadas juntas, aos pares ou uma por mensagem. O teste para na primeira divergência. Use em lotes completos que cabem no orçamento e devem preservar IDs e textos. Ele confere apenas a entrega dos resultados. Teste a preservação das chamadas, a ordem das mensagens e o orçamento em separado.

## E se o turno parar depois que só B respondeu?

O modelo pediu A, B e C. B já terminou. Acrescentar uma mensagem de encerramento ainda deixa A e C sem resposta. Este [caso do NimbleBrain](https://github.com/NimbleBrainInc/nimblebrain-agent/issues/63) inspirou um teste independente para [LanguageModelV4Prompt](https://github.com/vercel/ai/blob/1a82df1c7b6239f4cefe9fb73c357b3a6529c629/packages/provider/src/language-model/v4/language-model-v4-prompt.ts) do pacote `@ai-sdk/provider` 4.0.17.

Salve apenas [interrupted-batch.mjs](examples/interrupted-batch.mjs) ao lado do seu teste. No Node 18 ou superior, adapte uma função que modifica a lista recebida. Use somente uma função que edite o histórico offline. Nunca execute ferramentas para preencher lacunas.

```js
import { verifyInterruptedBatch } from './interrupted-batch.mjs';
import { closeBatch } from './my-adapter.mjs';

const summary = await verifyInterruptedBatch(async messages => {
  const copy = structuredClone(messages);
  await closeBatch(copy);
  return copy;
});
console.log(summary); // { interrupted: 10, complete: 6 }
```

O teste percorre as 16 combinações de respostas e ordens de chegada para três chamadas do cliente. Devolva a pergunta e as chamadas intactas, seguidas por uma única mensagem de ferramenta. Preserve as respostas reais na ordem de chegada e inclua uma resposta `error-text` com texto não vazio para cada chamada sem resultado. Uma mensagem de texto do assistente pode encerrar o turno. A função passada ao teste deve preservar a entrada e devolver o mesmo histórico na segunda passagem. O teste verifica a regra de reparo. Ele não determina se uma ferramenta foi executada nem se um provedor aceitará a requisição.

## Um resumo pode atribuir uma resposta à chamada errada?

Quatro chamadas reutilizam o mesmo ID. Um par anterior já concluído muda o destino de uma resposta atrasada e um resultado real desaparece. O [exemplo do DeerFlow](https://github.com/bytedance/deer-flow/pull/9132#issuecomment-7912368220) só admite uma associação completa.

Na raiz do projeto, rode `python -m unittest test_result_owners`. Para conferir seu próprio resumidor, importe `verify_owners` de [toolturn_contracts](toolturn_contracts.py) e chame `verify_owners(assign)`. Sua função recebe duas listas de pares `(posição, nome)`, primeiro as chamadas e depois as respostas. Devolva uma lista com as posições das chamadas na ordem das respostas. Por exemplo, as chamadas `[(0, "read"), (1, "search")]` e as respostas `[(2, None), (3, "read")]` exigem `[1, 0]`.

Os 1.664 casos sintéticos pressupõem uma resposta armazenada por chamada, possivelmente atrasada, com nome opcional. Cada resposta vem depois de sua chamada. Ficam de fora históricos ambíguos, duplicatas e chamadas interrompidas. Este teste confere o histórico armazenado antes de montar o resumo. A CLI continua verificando mensagens síncronas.

A opção a seguir exige o código-fonte atualizado ou o [pacote de pré-lançamento 0.7.0rc1](https://github.com/EwertonLealBR/toolturn-check/releases). O pacote 0.6.1 só aceita a chamada padrão. O exemplo de recuperação de IDs usa o arquivo de teste do ZIP.

Se o seu resumidor promete preservar todas as respostas mesmo quando há várias combinações possíveis, use `verify_owners(assign, include_ambiguous=True)`. São 7.940 históricos ao todo. Por exemplo, três chamadas `search, read, read` seguidas de respostas `read, None, read` aceitam tanto `[1, 0, 2]` quanto `[2, 0, 1]`. A resposta sem nome precisa ficar com a busca para sobrar espaço para as duas leituras. O teste verifica a compatibilidade nesses exemplos. Ele não identifica qual leitura produziu cada resposta. Mantenha o padrão se o sistema rejeita históricos ambíguos de propósito.

## O modelo recebeu a imagem certa para cada resultado?

Duas ferramentas respondem na ordem B, A. Seu código monta o texto na ordem A, B. Os IDs conferem e os dois espaços de imagem estão preenchidos. Se o servidor ainda receber as imagens na ordem B, A, cada legenda vai descrever a imagem da outra ferramenta.

Na versão atual do repositório, rode `python -m unittest test_media_order`. O [exemplo](test_media_order.py) testa 183 combinações com uma a três chamadas paralelas, zero a duas imagens por resultado e uma imagem antes e outra depois do lote. Usa identificadores fictícios, sem arquivos de imagem. O formato é de histórico armazenado. A CLI só verifica os pares de chamadas e respostas.

Para testar seu adaptador, chame `verify_media_order(seu_adaptador)` desse arquivo. Ele fornece as mensagens e uma lista de identificadores de imagens na ordem de chegada. Capture a requisição **final** em um servidor simulado. Devolva os grupos lidos no texto renderizado como pares `(marcador_de_texto, número_de_imagens)` e os identificadores das imagens de fato encaminhadas, como em `render`. Tanto a ordem de chegada quanto a das chamadas podem passar. Ler a lista de imagens de um processador intermediário pode esconder uma troca posterior.

## Teste o corte em Go sem rede

Na raiz do repositório, execute `go test -v examples/window_test.go` (Go 1.21+, apenas a biblioteca padrão). O [exemplo](examples/window_test.go) verifica 43 janelas de seis históricos válidos da OpenAI e 62 de onze históricos da Anthropic.

Em `anthropic-with-followup-BA`, a última mensagem do usuário reúne dois resultados e uma pergunta. Se só couber uma mensagem, devolva uma fatia vazia. Manter essa mensagem sozinha deixaria os resultados sem as chamadas. O teste detecta esse erro e o corte que separa o lote em `openai-parallel-reversed cap=2`.

Para verificar sua própria função `trim func([]message, int) []message`, acrescente este teste ao exemplo:

```go
func TestMyTrimmer(t *testing.T) {
    _, failures := checkProviderWindows(t, "anthropic", trim)
    for _, failure := range failures {
        t.Error(failure)
    }
}
```

Para históricos da OpenAI, use `"openai"` ou continue chamando `checkWindows(t, trim)`. Se o provedor não tiver janelas correspondentes, a função informa uma falha. Preserve a entrada, inclusive os blocos internos.

## Experimente

Rode os exemplos a seguir na pasta extraída do ZIP ou no clone.

```sh
python toolturn.py openai examples/parallel.json --keep 2
python toolturn.py anthropic examples/broken.json
python toolturn.py anthropic examples/valid-claude.json --json
```

No primeiro caso, as últimas duas mensagens começam com o resultado de uma chamada anterior. Para preservar as duas chamadas paralelas e as respectivas respostas, o corte recua até o índice 1 e mantém quatro mensagens. No segundo caso, falta um resultado e o outro está depois do texto do usuário. O terceiro mostra a correção. Recupere os resultados originais antes de tentar uma nova chamada com efeitos externos.

## Quando duas mensagens são o máximo

```sh
python toolturn.py openai examples/parallel.json --at-most 2
# Keep messages[4:] (1 message)
```

Use `relatorio.at_most(2)` para obter o maior trecho final que caiba em duas mensagens. O corte pula o grupo inteiro e deixa apenas a resposta final do assistente. Com `--keep 2`, o corte recua e preserva quatro mensagens. Escolha uma das opções. Se a última troca inteira ultrapassar o limite, o trecho pode ficar vazio. Confira o papel da primeira mensagem, o contexto e o orçamento de tokens antes de enviar.

## Mantenha juntos os resultados paralelos no LangGraph

Se uma ferramenta devolver uma prévia depois do resultado, essa prévia pode separar duas respostas paralelas. Quando cada chamada roda em um `Send` separado, uma execução do `ToolNode` só vê a própria resposta. O [exemplo local](examples/langgraph_batch.py) guarda os IDs das prévias fictícias em outro campo do estado e emite os marcadores uma única vez, depois que todas as ferramentas terminam. Ele confere o histórico devolvido e o checkpoint em memória ao longo de duas rodadas. Um histórico com uma prévia inserida de propósito entre os resultados precisa gerar `missing-result` e `orphan-result`.

Na raiz do repositório, use um ambiente separado com Python 3.14, `langgraph==1.3.6`, `langgraph-prebuilt==1.2.0`, `langgraph-checkpoint==4.4.2` e `langchain-core==1.9.6`. Execute `python -m examples.langgraph_batch`. O teste verifica uma conversão para o formato Chat Completions da OpenAI usando apenas marcadores de texto. Não chama modelos, não corrige checkpoints antigos e não cobre interrupções. Mantenha as saídas não confiáveis das ferramentas em mensagens de ferramenta.

## Teste o corte com uma mensagem de sistema fixa

O [exemplo opcional com LangChain](examples/langchain_retention/README.md) calcula o índice de corte nas mensagens originais ou avisa quando não cabe uma pergunta completa com suas chamadas e respostas. A instrução inicial de sistema entra na conta. Use uma cópia do repositório e um ambiente de teste separado com LangChain Core.

Na raiz do repositório, execute `python -m unittest test_history_window`. O [exemplo local](test_history_window.py) reproduz [um problema de corte do histórico](https://github.com/atharvapatil115/Nova-Agent/issues/1). Guardar a instrução de sistema e as últimas 29 mensagens pode deixar dois resultados sem suas chamadas. Nesse caso, cabem 28 mensagens válidas no total, incluindo a instrução.

Para testar sua implementação, substitua `trim` em `verify_window(self, trim)` por uma função local. Ela recebe a lista e o limite. Deve devolver a instrução fixa e o maior trecho final que preserve as chamadas e os resultados. Retorne `None` para interromper o planejamento quando só sobrar a instrução. O teste confere a ordem e os vínculos em 192 históricos fictícios. Ele pressupõe um lote concluído e um limite de mensagens. Limites de tokens e restrições sobre o papel da primeira mensagem exigem regras próprias.

## Uso no projeto

Passe um array de mensagens ou um objeto com `messages`. Use `-` para ler da entrada padrão. A saída usa índices a partir de zero. Com `--json`, `findings` indica os problemas por código e caminho e `start` indica onde começar a fatia. Sem plano válido, `start` fica nulo. O programa não imprime IDs, argumentos, resultados ou mensagens. O arquivo deve caber na memória.

```python
from toolturn import check

def compactar(mensagens):
    relatorio = check(mensagens, "anthropic")
    if relatorio.findings:
        raise ValueError(relatorio.findings)
    return mensagens[relatorio.suffix(12):]
```

`suffix(12)` mantém pelo menos 12 mensagens quando disponíveis e inclui a chamada se o corte cair dentro de um grupo. Com zero, a fatia é vazia. Preserve separadamente instruções de sistema, contexto inicial, limites de tokens e requisitos do provedor.

## Resuma um trecho no meio da conversa

A partir da versão 0.5.0, use `check(mensagens, "openai").expand_range(inicio, fim)` **antes** de editar. Se duas rodadas usarem o mesmo ID, remover o primeiro resultado e a segunda chamada pode associar a resposta nova à chamada antiga. A verificação de pares depois da edição pode aceitar essa troca.

Nos dois formatos, `expand_range(1, 4)` devolve `(0, 5)` neste [exemplo com cinco mensagens](test_toolturn.py).

| Índice | 0 | 1 | 2 | 3 | 4 |
| --- | --- | --- | --- | --- | --- |
| Mensagem | Chamada x | Resultado antigo | Confira de novo | Chamada x | Resultado novo |

O intervalo devolvido é o menor que cobre o trecho pedido e mantém cada grupo completo. O índice final fica de fora. Revise as mensagens extras, inclusive textos que acompanham resultados do Claude. Se elas precisarem ficar, cancele a edição. A função não remove nada. Históricos inválidos e intervalos vazios, invertidos ou fora dos limites geram `ValueError`. Use índices inteiros do mesmo histórico sem alterações.

## Valide o histórico na CI

Depois da instalação acima, faça seu teste salvar a requisição sintética que seria enviada ao modelo em `request.json`. Use um objeto com `messages` ou o próprio array de mensagens em UTF-8. Para Anthropic Messages, execute este comando como uma etapa da CI e preserve o código de saída.

```sh
python -I -m toolturn anthropic request.json --json
```

Para Chat Completions, troque `anthropic` por `openai`. Use `-` no lugar do arquivo para ler da entrada padrão. O código 0 indica pares íntegros, 1 indica problemas de pareamento e 2 indica uso ou entrada inválida. O relatório omite prompts, IDs, argumentos e resultados. O arquivo de entrada precisa caber na memória. Chaves JSON duplicadas são rejeitadas.

No clone, rode `python -m unittest` para testar a biblioteca.

O escopo cobre chamadas síncronas concluídas em Chat Completions e Anthropic Messages. Uma chamada em andamento aparece como pendente. Ficam fora do escopo chamadas assíncronas, ferramentas do servidor, Responses, deltas de streaming, logs brutos e validação completa da API. Os exemplos são fictícios.

[Contribua com um caso de regressão](CONTRIBUTING.md) · [Licença MIT](LICENSE)
