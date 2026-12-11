import machine
import time


# RP2040 accepts up to about 8.3 seconds.
DEFAULT_TIMEOUT_MS = 8000
REBOOT_TIMEOUT_MS = 5000

_wdt = None


def start(timeout_ms=DEFAULT_TIMEOUT_MS):
    """Start the hardware watchdog. It cannot be stopped once started."""
    global _wdt

    if _wdt is None:
        _wdt = machine.WDT(timeout=timeout_ms)

    _wdt.feed()


def is_running():
    return _wdt is not None


def feed():
    """Feed the watchdog. Does nothing until start() is called."""
    if _wdt is not None:
        _wdt.feed()


def sleep(seconds):
    """time.sleep() that keeps feeding the watchdog."""
    end = time.ticks_add(time.ticks_ms(), int(seconds * 1000))

    while True:
        feed()
        remain = time.ticks_diff(end, time.ticks_ms())

        if remain <= 0:
            break

        time.sleep_ms(min(remain, 1000))


def reboot():
    """Stop feeding and let the watchdog reset the board."""
    print("Rebooting by watchdog...")

    if _wdt is None:
        machine.WDT(timeout=REBOOT_TIMEOUT_MS)

    while True:
        time.sleep(1)
