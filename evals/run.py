"""Ask the eval questions with and without the FundsXML MCP server and score the answers.

    python3 evals/run.py                                   # conditions none and mcp, model sonnet
    python3 evals/run.py --conditions none,mcp,files --model opus --workers 6
    python3 evals/run.py --only dp-tpt8-12,since-tpt8 --conditions mcp
    python3 evals/run.py --report evals/results/<run>.jsonl  # rescore / report an earlier run

Conditions
  none   the model alone, no tools
  mcp    only the tools of this repository's MCP server (fundsxml_knowledge.server)
  files  only Read, Grep and Glob on a checkout of the schema (the agent reads the XSD itself)

Uses the Claude Code CLI in print mode (`claude -p`), so it runs on the account Claude Code is
logged in with. Every answer is stored with cost, turns and time; scoring is deterministic
(regular expressions in questions.json), so a run can be rescored after fixing a question.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO))
from fundsxml_knowledge.schemarepo import locate  # noqa: E402

SYSTEM = (
    "You answer questions about the FundsXML XML schema, version {version}. Answer concisely, in the "
    "language of the question. When you name elements, give their full path from /FundsXML4. If "
    "something does not exist in the schema, say so plainly instead of guessing."
)


def server_command() -> list[str]:
    venv = REPO / ".venv" / "bin" / "python"
    python = str(venv) if venv.exists() else sys.executable
    return [python, "-m", "fundsxml_knowledge.server"]


def claude_args(condition: str, model: str, version: str, workdir: Path, schema: Path | None) -> list[str]:
    args = ["claude", "-p", "--model", model, "--output-format", "json", "--no-session-persistence",
            "--setting-sources", "", "--strict-mcp-config",
            "--append-system-prompt", SYSTEM.format(version=version)]
    if condition == "none":
        args += ["--tools", ""]
    elif condition == "mcp":
        cmd = server_command()
        cfg = {"mcpServers": {"fundsxml": {"command": cmd[0], "args": cmd[1:], "cwd": str(REPO)}}}
        cfg_file = workdir / "mcp.json"
        cfg_file.write_text(json.dumps(cfg))
        args += ["--tools", "", "--mcp-config", str(cfg_file), "--allowedTools", "mcp__fundsxml__*"]
    elif condition == "files":
        args += ["--tools", "Read,Grep,Glob", "--allowedTools", "Read,Grep,Glob", "--add-dir", str(schema)]
    else:
        raise ValueError(condition)
    return args


def ask(q: dict, condition: str, model: str, version: str, workdir: Path, schema: Path | None,
        timeout: int) -> dict:
    prompt = q["question"]
    if condition == "files":
        prompt += f"\n\n(The schema is checked out at {schema}; the modular XSDs are in include_files/.)"
    args = claude_args(condition, model, version, workdir, schema)
    start = time.time()
    try:
        p = subprocess.run(args, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=workdir)
        data = json.loads(p.stdout) if p.stdout.strip().startswith("{") else {}
        answer = data.get("result") or ""
        error = None if p.returncode == 0 and not data.get("is_error") else (p.stderr.strip()[-500:] or answer)
    except subprocess.TimeoutExpired:
        data, answer, error = {}, "", f"timeout after {timeout}s"
    return {
        "id": q["id"], "category": q["category"], "condition": condition, "model": model,
        "answer": answer, "error": error,
        "turns": data.get("num_turns"), "cost_usd": data.get("total_cost_usd"),
        "seconds": round(time.time() - start, 1),
    }


def score(q: dict, answer: str) -> tuple[bool, list[str]]:
    missing = []
    for group in q["expect"]:
        if not any(re.search(p, answer, re.I) for p in group):
            missing.append(" | ".join(group))
    for p in q.get("forbid", []):
        if re.search(p, answer, re.I | re.M):
            missing.append(f"forbidden: {p}")
    return not missing, missing


def report(questions: dict, rows: list[dict]) -> str:
    by_id = {q["id"]: q for q in questions["questions"]}
    order = ["none", "files", "mcp", "fxt", "fxt+knowledge"]
    conds = sorted({r["condition"] for r in rows}, key=lambda c: order.index(c) if c in order else len(order))
    for r in rows:
        r["ok"], r["missing"] = score(by_id[r["id"]], r["answer"]) if r["id"] in by_id else (False, ["unknown id"])
    out = [f"# FundsXML eval, schema {questions['schema_version']}", ""]
    models = sorted({r["model"] for r in rows})
    out.append(f"Model: {', '.join(models)}; {len({r['id'] for r in rows})} questions; "
               "scoring by regular expressions.")
    out.append("")
    out.append("| Condition | Correct | Rate | Avg turns | Avg seconds | Cost (USD) |")
    out.append("|---|---:|---:|---:|---:|---:|")
    for c in conds:
        rs = [r for r in rows if r["condition"] == c]
        ok = sum(r["ok"] for r in rs)
        turns = [r["turns"] for r in rs if r["turns"] is not None]
        cost = sum(r["cost_usd"] or 0 for r in rs)
        out.append(f"| {c} | {ok}/{len(rs)} | {ok / len(rs):.0%} | {sum(turns) / max(len(turns), 1):.1f} | "
                   f"{sum(r['seconds'] for r in rs) / len(rs):.1f} | {cost:.2f} |")
    cats = sorted({r["category"] for r in rows})
    out += ["", "| Category | " + " | ".join(conds) + " |", "|---|" + "---:|" * len(conds)]
    for cat in cats:
        cells = []
        for c in conds:
            rs = [r for r in rows if r["condition"] == c and r["category"] == cat]
            cells.append(f"{sum(r['ok'] for r in rs)}/{len(rs)}")
        out.append(f"| {cat} | " + " | ".join(cells) + " |")
    out += ["", "## Per question", "", "| Question | " + " | ".join(conds) + " |", "|---|" + ":---:|" * len(conds)]
    asked = {r["id"] for r in rows}
    for qid in (q for q in by_id if q in asked):
        cells = []
        for c in conds:
            r = next((r for r in rows if r["id"] == qid and r["condition"] == c), None)
            cells.append("" if r is None else ("✓" if r["ok"] else "✗"))
        out.append(f"| {qid} | " + " | ".join(cells) + " |")
    out += ["", "## Wrong answers", ""]
    for r in rows:
        if not r["ok"]:
            text = " ".join((r["error"] or r["answer"]).split())[:400]
            out.append(f"- **{r['id']}** ({r['condition']}): missing {'; '.join(r['missing'])}. Answer: {text}")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--questions", type=Path, default=HERE / "questions.json")
    ap.add_argument("--conditions", default="none,mcp")
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--only", help="comma-separated question ids")
    ap.add_argument("--schema", type=Path, help="schema checkout for the files condition")
    ap.add_argument("--report", type=Path, help="only score and report this results file")
    args = ap.parse_args(argv)

    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    if args.report:
        rows = [json.loads(line) for line in args.report.read_text(encoding="utf-8").splitlines() if line]
        md = report(questions, rows)
        args.report.with_suffix(".md").write_text(md, encoding="utf-8")
        print(md)
        return 0

    qs = questions["questions"]
    if args.only:
        wanted = set(args.only.split(","))
        qs = [q for q in qs if q["id"] in wanted]
    conditions = args.conditions.split(",")
    schema = locate(args.schema) if "files" in conditions else None

    results_dir = HERE / "results"
    results_dir.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = results_dir / f"{stamp}-{args.model}.jsonl"
    rows = []
    with tempfile.TemporaryDirectory(prefix="fxeval-") as tmp, open(out, "w", encoding="utf-8") as f:
        jobs = []
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for q in qs:
                for c in conditions:
                    wd = Path(tmp) / f"{q['id']}-{c}"
                    wd.mkdir()
                    jobs.append(pool.submit(ask, q, c, args.model, questions["schema_version"], wd, schema,
                                            args.timeout))
            for i, job in enumerate(as_completed(jobs), 1):
                r = job.result()
                rows.append(r)
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                f.flush()
                print(f"[{i}/{len(jobs)}] {r['condition']:5} {r['id']} {r['seconds']}s"
                      f"{' ERROR' if r['error'] else ''}", file=sys.stderr)
    md = report(questions, rows)
    out.with_suffix(".md").write_text(md, encoding="utf-8")
    print(md)
    print(f"results: {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
