"""Summarise a soak log written by tools/serial_log.py from the soak firmware (runtime/apps/esp-idf, N3_APP=soak).

  python3 tools/soak_report.py out/hw/soak_1.log

Reports the run's length, board resets (uptime going back), errors and missed ticks of both node tasks, their worst
ticks, trace-id wraps, the lowest free stack and internal heap, and temperature and light hour by hour, in the host's
local time (the log itself is in UTC).
"""
import sys
from collections import defaultdict
from datetime import datetime

FIELDS = ("uptime_s golden_ticks golden_passes golden_errors golden_missed golden_minute_worst_us golden_worst_us "
          "golden_stack_free long_ticks long_passes long_errors long_missed long_minute_worst_us long_worst_us "
          "long_stack_free long_wraps internal_heap_min temp_c10 light_mean light_min light_max").split()


def reports(path):
    """(host time, {field: int}) for every report line; error and reset lines as (host time, text), except the
    boot before the first report (the reset that started the run, from flashing or plugging in)."""
    rows, errors = [], []
    for line in open(path, errors="replace"):
        stamp, _, text = line.rstrip("\n").partition("\t")
        if text.startswith("n3-soak:") and text[8:9].isdigit():
            values = text[8:].split(",")
            if len(values) == len(FIELDS):
                rows.append((datetime.fromisoformat(stamp).astimezone(), dict(zip(FIELDS, map(int, values)))))
        elif "ERROR" in text or "Guru" in text or "task_wdt" in text or (text.startswith("rst:") and rows):
            errors.append((stamp, text))
    return rows, errors


def segments(rows):
    """Splits the reports where the uptime goes back (a reset): each segment is one boot."""
    runs, current = [], []
    for row in rows:
        if current and row[1]["uptime_s"] < current[-1][1]["uptime_s"]:
            runs.append(current)
            current = []
        current.append(row)
    return runs + ([current] if current else [])


def main(path):
    rows, errors = reports(path)
    if not rows:
        sys.exit("no soak reports in " + path)
    boots = segments(rows)
    print(f"{rows[0][0]:%Y-%m-%d %H:%M} to {rows[-1][0]:%Y-%m-%d %H:%M} (local time), {len(rows)} reports, {len(boots)} boot(s)")
    for k, boot in enumerate(boots, 1):
        last = boot[-1][1]
        print(f"boot {k}: uptime {last['uptime_s'] / 3600:.2f} h")
        for task in ("golden", "long"):
            print(f"  {task:6}: {last[task + '_ticks']} ticks, {last[task + '_errors']} errors, {last[task + '_missed']} missed, "
                  f"worst tick {last[task + '_worst_us'] / 1000:.1f} ms, stack free at least "
                  f"{min(r[task + '_stack_free'] for _, r in boot if r[task + '_stack_free'])} bytes")
        print(f"  trace-id wraps of the long-lived node: {last['long_wraps']}; internal heap free at least "
              f"{min(r['internal_heap_min'] for _, r in boot)} bytes")
    hours = defaultdict(list)
    for stamp, r in rows:
        hours[stamp.strftime("%m-%d %H:00")].append(r)
    print("\nhour (local) temp °C      light mean (min-max)   worst tick golden / long (ms)")
    for hour, rs in hours.items():
        temps = [r["temp_c10"] / 10 for r in rs]
        print(f"{hour}  {min(temps):4.1f}-{max(temps):4.1f}  {sum(r['light_mean'] for r in rs) / len(rs):8.0f} "
              f"({min(r['light_min'] for r in rs)}-{max(r['light_max'] for r in rs)})"
              f"      {max(r['golden_minute_worst_us'] for r in rs) / 1000:5.1f} / {max(r['long_minute_worst_us'] for r in rs) / 1000:5.1f}")
    if not errors:
        print("\nno errors and no resets since the run started")
    else:
        print(f"\nPROBLEM: {len(errors)} error or reset line(s) since the run started; the first:")
        for stamp, text in errors[:10]:
            print(f"  {stamp} {text}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
