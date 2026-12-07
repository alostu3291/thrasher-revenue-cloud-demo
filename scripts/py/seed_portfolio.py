#!/usr/bin/env python3
"""Seed a portfolio of Thrasher jobs at different stages, backdated, so the CFO
dashboard has AR aging, DSO and an unbilled backlog to show.

    python scripts/py/seed_portfolio.py [--only patel,olson]

Each job runs through scripts/py/job.py with its own state file (runs/state-<job>.json),
so a failed job can be continued step by step by hand.
"""
import argparse
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
JOB = [sys.executable, str(ROOT / "scripts" / "py" / "job.py")]


def ago(days):
    return (date.today() - timedelta(days=days)).isoformat()


# job, account, scopes, extra quote flags, steps: (command, days ago, extra args)
PORTFOLIO = [
    ("olson", "Olson Residence", "THR-PIER:12,THR-WTRPRF:1", [], [
        ("quote", 104, []), ("order", 104, []), ("invoice", 104, []), ("pay", 103, []),
        ("workorders", 104, []), ("closeout:THR-PIER", 0, []), ("closeout:THR-WTRPRF", 0, []),
        ("invoice", 96, [])]),
    ("patel", "Patel Residence", "THR-PIER:8,THR-CONC:1", [], [
        ("quote", 78, []), ("order", 78, []), ("invoice", 78, []), ("pay", 77, []),
        ("workorders", 78, []), ("closeout:THR-PIER", 0, []), ("closeout:THR-CONC", 0, []),
        ("invoice", 63, [])]),
    ("brooks", "Brooks Residence", "THR-WTRPRF:1,THR-CONC:1", [], [
        ("quote", 67, []), ("order", 67, []), ("invoice", 67, []), ("pay", 66, []),
        ("workorders", 67, []), ("closeout:THR-WTRPRF", 0, []), ("closeout:THR-CONC", 0, []),
        ("invoice", 53, []), ("pay", 38, [])]),
    ("nguyen", "Nguyen Residence", "THR-PIER:6,THR-WTRPRF:1", [], [
        ("quote", 48, []), ("order", 48, []), ("invoice", 48, []), ("pay", 48, []),
        ("workorders", 48, []), ("closeout:THR-PIER", 0, []), ("closeout:THR-WTRPRF", 0, []),
        ("invoice", 32, []), ("pay", 17, ["--fraction", "0.5"])]),
    ("anderson", "Anderson Residence", "THR-CONC:1", [], [
        ("quote", 27, []), ("order", 27, []), ("invoice", 27, []), ("pay", 27, []),
        ("workorders", 27, []), ("closeout:THR-CONC", 0, []), ("invoice", 12, []), ("pay", 9, [])]),
    ("garcia", "Garcia Residence", "THR-PIER:14,THR-WTRPRF:1,THR-CONC:1", [], [
        ("quote", 14, []), ("order", 14, []), ("invoice", 14, []), ("pay", 14, []),
        ("workorders", 14, [])]),
    ("miller", "Miller Residence", "THR-WTRPRF:1", [], [
        ("quote", 10, []), ("order", 10, []), ("invoice", 10, []), ("workorders", 10, [])]),
    ("schmidt", "Schmidt Residence", "THR-PIER:9", ["--no-same-day", "--financing"], [
        ("quote", 0, []), ("order", 0, []), ("invoice", 0, []), ("workorders", 0, [])]),
]


def run(job, cmd, days, extra, account, scopes, quote_flags):
    args = JOB + ["--job", job]
    name, _, sku = cmd.partition(":")
    if days:
        args += ["--date", ago(days)]
    args.append(name)
    if name == "quote":
        args += ["--account", account, "--scopes", scopes] + quote_flags
    if name == "closeout":
        args += ["--sku", sku]
    args += extra
    print(f"\n### {job}: {' '.join(args[2:])}", flush=True)
    p = subprocess.run(args, env={"THRASHER_VERBOSE": "0", **__import__("os").environ, "THRASHER_VERBOSE": "0"})
    if p.returncode != 0:
        raise SystemExit(f"{job} failed at {cmd}; continue by hand with job.py --job {job}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    args = ap.parse_args()
    only = set(args.only.split(",")) if args.only else None
    for job, account, scopes, flags, steps in PORTFOLIO:
        if only and job not in only:
            continue
        for cmd, days, extra in steps:
            run(job, cmd, days, extra, account, scopes, flags)
    print("\nportfolio seeded")


if __name__ == "__main__":
    main()
