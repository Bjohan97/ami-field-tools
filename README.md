# ami-field-tools

**Idempotent DLMS/COSEM configuration tasks** for AMI meter fleets. The tool reads the result of a Get task,
checks every meter against the target configuration, and generates Set tasks **only for the meters that need
them**.

Reconfiguring thousands of meters through data concentrators (DCUs) is costly: every command uses scarce
bandwidth on the PLC or RF network. A typical shortcut is to send the Set command to every meter. This tool
first reads (Get), compares, and then writes (Set) only where the value differs. Re-running it after a
successful campaign produces no Set task at all.

> Status: first version (0.0.1). 28 automated tests on synthetic data, line and branch coverage 98–100 % per
> module. Standard library only (no third-party dependencies).

## Workflow

```
devices.csv ──► ami-field get-task ──► get_task_*.xml ──► head-end / DCU ──► Get result export
                                                                                │
             set_task_<target>_*.xml ◄── ami-field check ◄─────────────────────┘
             compliance.csv, summary.csv
```

| Status | Meaning | In a Set task |
|---|---|---|
| `COMPLIANT` | value read = target value (whitespace-insensitive) | no |
| `NEEDS_CONFIG` | a value was read and it differs | **yes** |
| `ERROR` | the meter answered with a non-OK status or an empty value | no (retry the Get) |
| `NO_RESPONSE` | no result for that meter and object | no (retry the Get) |
| `INVALID_SERIAL` | serial does not match `serial_pattern` | never |

## Quick start

```bash
pip install -e ".[dev]"            # or run from the source tree with PYTHONPATH=src

ami-field synthetic --out examples/synthetic           # synthetic device list and Get results
ami-field get-task --devices examples/synthetic/devices.csv --config config/field.example.toml --out out/
ami-field check --results examples/synthetic/get_results.csv --devices examples/synthetic/devices.csv \
                --config config/field.example.toml --out out/
```

On the synthetic example, `check` reports 10 compliant checks, 7 that need configuration, 1 read error,
2 missing answers and 2 invalid serials. It writes one Set task per target object, containing only the
7 meters concerned.

## Configuration (`config/field.example.toml`)

- `[[targets]]`: the COSEM objects to enforce. Each has a name, OBIS code, interface class, attribute and
  target value, in the data notation your head-end accepts. The example objects and values are
  **illustrative**: use the ones documented by your meter manufacturer.
- `[results]`: how the Get export is read.
  - `columns`: one CSV column per field.
  - `packed`: every record is a single text field split by a separator, with fields taken by position.
    This covers head-end exports that pack each result into one column.
  - `ok_status` lists the status values meaning success.
- `[template]`: the XML element and attribute names of the task file (root, cycle, device, get, set,
  scheduling attributes) and `max_devices_per_cycle`, so large fleets are split into several cycles.
- `serial_pattern`: the regular expression a meter serial must match.

Every value is validated at start-up: OBIS syntax, positive class and attribute numbers, unique targets,
valid regular expressions and known keys only. A configuration error stops the run with exit code 2.

XML is generated with `xml.etree.ElementTree`, so values are always escaped correctly. Output files are
byte-identical between runs.

## Testing

```bash
python -m pytest --cov=ami_field --cov-branch
```

The tests cover every compliance status, whitespace-insensitive comparison, idempotence (no Set task after
a successful campaign), batching, XML escaping and custom templates, both result formats, configuration
validation, the command line and the reproducibility of the committed example.

## Limitations

- Tested on synthetic results only. The task XML layout of each head-end differs, which is why it is a
  template; check it against your system's documentation before sending tasks to real meters.
- Values are compared as normalised text, not as decoded DLMS data types.
- The tool prepares task files; it does not talk to meters or DCUs.

## Roadmap

- PLC subnetwork topology (base node → switches → terminals) with depth and fan-out metrics, once
  topology exports are available to validate it.
- Typed comparison of DLMS data structures.

## Origin of the project

This is an independent reimplementation, redesigned and written from scratch, of a configuration helper I
originally built while working with AMI data at an engineering firm in Peru. It contains no code, data,
customer names or internal information from that work. Every dataset in the repository is synthetic.
Developed with AI assistance (Claude), which is credited as co-author in the commits.

Related: [ami-data-quality](https://github.com/Bjohan97/ami-data-quality) ·
[ami-meter-health-scoring](https://github.com/Bjohan97/ami-meter-health-scoring).
Spanish notes: [docs/README_es.md](docs/README_es.md).

## Author and license

Brayam Martinez · [MIT](LICENSE)
