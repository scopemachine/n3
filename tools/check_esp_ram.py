"""Does the ESP-IDF app's external RAM fit the ESP32-S3's 8 MB of PSRAM?

  idf.py -B <build> size --format json2 --output-file size.json
  python tools/check_esp_ram.py size.json

The C tests use that PSRAM twice over: static, as idf.py size reports it, and the heap of the one test running, up to
TEST_HEAP_MIB (runtime/tests/check.h). Both must fit together. Exits 1 when they do not.
"""
import json
import re
import sys
from pathlib import Path

MIB = 1024 * 1024
PSRAM_BYTES = 8 * MIB
HEAP_BOOKKEEPING_BYTES = 64 * 1024
CHECK_H = Path(__file__).resolve().parents[1] / "runtime" / "tests" / "check.h"


def test_heap_bytes(header):
    found = re.search(r"^#define TEST_HEAP_MIB (\d+)u$", header, re.MULTILINE)
    if found is None:
        raise SystemExit(f"no TEST_HEAP_MIB in {CHECK_H}")
    return int(found[1]) * MIB


def static_bytes(size_report):
    used = [region["used"] for region in size_report["layout"] if region["name"] == "External RAM"]
    if not used:
        raise SystemExit("the size report has no External RAM: not an app built with PSRAM, or its format changed")
    return used[0]


def main(size_json):
    static = static_bytes(json.loads(Path(size_json).read_text()))
    heap = test_heap_bytes(CHECK_H.read_text())
    free = PSRAM_BYTES - HEAP_BOOKKEEPING_BYTES - static - heap
    print(f"external RAM: {static:,} static + {heap:,} of test heap, {free:,} bytes to spare in {PSRAM_BYTES:,}")
    return 0 if free >= 0 else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
