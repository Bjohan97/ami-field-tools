"""Configuration (``field.toml``): target objects, result parsing and task template.

Only the standard library is used, so the tool runs on any Python >= 3.11.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

OBIS_RE = re.compile(r"^\d{1,3}-\d{1,3}:\d{1,3}\.\d{1,3}\.\d{1,3}(\.\d{1,3})?$")


class ConfigError(ValueError):
    def __init__(self, message: str):
        super().__init__(f"CONFIG_INVALID: {message}")


@dataclass(frozen=True)
class Target:
    """A COSEM object attribute and the value it must have."""

    name: str
    obis: str
    class_id: int
    attribute: int
    value: str


@dataclass(frozen=True)
class ResultFormat:
    """How a Get-task result export is read.

    kind = "columns": a CSV with one column per field (names below).
    kind = "packed":  every record is a single text field split by ``separator``; the positions below are
                      0-based indexes into that split.
    """

    kind: str = "columns"
    delimiter: str = ","
    packed_column: str = "record"
    separator: str = ";"
    serial: str | int = "serial"
    obis: str | int = "obis"
    value: str | int = "value"
    status: str | int | None = "status"
    ok_status: tuple[str, ...] = ("OK", "SUCCESS", "0")


@dataclass(frozen=True)
class TaskTemplate:
    root: str = "cycles"
    cycle: str = "cycle"
    device: str = "device"
    device_attr: str = "sn"
    get: str = "get"
    set: str = "set"
    immediate: str = "true"
    repeat: str = "1"
    period: str = "1"
    max_devices_per_cycle: int = 200


@dataclass(frozen=True)
class FieldConfig:
    targets: tuple[Target, ...]
    serial_pattern: str = r"^[A-Z0-9-]{4,20}$"
    results: ResultFormat = field(default_factory=ResultFormat)
    template: TaskTemplate = field(default_factory=TaskTemplate)


def _check(cond: bool, msg: str) -> None:
    if not cond:
        raise ConfigError(msg)


def load_config(path: str | Path) -> FieldConfig:
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)
    _check(set(raw) <= {"targets", "serial_pattern", "results", "template"},
           f"unknown sections {sorted(set(raw) - {'targets', 'serial_pattern', 'results', 'template'})}")
    targets = []
    for i, t in enumerate(raw.get("targets", [])):
        _check(set(t) == {"name", "obis", "class_id", "attribute", "value"},
               f"targets[{i}] needs exactly name, obis, class_id, attribute, value")
        _check(bool(OBIS_RE.match(str(t["obis"]))), f"targets[{i}].obis {t['obis']!r} is not an OBIS code")
        _check(isinstance(t["class_id"], int) and t["class_id"] > 0, f"targets[{i}].class_id must be a positive integer")
        _check(isinstance(t["attribute"], int) and t["attribute"] > 0, f"targets[{i}].attribute must be a positive integer")
        _check(isinstance(t["value"], str) and t["value"].strip() != "", f"targets[{i}].value must be a non-empty string")
        targets.append(Target(str(t["name"]), str(t["obis"]), t["class_id"], t["attribute"], t["value"]))
    _check(bool(targets), "at least one [[targets]] entry is required")
    _check(len({(t.obis, t.attribute) for t in targets}) == len(targets), "duplicated (obis, attribute) in targets")
    pattern = raw.get("serial_pattern", FieldConfig.__dataclass_fields__["serial_pattern"].default)
    try:
        re.compile(pattern)
    except re.error as exc:
        raise ConfigError(f"serial_pattern: {exc}") from None
    res_raw = dict(raw.get("results", {}))
    _check(set(res_raw) <= set(ResultFormat.__dataclass_fields__), f"[results] unknown keys "
           f"{sorted(set(res_raw) - set(ResultFormat.__dataclass_fields__))}")
    if "ok_status" in res_raw:
        res_raw["ok_status"] = tuple(str(x) for x in res_raw["ok_status"])
    res = ResultFormat(**res_raw)
    _check(res.kind in ("columns", "packed"), "results.kind must be 'columns' or 'packed'")
    if res.kind == "packed":
        _check(all(isinstance(getattr(res, k), int) for k in ("serial", "obis", "value")),
               "packed results need integer positions for serial, obis and value")
    tpl_raw = raw.get("template", {})
    _check(set(tpl_raw) <= set(TaskTemplate.__dataclass_fields__), f"[template] unknown keys "
           f"{sorted(set(tpl_raw) - set(TaskTemplate.__dataclass_fields__))}")
    tpl = TaskTemplate(**tpl_raw)
    _check(isinstance(tpl.max_devices_per_cycle, int) and tpl.max_devices_per_cycle > 0,
           "template.max_devices_per_cycle must be a positive integer")
    return FieldConfig(tuple(targets), pattern, res, tpl)
