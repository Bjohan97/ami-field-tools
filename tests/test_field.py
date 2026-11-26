"""ami-field-tools tests. Every value is synthetic."""

import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path

import pytest

from ami_field.cli import main
from ami_field.config import ConfigError, load_config
from ami_field.core import (COMPLIANT, ERROR, INVALID_SERIAL, NEEDS_CONFIG, NO_RESPONSE, Reading, compliance,
                            get_task, read_devices, read_results, set_tasks)
from ami_field.synthetic import generate

ROOT = Path(__file__).resolve().parents[1]
CFG_PATH = ROOT / "config" / "field.example.toml"
CFG = load_config(CFG_PATH)
DISPLAY = CFG.targets[0].value


def status_of(rows, serial, target):
    return next(r["status"] for r in rows if r["serial"] == serial and r["target"] == target)


# --- compliance -------------------------------------------------------------------------------

def test_every_compliance_status():
    readings = [Reading("MTR-0001", "0-0:21.0.1.255", DISPLAY, True),
                Reading("MTR-0002", "0-0:21.0.1.255", "structure{unsigned{3}}", True),
                Reading("MTR-0003", "0-0:21.0.1.255", "", False)]
    rows = compliance(["MTR-0001", "MTR-0002", "MTR-0003", "MTR-0004", "bad serial!"], readings, CFG)
    assert status_of(rows, "MTR-0001", "display_list") == COMPLIANT
    assert status_of(rows, "MTR-0002", "display_list") == NEEDS_CONFIG
    assert status_of(rows, "MTR-0003", "display_list") == ERROR
    assert status_of(rows, "MTR-0004", "display_list") == NO_RESPONSE
    assert status_of(rows, "bad serial!", "display_list") == INVALID_SERIAL
    assert len(rows) == 5 * len(CFG.targets)


def test_whitespace_does_not_make_a_difference():
    spaced = DISPLAY.replace("{", "{ ").replace("}", " }")
    rows = compliance(None, [Reading("MTR-0001", "0-0:21.0.1.255", spaced, True)], CFG)
    assert status_of(rows, "MTR-0001", "display_list") == COMPLIANT


def test_last_reading_of_a_device_wins():
    readings = [Reading("MTR-0001", "0-0:21.0.1.255", "old", True), Reading("MTR-0001", "0-0:21.0.1.255", DISPLAY, True)]
    assert status_of(compliance(None, readings, CFG), "MTR-0001", "display_list") == COMPLIANT


# --- tasks ------------------------------------------------------------------------------------

def test_set_tasks_only_for_devices_that_need_it_and_idempotent():
    readings = [Reading("MTR-0001", "0-0:21.0.1.255", DISPLAY, True),
                Reading("MTR-0002", "0-0:21.0.1.255", "x", True)]
    tasks = set_tasks(compliance(None, readings, CFG), CFG)
    root = ET.fromstring(tasks["display_list"][0])
    assert [d.get("sn") for d in root.iter("device")] == ["MTR-0002"]
    s = root.find("cycle/set")
    assert (s.get("obis"), s.get("class"), s.get("element"), s.text) == ("0-0:21.0.1.255", "7", "3", DISPLAY)
    # after a successful configuration nothing is left to do
    after = [Reading("MTR-0001", "0-0:21.0.1.255", DISPLAY, True), Reading("MTR-0002", "0-0:21.0.1.255", DISPLAY, True)]
    assert "display_list" not in set_tasks(compliance(None, after, CFG), CFG)


def test_batching_and_invalid_serials_in_get_tasks():
    cfg = replace(CFG, template=replace(CFG.template, max_devices_per_cycle=2))
    docs = get_task(["MTR-0003", "MTR-0001", "MTR-0002", "bad serial!", "MTR-0001"], cfg)
    assert len(docs) == 2
    serials = [[d.get("sn") for d in ET.fromstring(x).iter("device")] for x in docs]
    assert serials == [["MTR-0001", "MTR-0002"], ["MTR-0003"]]                # sorted, unique, valid only
    gets = ET.fromstring(docs[0]).findall("cycle/get")
    assert [(g.get("obis"), g.get("class"), g.get("element")) for g in gets] == [
        ("0-0:21.0.1.255", "7", "3"), ("0-0:96.60.0.255", "1", "2")]


def test_xml_escaping_and_custom_template():
    cfg = replace(CFG, targets=(replace(CFG.targets[0], value='a<b&"c"'),),
                  template=replace(CFG.template, root="tasks", cycle="job", device="meter", device_attr="id", set="write"))
    xml = set_tasks(compliance(None, [Reading("MTR-0001", "0-0:21.0.1.255", "x", True)], cfg), cfg)["display_list"][0]
    root = ET.fromstring(xml)                                            # well-formed despite < & "
    assert root.tag == "tasks" and root.find("job/meter").get("id") == "MTR-0001"
    assert root.find("job/write").text == 'a<b&"c"'


# --- reading inputs ---------------------------------------------------------------------------

def test_read_column_results(tmp_path):
    p = tmp_path / "r.csv"
    p.write_text("serial,obis,value,status\nmtr-0001,0-0:21.0.1.255,v,OK\n,0-0:1.0.0.255,v,OK\n"
                 "MTR-0002,0-0:21.0.1.255,v,FAIL\n", encoding="utf-8")
    r = read_results(p, CFG)
    assert [(x.serial, x.ok) for x in r] == [("MTR-0001", True), ("MTR-0002", False)]


def test_read_packed_results(tmp_path):
    cfg = replace(CFG, results=replace(CFG.results, kind="packed", packed_column="dev_sn", separator=";",
                                       serial=1, obis=3, value=6, status=None))
    p = tmp_path / "r.csv"
    p.write_text('dev_sn\n"x;MTR-0001;y;0-0:21.0.1.255;a;b;' + DISPLAY + '"\n"too;short"\n', encoding="utf-8")
    r = read_results(p, cfg)
    assert len(r) == 1 and r[0].serial == "MTR-0001" and r[0].value == DISPLAY and r[0].ok


def test_read_devices(tmp_path):
    p = tmp_path / "d.csv"
    p.write_text("serial\nmtr-0002\nMTR-0001\n\nMTR-0001\n", encoding="utf-8")
    assert read_devices(p) == ["MTR-0001", "MTR-0002"]
    q = tmp_path / "e.txt"
    q.write_text("MTR-0003\n", encoding="utf-8")
    assert read_devices(q) == ["MTR-0003"]


# --- configuration ----------------------------------------------------------------------------

BASE = '[[targets]]\nname="a"\nobis="0-0:1.0.0.255"\nclass_id=8\nattribute=2\nvalue="v"\n'


@pytest.mark.parametrize("text", [
    "", BASE + "[foo]\nx=1\n", BASE.replace('obis="0-0:1.0.0.255"', 'obis="1.0.0"'),
    BASE.replace("class_id=8", "class_id=0"), BASE.replace("attribute=2", 'attribute="2"'),
    BASE.replace('value="v"', 'value=" "'), BASE + BASE, BASE.replace('name="a"\n', ''),
    BASE + 'serial_pattern = "("\n', BASE + "[results]\nkind='xml'\n", BASE + "[results]\nfoo=1\n",
    BASE + "[results]\nkind='packed'\n", BASE + "[template]\nmax_devices_per_cycle=0\n", BASE + "[template]\nfoo=1\n",
], ids=["empty", "section", "obis", "class", "attribute", "value", "duplicate", "missing-key", "regex",
        "kind", "results-key", "packed-positions", "batch", "template-key"])
def test_invalid_configuration(tmp_path, text):
    p = tmp_path / "f.toml"
    p.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(p)


def test_valid_minimal_configuration(tmp_path):
    p = tmp_path / "f.toml"
    p.write_text(BASE + "[results]\nok_status=['OK']\n", encoding="utf-8")
    c = load_config(p)
    assert c.targets[0].class_id == 8 and c.results.ok_status == ("OK",)


# --- command line and example -------------------------------------------------------------------

def test_cli_end_to_end_matches_the_synthetic_cases(tmp_path):
    ex = tmp_path / "ex"
    assert main(["synthetic", "--out", str(ex)]) == 0
    out = tmp_path / "out"
    assert main(["check", "--results", str(ex / "get_results.csv"), "--devices", str(ex / "devices.csv"),
                 "--config", str(CFG_PATH), "--out", str(out)]) == 0
    summary = (out / "summary.csv").read_text(encoding="utf-8")
    assert "display_list,NEEDS_CONFIG,3" in summary and "backlight,NEEDS_CONFIG,4" in summary
    assert "backlight,ERROR,1" in summary and "display_list,NO_RESPONSE,1" in summary
    disp = ET.parse(out / "set_task_display_list_1.xml").getroot()
    assert [d.get("sn") for d in disp.iter("device")] == ["MTR-0007", "MTR-0008", "MTR-0009"]
    assert main(["get-task", "--devices", str(ex / "devices.csv"), "--config", str(CFG_PATH), "--out", str(out)]) == 0
    g = ET.parse(out / "get_task_1.xml").getroot()
    assert len(list(g.iter("device"))) == 10                                 # the invalid serial is left out
    again = tmp_path / "again"
    main(["check", "--results", str(ex / "get_results.csv"), "--devices", str(ex / "devices.csv"),
          "--config", str(CFG_PATH), "--out", str(again)])
    for name in ("compliance.csv", "summary.csv", "set_task_display_list_1.xml", "set_task_backlight_1.xml"):
        assert (out / name).read_bytes() == (again / name).read_bytes()


def test_cli_errors(tmp_path, capsys):
    assert main(["check", "--results", str(tmp_path / "missing.csv"), "--config", str(CFG_PATH),
                 "--out", str(tmp_path / "o")]) == 2
    bad = tmp_path / "bad.toml"
    bad.write_text("", encoding="utf-8")
    assert main(["get-task", "--devices", str(tmp_path / "x"), "--config", str(bad), "--out", str(tmp_path)]) == 2
    assert "error:" in capsys.readouterr().err


def test_committed_example_is_reproducible(tmp_path):
    generate(tmp_path)
    for name in ("get_results.csv", "devices.csv"):
        assert (tmp_path / name).read_bytes() == (ROOT / "examples" / "synthetic" / name).read_bytes()


def test_python_dash_m(tmp_path):
    r = subprocess.run([sys.executable, "-m", "ami_field", "synthetic", "--out", str(tmp_path)],
                       capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
    assert r.returncode == 0, r.stderr
