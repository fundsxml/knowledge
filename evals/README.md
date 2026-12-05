# Evals: does the MCP server help?

`questions.json` holds questions about FundsXML 4.2.12 that people actually ask when they write or check a
file: where a value goes, what is allowed, which element carries a FinDatEx datapoint, since when something
exists, how the core nodes (assets, positions, transactions, earnings, share classes) fit together, and a few traps (elements that do not exist). Each question has checkable expectations: groups of
regular expressions, every group must match the answer. The facts were verified against the schema.

`run.py` asks every question under three conditions with the Claude Code CLI (`claude -p`) and scores the
answers:

| Condition | The model has |
|---|---|
| `none` | no tools: what it knows about FundsXML by itself |
| `mcp` | only the tools of `fundsxml_knowledge.server` |
| `files` | only Read, Grep and Glob on a schema checkout: it reads the XSD itself |

```bash
python3 evals/run.py --conditions none,mcp,files --model sonnet --workers 6
python3 evals/run.py --only dp-tpt8-12 --conditions mcp       # one question
python3 evals/run.py --report evals/results/<run>.jsonl         # rescore after editing questions.json
```

Every answer is kept in `results/<time>-<model>.jsonl` with turns, seconds and cost, and the report next to it
as `.md`. Scoring is by pattern, so a correct answer worded unexpectedly can count as wrong: read the list of
wrong answers in the report before drawing conclusions, and fix the pattern (not the answer) when it is too strict.

## Local model through FreeXmlToolkit

`run_local.py` asks a model on Ollama through `fxt-cli mcp` instead, to see what the knowledge tools add to
FreeXmlToolkit's own XSD tools:

| Condition | The model has |
|---|---|
| `none` | no tools |
| `fxt` | the `fxt-cli mcp` tools without `fundsxml_*` (schema_describe, xpath, validate …) on the installed XSD |
| `fxt+knowledge` | all `fxt-cli mcp` tools, including the `fundsxml_*` knowledge tools |

```bash
python3 evals/run_local.py --fxt "/path/fxt-cli" --schema-dir ~/.freeXmlToolkit/fundsxml/schema/4.2.12
python3 evals/run_local.py ... --model qwen3:8b --per-category all     # all questions instead of the sample of 24
```

FreeXmlToolkit must have the FundsXML extension on and a knowledge pack for the schema version installed. On a
CPU a run of 24 questions takes about four hours. First result (qwen3:8b, `results/20261203-095001-*`):
none 2/24, fxt 5/24, fxt+knowledge 15/24. After synonyms, allowed values in `map_field` and compact output
(`results/20261203-141728-*`, fxt+knowledge only): 20/24. With a fallback in FXT's `schema_describe` that
offers declared paths with the same ending (`results/20261203-202643-*`): 17/24. The model got the right paths
but did not look them up, and changed which tool it called first on two questions: an 8B model's score moves by
a few questions with small changes to the tool descriptions. With a close guess described directly, `similar_paths` for far guesses and
`value_meanings` (`results/20261204-001107-*`): 21/24; one of the three misses was the stale flattened XSD in
the test home, the other two guessed a last name that no element has. With elements `named_like` such a name, the nearest path found
from a wrong start and the regenerated XSD (`results/20261204-161648-*`): 22/24. One miss came from a guess that was
described although one of its names was not in the path it resolved to (`Position/Prices/Price/NavPrice` became
`Position/Bond/OtherPrices/Price/NavPrice`). With a guess resolved only when all its names are in the path
(`results/20261205-082308-*`): 23/24. The NAV question passes with the right path offered among the similar
paths after a wrong guess; the miss names `Currency` under `Fund` without writing out the path. The `fxt` condition again on the same build and XSD
(`results/20261205-121213-*`): 7/24 (was 5/24). Without the knowledge tools the model finds no datapoint (0/4)
and no place for a value (0/6); one miss came from an empty `attribute` argument that `schema_describe` took as an
attribute name.

Add a question whenever an agent got something wrong in real work; that is what the set is for.
