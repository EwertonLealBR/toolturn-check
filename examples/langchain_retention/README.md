# Where can I cut a LangChain conversation?

A local example for [toolturn-check](https://github.com/EwertonLealBR/toolturn-check/releases/tag/v0.5.0) and [LangChain Core](https://pypi.org/project/langchain-core/1.9.6/). The use case comes from [LangChain #38249](https://github.com/langchain-ai/langchain/issues/38249). This example lives outside LangChain. It uses public message classes and returns an index into your original list.

A lookup returns B, then A. The latest answer is ready. A three-message limit could keep the system message, result A and the answer while dropping the request that produced A. In this example the default policy raises `InsufficientBudget` instead. You decide whether to increase the budget or handle the request separately.

## Run locally

Open this directory in a checkout. In a fresh Python 3.14 environment, place the stable wheel from the release linked above next to these files. Installing LangChain from PyPI requires access to the package index. The example and tests run offline.

```sh
python -m pip install langchain-core==1.9.6
python -m pip install --no-index --no-deps ./toolturn_check-0.5.0-py3-none-any.whl
python retention.py
python -m unittest -v checks
```

For a list of native messages, keep the original objects including their metadata.

```python
from langchain_core.messages import SystemMessage
from retention import cutoff

def keep_recent(history, budget):
    start = cutoff(history, budget)
    pinned = int(type(history[0]) is SystemMessage)
    return history[:pinned] + history[start:]
```

The demo keeps message 0 and messages 3 through 7 for a limit of six. The initial system instruction counts toward every budget. By default the suffix starts at a human question. The optional `whole_turn=False` mode is only for storage where a standalone final answer is acceptable. Neither mode allows a tool result without its call. For a custom cost pass a pure function as `count`. The demo allocates 80% of 128 tokens and rounds down. The estimate excludes unrelated request fields such as tool definitions.

Use standard text messages and completed synchronous tool calls only. Mixed content, streamed chunks, pending results, legacy function calls and misplaced system messages are rejected. The adapter checks pairing across the entire input. It cannot verify whether a tool returned the right answer or whether a provider will accept the request. Custom costs may require scanning multiple overlapping suffixes. Use a local counter on short histories. Never submit production logs to reproduce a test.

## Português do Brasil

Este exemplo local usa as classes públicas do LangChain Core e devolve um índice da lista original. A necessidade foi descrita na discussão #38249. O exemplo é independente do LangChain.

Uma consulta retorna B e depois A. Com limite de três mensagens, o corte pode manter a instrução do sistema, o resultado A e a resposta final, descartando a chamada que produziu A. Nesse caso a política padrão avisa com `InsufficientBudget`. O aplicativo pode aumentar o limite ou tratar o pedido separadamente.

Abra esta pasta em uma cópia do repositório. Em um ambiente Python 3.14 isolado, coloque o arquivo wheel da versão estável ao lado destes arquivos e execute os quatro comandos acima. A instalação do LangChain pelo PyPI precisa de acesso ao registro. O exemplo e os testes funcionam offline.

A função `keep_recent` usa os objetos originais e mantém os metadados. Com limite de seis, o exemplo preserva a mensagem 0 e as mensagens de 3 a 7. A instrução inicial sempre entra na conta. Por padrão o trecho começa em uma pergunta humana. Use `whole_turn=False` apenas para armazenamento quando for aceitável preservar uma resposta final isolada. Os dois modos mantêm os resultados junto das chamadas. O argumento `count` aceita uma função de custo que não altere os dados. O exemplo reserva 80% de 128 tokens, arredondados para baixo. A estimativa exclui campos externos ao histórico, como as definições das ferramentas.

Use apenas mensagens comuns de texto e chamadas síncronas concluídas. O exemplo rejeita conteúdo misto, fragmentos de streaming, resultados pendentes, chamadas antigas por função e mensagens de sistema fora do início. O pareamento é verificado em toda a entrada. A ferramenta não avalia o mérito da resposta nem garante que o provedor aceitará a requisição. Contadores personalizados podem percorrer vários trechos sobrepostos. Prefira um contador local para históricos curtos. Use dados fictícios para reproduzir os testes.
