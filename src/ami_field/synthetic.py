"""SYNTHETIC example: a device list and a Get result export with every compliance case.

Nothing here comes from a real meter. The values use DLMS data-notation strings chosen for the example.
"""

from __future__ import annotations

import csv
from pathlib import Path

DEVICES = [f"MTR-{i:04d}" for i in range(1, 11)] + ["bad serial!"]
DISPLAY = "structure{unsigned{5}array{octet_string{01 00 01 08 00 FF}}}"     # illustrative value
BACKLIGHT = "structure{unsigned{0}long_unsigned{30}}"                          # illustrative value


def generate(out_dir: str | Path) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for i, d in enumerate(DEVICES[:-1], 1):
        if i == 10:
            continue                                            # MTR-0010 does not answer -> NO_RESPONSE
        disp = DISPLAY if i <= 6 else "structure{unsigned{3}array{}}"          # 7-9 need display config
        rows.append((d, "0-0:21.0.1.255", disp, "OK"))
        if i == 5:
            rows.append((d, "0-0:96.60.0.255", "", "ERROR"))                   # read error
        else:
            bl = BACKLIGHT if i % 2 else "structure{unsigned{1}long_unsigned{0}}"  # even devices need backlight
            rows.append((d, "0-0:96.60.0.255", bl, "OK"))
    with open(out / "get_results.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["serial", "obis", "value", "status"])
        w.writerows(rows)
    with open(out / "devices.csv", "w", newline="", encoding="utf-8") as fh:
        fh.write("serial\n" + "\n".join(DEVICES) + "\n")
    return {"devices": len(DEVICES), "results": len(rows)}
