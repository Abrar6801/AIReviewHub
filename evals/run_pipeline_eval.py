"""Evaluate the pipeline that actually serves requests.

Every other eval in this repo scores a classifier that is not in the request
path. This one runs the shipped analysis — rules, pyflakes, ruff, ESLint — over
the golden set and reports what a user would experience.

Metrics
-------
false positive rate   Share of real library functions that draw at least one
                      bug-category finding. This is the headline number: a
                      review tool that cries wolf on working code is worse than
                      no tool.
bug precision         Bug findings on defect rows landing on the expected line,
                      over all bug findings anywhere.
detection rate        Share of defect rows where the defect line is flagged.
line accuracy         Of detected defects, how many are reported on exactly the
                      right line.

The LLM explanation step is skipped: it rewords findings, it does not create or
remove them, and skipping it keeps the harness free of network calls.

Usage:
    python evals/run_pipeline_eval.py [--out results/pipeline_eval.json]
"""
import argparse
import collections
import json
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from model.service.main import (  # noqa: E402
    _dedup, run_eslint, run_pyflakes, run_rules, run_ruff,
)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))


def analyse(code: str, lang: str) -> list:
    """Mirror the analysis stage of model.service.main._run_review."""
    raw, tools = [], set()
    if lang == "python":
        raw.extend(run_pyflakes(code))
        tools.add("pyflakes")
        out = run_ruff(code)
        if out is not None:
            raw.extend(out)
            tools.add("ruff")
    elif lang == "javascript":
        out = run_eslint(code)
        if out is not None:
            raw.extend(out)
            tools.add("eslint")
    raw.extend(run_rules(code, lang, frozenset(tools)))
    return _dedup(raw)


def evaluate(rows: list) -> dict:
    per_lang = collections.defaultdict(lambda: {
        "clean_rows": 0, "clean_rows_with_bug": 0, "false_positive_findings": 0,
        "defect_rows": 0, "detected": 0, "exact_line": 0,
    })
    by_tool = collections.Counter()
    fp_by_rule = collections.Counter()
    latencies = []
    worst = []

    for row in rows:
        lang, code = row["lang"], row["code"]
        t0 = time.time()
        findings = analyse(code, lang)
        latencies.append((time.time() - t0) * 1000)

        bugs = [f for f in findings if f["category"] == "bug"]
        for f in findings:
            by_tool[f.get("tool", "?")] += 1

        stats = per_lang[lang]
        if row["kind"] == "clean":
            stats["clean_rows"] += 1
            if bugs:
                stats["clean_rows_with_bug"] += 1
                stats["false_positive_findings"] += len(bugs)
                for b in bugs:
                    fp_by_rule[b.get("rule_id") or b.get("tool", "?")] += 1
                worst.append({
                    "id": row["id"],
                    "source": row.get("source", {}),
                    "n_bugs": len(bugs),
                    "sample": bugs[0]["message"][:110],
                })
        else:
            stats["defect_rows"] += 1
            wanted = {e["line"] for e in row["expected"]}
            hit_lines = {b["line"] for b in bugs}
            if bugs:
                stats["detected"] += 1
            if wanted & hit_lines:
                stats["exact_line"] += 1

    summary = {}
    for lang, s in per_lang.items():
        summary[lang] = {
            **s,
            "false_positive_rate": round(s["clean_rows_with_bug"] / s["clean_rows"], 4)
            if s["clean_rows"] else None,
            "detection_rate": round(s["detected"] / s["defect_rows"], 4)
            if s["defect_rows"] else None,
            "line_accuracy": round(s["exact_line"] / s["detected"], 4)
            if s["detected"] else None,
        }

    tot_clean = sum(s["clean_rows"] for s in per_lang.values())
    tot_fp = sum(s["clean_rows_with_bug"] for s in per_lang.values())
    tot_def = sum(s["defect_rows"] for s in per_lang.values())
    tot_det = sum(s["detected"] for s in per_lang.values())
    tot_exact = sum(s["exact_line"] for s in per_lang.values())

    latencies.sort()
    return {
        "overall": {
            "rows": len(rows),
            "clean_rows": tot_clean,
            "clean_rows_with_bug_finding": tot_fp,
            "false_positive_rate": round(tot_fp / tot_clean, 4) if tot_clean else None,
            "defect_rows": tot_def,
            "detected": tot_det,
            "detection_rate": round(tot_det / tot_def, 4) if tot_def else None,
            "exact_line": tot_exact,
            "line_accuracy": round(tot_exact / tot_det, 4) if tot_det else None,
            "latency_ms_p50": round(latencies[len(latencies) // 2], 1) if latencies else None,
            "latency_ms_p95": round(latencies[int(len(latencies) * 0.95)], 1) if latencies else None,
        },
        "per_language": summary,
        "findings_by_tool": dict(by_tool.most_common()),
        "false_positives_by_rule": dict(fp_by_rule.most_common()),
        "worst_offenders": sorted(worst, key=lambda w: -w["n_bugs"])[:10],
    }


def render(report: dict) -> str:
    o = report["overall"]
    lines = [
        "=" * 66,
        "PIPELINE EVALUATION — the analysis path that serves requests",
        "=" * 66,
        "",
        f"  rows                     {o['rows']}",
        f"  false positive rate      {o['false_positive_rate']:.1%}"
        f"   ({o['clean_rows_with_bug_finding']}/{o['clean_rows']} real functions flagged)",
        f"  detection rate           {o['detection_rate']:.1%}"
        f"   ({o['detected']}/{o['defect_rows']} seeded defects found)",
        f"  line accuracy            {o['line_accuracy']:.1%}"
        f"   (of detected, on the exact line)",
        f"  latency p50 / p95        {o['latency_ms_p50']} ms / {o['latency_ms_p95']} ms",
        "",
        "  per language",
    ]
    for lang, s in report["per_language"].items():
        lines.append(
            f"    {lang:<12} FP {s['false_positive_rate']:.1%}"
            f"   detect {s['detection_rate']:.1%}"
            if s["false_positive_rate"] is not None and s["detection_rate"] is not None
            else f"    {lang:<12} (insufficient rows)"
        )
    lines += ["", "  false positives by rule"]
    for rule, n in list(report["false_positives_by_rule"].items())[:8]:
        lines.append(f"    {rule:<18} {n}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=os.path.join(HERE, "golden.jsonl"))
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "pipeline_eval.json"))
    args = ap.parse_args()

    if not os.path.exists(args.golden):
        sys.exit(f"missing {args.golden} — run evals/build_golden.py first")

    with open(args.golden, encoding="utf-8") as fh:
        rows = [json.loads(line) for line in fh if line.strip()]

    report = evaluate(rows)
    print(render(report))

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    print(f"\n[OK] wrote {args.out}")


if __name__ == "__main__":
    main()
