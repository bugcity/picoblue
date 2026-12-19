import machine
import time

import bootinfo


# Software watchdog.
#
# The RP2040 hardware watchdog cannot be stopped once started, so it kept
# resetting the board (and dropping USB) after a PC tool such as Thonny,
# rshell or mpremote stopped main.py. This watchdog checks from a timer
# callback instead: it still resets the board if the program stops feeding,
# but it stops on Ctrl-C, and a soft reset clears it.

DEFAULT_TIMEOUT_MS = 30000
CHECK_PERIOD_MS = 1000

_timer = None
_timeout_ms = DEFAULT_TIMEOUT_MS
_last_feed = 0

# Made once here: the address is not a small int, and _check must not
# allocate.
_SCRATCH0 = bootinfo.SCRATCH0
_MARK_SOFT_WDT = bootinfo.MARK | bootinfo.SOFT_WDT


def _check(timer):
    # Runs in interrupt context on 1.26+, so it must not allocate.
    if time.ticks_diff(time.ticks_ms(), _last_feed) > _timeout_ms:
        machine.mem32[_SCRATCH0] = _MARK_SOFT_WDT
        machine.reset()


def start(timeout_ms=DEFAULT_TIMEOUT_MS):
    global _timer, _timeout_ms

    _timeout_ms = timeout_ms
    feed()

    if _timer is None:
        try:
            # MicroPython 1.26 or later: run the check in the interrupt.
            _timer = machine.Timer(
                mode=machine.Timer.PERIODIC,
                period=CHECK_PERIOD_MS,
                callback=_check,
                hard=True,
            )
        except TypeError:
            # 1.25 and earlier have no hard= argument. The check then runs
            # as a scheduled callback, between Python steps and during
            # sleeps and socket waits.
            _timer = machine.Timer(
                mode=machine.Timer.PERIODIC,
                period=CHECK_PERIOD_MS,
                callback=_check,
            )


def stop():
    global _timer

    if _timer is not None:
        _timer.deinit()
        _timer = None


def is_running():
    return _timer is not None


def feed():
    global _last_feed
    _last_feed = time.ticks_ms()


def sleep(seconds):
    """time.sleep() that keeps feeding the watchdog."""
    end = time.ticks_add(time.ticks_ms(), int(seconds * 1000))

    while True:
        feed()
        remain = time.ticks_diff(end, time.ticks_ms())

        if remain <= 0:
            break

        time.sleep_ms(min(remain, 1000))


def reboot(reason=None):
    """Reset the board. reason (bootinfo.*) is sent after the next boot."""
    print("Rebooting...")
    if reason is not None:
        bootinfo.mark(reason)
    stop()
    time.sleep(1)
    machine.reset()
