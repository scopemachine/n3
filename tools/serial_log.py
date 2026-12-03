"""Log a board's serial lines with the host's time, for hours or days (the soak firmware, runtime/apps/esp-idf).

  python tools/serial_log.py /dev/ttyACM0 out/hw/soak_1.log

Runs on the host with pyserial (ESP-IDF's Python environment has it), not in the container. It opens the port without
toggling DTR/RTS, so the board is not reset and its counters survive; it appends, and reconnects if the port goes
away (a USB reset, the board rebooting). Each line: ISO time (UTC), a tab, the board's line.
"""
import sys
import time
from datetime import datetime, timezone

import serial

RETRY_SECONDS = 5


def open_quietly(port):
    """The port, opened without the DTR/RTS edge that resets an ESP32 on USB."""
    link = serial.Serial()
    link.port, link.baudrate, link.timeout = port, 115200, 5
    link.dtr = link.rts = False
    link.open()
    return link


def log(port, path):
    with open(path, "a", buffering=1) as out:
        while True:
            try:
                with open_quietly(port) as link:
                    out.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')}\t# connected\n")
                    while True:
                        line = link.readline().decode(errors="replace").rstrip()
                        if line:
                            out.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')}\t{line}\n")
            except (serial.SerialException, OSError) as error:
                out.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')}\t# lost the port: {error}\n")
                time.sleep(RETRY_SECONDS)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    log(sys.argv[1], sys.argv[2])
