"""Ask the eval questions with a local model (Ollama) through FreeXmlToolkit's MCP server, with and without the
FundsXML knowledge tools, and score the answers like run.py.

    python3 evals/run_local.py --fxt /path/fxt-mcp.sh --schema-dir ~/.freeXmlToolkit/fundsxml/schema/4.2.12
    python3 evals/run_local.py ... --model qwen3:8b --per-category where=6,core=5 --seed 42
    python3 evals/run.py --report evals/results/<run>.jsonl     # rescore an earlier run

Conditions
  none           the model alone, no tools
  fxt            `fxt-cli mcp` without the fundsxml_* tools: validate, xpath, schema_describe ... on the XSD
  fxt+knowledge  `fxt-cli mcp` with all tools, including the fundsxml_* knowledge tools

`--fxt` is a command that starts `fxt-cli mcp` (it gets `--root <schema dir>` and, for `fxt`, `--tools ...`
appended). The FundsXML extension must be on in the FreeXmlToolkit settings it reads and a knowledge pack must be
installed, otherwise the fundsxml_* tools are missing and the run stops. Runs one question at a time, grouped by
condition, so that Ollama keeps the system prompt and tool list in its cache.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys
import time
import urllib.request
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run import SYSTEM, report  # noqa: E402

CONDITIONS = ["none", "fxt", "fxt+knowledge"]
DEFAULT_SAMPLE = "where=6,core=5,allowed=4,datapoint=4,version=2,modelling=2,trap=1"


def chat(url: str, model: str, messages: list, tools: list | None, num_ctx: int, timeout: int) -> dict:
    body = {"model": model, "messages": messages, "stream": False, "think": False,
            "options": {"temperature": 0, "num_ctx": num_ctx}}
    if tools:
        body["tools"] = tools
    req = urllib.request.Request(url.rstrip("/") + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def tool_text(result) -> str:
    parts = [getattr(c, "text", None) or json.dumps(c.model_dump(), default=str) for c in result.content]
    text = "\n".join(parts)
    return ("ERROR: " + text) if getattr(result, "is_error", False) else text


async def answer(q: dict, condition: str, session: ClientSession | None, tools: list | None, args,
                 version: str) -> dict:
    prompt = q["question"]
    if condition != "none":
        prompt += (f"\n\n(The FundsXML {version} schema is at {args.schema_dir}/FundsXML4.xsd; the modular XSDs "
                   f"are in {args.schema_dir}/include_files/.)")
    messages = [{"role": "system", "content": SYSTEM.format(version=version)}, {"role": "user", "content": prompt}]
    calls, turns, tok_in, tok_out, error, text = [], 0, 0, 0, None, ""
    start = time.time()
    try:
        while True:
            turns += 1
            last = turns > args.max_rounds or time.time() - start > args.timeout
            resp = await asyncio.to_thread(chat, args.ollama, args.model, messages, None if last else tools,
                                           args.num_ctx, args.timeout)
            tok_in += resp.get("prompt_eval_count", 0)
            tok_out += resp.get("eval_count", 0)
            msg = resp["message"]
            messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
            tcs = msg.get("tool_calls") or []
            if not tcs or last:
                text = msg.get("content", "")
                break
            for tc in tcs:
                fn = tc["function"]
                name, targs = fn["name"], fn.get("arguments") or {}
                if isinstance(targs, str):
                    try:
                        targs = json.loads(targs)
                    except ValueError:
                        targs = {}
                try:
                    out = tool_text(await session.call_tool(name, targs))
                except Exception as e:  # unknown tool, bad arguments: tell the model like a server error would
                    out = f"ERROR: {e}"
                calls.append({"name": name, "arguments": targs, "chars": len(out), "error": out.startswith("ERROR")})
                if len(out) > args.max_result:
                    out = out[:args.max_result] + f"\n[... cut, {len(out) - args.max_result} more characters]"
                messages.append({"role": "tool", "tool_name": name, "content": out})
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
    return {"id": q["id"], "category": q["category"], "condition": condition, "model": args.model,
            "answer": text, "error": error, "turns": turns, "seconds": round(time.time() - start, 1),
            "cost_usd": 0, "tokens_in": tok_in, "tokens_out": tok_out, "tool_calls": calls}


async def run_condition(condition: str, qs: list, args, version: str, out) -> list:
    rows = []
    if condition == "none":
        for i, q in enumerate(qs, 1):
            rows.append(await answer(q, condition, None, None, args, version))
            log(rows[-1], i, len(qs), out)
        return rows
    cmd = args.fxt.split()
    extra = ["--root", str(args.schema_dir)]
    params = StdioServerParameters(command=cmd[0], args=cmd[1:] + extra, cwd=str(args.schema_dir))
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        listed = (await session.list_tools()).tools
        if condition == "fxt":
            listed = [t for t in listed if not t.name.startswith("fundsxml_")]
        elif not any(t.name.startswith("fundsxml_") for t in listed):
            raise SystemExit("fxt-cli mcp offers no fundsxml_* tools: extension off or no knowledge pack")
        tools = [{"type": "function", "function": {"name": t.name, "description": t.description or "",
                                                   "parameters": t.input_schema}} for t in listed]
        print(f"{condition}: {len(tools)} tools: {', '.join(t.name for t in listed)}", file=sys.stderr)
        allowed = {t.name for t in listed}

        class Guard:  # the model may only call the tools it was offered
            async def call_tool(self, name, arguments):
                if name not in allowed:
                    raise ValueError(f"no tool named {name}")
                return await session.call_tool(name, arguments)

        for i, q in enumerate(qs, 1):
            rows.append(await answer(q, condition, Guard(), tools, args, version))
            log(rows[-1], i, len(qs), out)
    return rows


def log(r: dict, i: int, n: int, out) -> None:
    out.write(json.dumps(r, ensure_ascii=False) + "\n")
    out.flush()
    names = ",".join(c["name"] for c in r["tool_calls"]) or "-"
    print(f"[{i}/{n}] {r['condition']:13} {r['id']:28} {r['seconds']:7}s tools={names}"
          f"{' ERROR ' + r['error'] if r['error'] else ''}", file=sys.stderr, flush=True)


def sample(qs: list, spec: str, seed: int) -> list:
    rnd = random.Random(seed)
    picked = set()
    for part in spec.split(","):
        cat, n = part.split("=")
        pool = [q["id"] for q in qs if q["category"] == cat]
        picked.update(rnd.sample(pool, min(int(n), len(pool))))
    return [q for q in qs if q["id"] in picked]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--questions", type=Path, default=HERE / "questions.json")
    ap.add_argument("--conditions", default=",".join(CONDITIONS))
    ap.add_argument("--model", default="qwen3:8b")
    ap.add_argument("--ollama", default="http://localhost:11434")
    ap.add_argument("--fxt", help="command that starts fxt-cli mcp")
    ap.add_argument("--schema-dir", type=Path, help="installed schema folder with FundsXML4.xsd")
    ap.add_argument("--only", help="comma-separated question ids (instead of the sample)")
    ap.add_argument("--per-category", default=DEFAULT_SAMPLE, help="sample size per category; 'all' for all")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--max-rounds", type=int, default=8)
    ap.add_argument("--max-result", type=int, default=8000, help="characters of a tool result passed on")
    ap.add_argument("--num-ctx", type=int, default=32768)
    ap.add_argument("--timeout", type=int, default=1200, help="seconds per question")
    args = ap.parse_args(argv)

    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    qs = questions["questions"]
    if args.only:
        qs = [q for q in qs if q["id"] in set(args.only.split(","))]
    elif args.per_category != "all":
        qs = sample(qs, args.per_category, args.seed)
    conditions = args.conditions.split(",")
    if any(c != "none" for c in conditions) and not (args.fxt and args.schema_dir):
        ap.error("--fxt and --schema-dir are needed for the fxt conditions")
    if args.schema_dir:
        args.schema_dir = args.schema_dir.expanduser().resolve()

    results = HERE / "results"
    results.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = results / f"{stamp}-ollama-{args.model.replace(':', '-').replace('/', '-')}.jsonl"
    print(f"{len(qs)} questions: {', '.join(q['id'] for q in qs)}", file=sys.stderr)
    rows = []
    with open(path, "w", encoding="utf-8") as out:
        for c in conditions:
            rows += asyncio.run(run_condition(c, qs, args, questions["schema_version"], out))
    md = report(questions, rows)
    path.with_suffix(".md").write_text(md, encoding="utf-8")
    print(md)
    print(f"results: {path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
