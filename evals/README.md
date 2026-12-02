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

Add a question whenever an agent got something wrong in real work; that is what the set is for.
