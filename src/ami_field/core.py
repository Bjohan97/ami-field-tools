"""Read Get results, check compliance, and build Get / Set task XML.

Compliance status per (device, target):

COMPLIANT     the value read equals the target value (whitespace-insensitive)
NEEDS_CONFIG  a value was read and it differs
ERROR         the device answered with a non-OK status or an empty value
NO_RESPONSE   no result for that device and object

Set tasks contain only NEEDS_CONFIG devices (idempotent: re-running after a successful
configuration produces no Set task). Devices whose serial does not match ``serial_pattern`` are
reported as INVALID_SERIAL and never put in a task.
"""

from __future__ import annotations

import csv
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from .config import FieldConfig, Target

COMPLIANT, NEEDS_CONFIG, ERROR, NO_RESPONSE, INVALID_SERIAL = (
    "COMPLIANT", "NEEDS_CONFIG", "ERROR", "NO_RESPONSE", "INVALID_SERIAL")


@dataclass(frozen=True)
class Reading:
    serial: str
    obis: str
    value: str
    ok: bool


def _norm(v: str) -> str:
    return re.sub(r"\s+", "", v or "")


def read_results(path: str | Path, cfg: FieldConfig) -> list[Reading]:
    """Parse a Get-task result export according to ``cfg.results``. Unparseable records are skipped."""
    f = cfg.results
    out: list[Reading] = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh, delimiter=f.delimiter)
        for row in reader:
            if f.kind == "columns":
                serial, obis, value = row.get(f.serial), row.get(f.obis), row.get(f.value)
                status = row.get(f.status) if f.status else None
            else:
                parts = (row.get(f.packed_column) or "").split(f.separator)
                need = max(p for p in (f.serial, f.obis, f.value, f.status) if isinstance(p, int))
                if len(parts) <= need:
                    continue
                serial, obis, value = parts[f.serial], parts[f.obis], parts[f.value]
                status = parts[f.status] if isinstance(f.status, int) else None
            if not serial or not obis:
                continue
            ok = (status is None or status.strip().upper() in {s.upper() for s in f.ok_status}) and \
                bool((value or "").strip())
            out.append(Reading(serial.strip().upper(), obis.strip(), (value or "").strip(), ok))
    return out


def read_devices(path: str | Path) -> list[str]:
    """Device list: a CSV with a ``serial`` column (or one serial per line)."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        text = fh.read().splitlines()
    if text and text[0].strip().lower() == "serial":
        text = text[1:]
    return sorted({t.split(",")[0].strip().upper() for t in text if t.strip()})


def compliance(devices: list[str] | None, readings: list[Reading], cfg: FieldConfig) -> list[dict]:
    """One row per (device, target). Devices = given list, else every serial seen in the readings."""
    rx = re.compile(cfg.serial_pattern)
    by_key: dict[tuple[str, str], Reading] = {}
    for r in readings:                       # the last reading of a (device, object) wins
        by_key[(r.serial, r.obis)] = r
    devs = sorted(set(devices) if devices is not None else {r.serial for r in readings})
    rows = []
    for d in devs:
        for t in cfg.targets:
            r = by_key.get((d, t.obis))
            if not rx.match(d):
                status = INVALID_SERIAL
            elif r is None:
                status = NO_RESPONSE
            elif not r.ok:
                status = ERROR
            elif _norm(r.value) == _norm(t.value):
                status = COMPLIANT
            else:
                status = NEEDS_CONFIG
            rows.append({"serial": d, "target": t.name, "obis": t.obis, "class_id": t.class_id,
                         "attribute": t.attribute, "current_value": r.value if r else "", "target_value": t.value,
                         "status": status})
    return rows


def _chunks(items: list[str], n: int):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def _cycle(root: ET.Element, name: str, devices: list[str], cfg: FieldConfig) -> ET.Element:
    tpl = cfg.template
    c = ET.SubElement(root, tpl.cycle, {"name": name, "immediate": tpl.immediate, "repeat": tpl.repeat,
                                        "period": tpl.period})
    for d in devices:
        ET.SubElement(c, tpl.device, {tpl.device_attr: d})
    return c


def _to_text(root: ET.Element) -> str:
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="unicode", xml_declaration=False) + "\n"


def get_task(devices: list[str], cfg: FieldConfig, name: str = "ReadTargets") -> list[str]:
    """Get task(s) reading every target object, split into cycles of at most max_devices_per_cycle."""
    rx = re.compile(cfg.serial_pattern)
    valid = sorted(d for d in set(devices) if rx.match(d))
    docs = []
    for i, part in enumerate(_chunks(valid, cfg.template.max_devices_per_cycle), 1):
        root = ET.Element(cfg.template.root)
        c = _cycle(root, f"{name}_{i}", part, cfg)
        for t in cfg.targets:
            ET.SubElement(c, cfg.template.get, {"obis": t.obis, "class": str(t.class_id), "element": str(t.attribute)})
        docs.append(_to_text(root))
    return docs


def set_tasks(rows: list[dict], cfg: FieldConfig) -> dict[str, list[str]]:
    """Set task(s) per target, only for NEEDS_CONFIG devices. Returns {target name: [xml, ...]}."""
    out: dict[str, list[str]] = {}
    for t in cfg.targets:
        devs = sorted({r["serial"] for r in rows if r["target"] == t.name and r["status"] == NEEDS_CONFIG})
        docs = []
        for i, part in enumerate(_chunks(devs, cfg.template.max_devices_per_cycle), 1):
            root = ET.Element(cfg.template.root)
            c = _cycle(root, f"Set_{t.name}_{i}", part, cfg)
            s = ET.SubElement(c, cfg.template.set, {"obis": t.obis, "class": str(t.class_id),
                                                    "element": str(t.attribute)})
            s.text = t.value
            docs.append(_to_text(root))
        if docs:
            out[t.name] = docs
    return out
