"""Command line: ``ami-field get-task | check | synthetic``.

get-task  writes the Get task(s) that read every target object of the listed devices
check     reads a Get result export, writes compliance.csv, summary.csv and the Set task(s) for
          the devices that need configuration (none if everything is compliant)
Exit code 2 on configuration or input errors.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

from .config import ConfigError, load_config
from .core import compliance, get_task, read_devices, read_results, set_tasks

COLUMNS = ["serial", "target", "obis", "class_id", "attribute", "current_value", "target_value", "status"]


def _write_csv(path: Path, rows: list[dict], cols: list[str]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def _write_text(path: Path, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="ami-field", description="DLMS/COSEM configuration tasks for AMI meters.")
    sub = ap.add_subparsers(dest="command", required=True)
    g = sub.add_parser("get-task", help="write Get task(s) for a device list")
    g.add_argument("--devices", required=True)
    c = sub.add_parser("check", help="check Get results and write Set task(s) where needed")
    c.add_argument("--results", required=True)
    c.add_argument("--devices", help="expected devices (to report NO_RESPONSE); default: devices in the results")
    for p in (g, c):
        p.add_argument("--config", required=True)
        p.add_argument("--out", required=True)
    s = sub.add_parser("synthetic", help="write a SYNTHETIC example (devices and Get results)")
    s.add_argument("--out", required=True)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "synthetic":
            from .synthetic import generate

            print(f"synthetic example written to {args.out}: {generate(args.out)}")
            return 0
        cfg = load_config(args.config)
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        if args.command == "get-task":
            docs = get_task(read_devices(args.devices), cfg)
            for i, d in enumerate(docs, 1):
                _write_text(out / f"get_task_{i}.xml", d)
            print(f"{len(docs)} Get task file(s) written to {out}")
            return 0
        devices = read_devices(args.devices) if args.devices else None
        rows = compliance(devices, read_results(args.results, cfg), cfg)
        _write_csv(out / "compliance.csv", rows, COLUMNS)
        counts = Counter((r["target"], r["status"]) for r in rows)
        _write_csv(out / "summary.csv", [{"target": t, "status": s, "devices": n} for (t, s), n in sorted(counts.items())],
                   ["target", "status", "devices"])
        tasks = set_tasks(rows, cfg)
        for name, docs in tasks.items():
            for i, d in enumerate(docs, 1):
                _write_text(out / f"set_task_{name}_{i}.xml", d)
        n_set = sum(len(v) for v in tasks.values())
        print(f"{len(rows)} checks; {dict(Counter(r['status'] for r in rows))}; {n_set} Set task file(s)")
        return 0
    except (ConfigError, FileNotFoundError, KeyError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
