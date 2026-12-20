import machine


# Why the board restarted, kept in RAM that survives a reset.
#
# The RP2040 watchdog has eight 32-bit scratch registers. machine.reset()
# and watchdog resets keep their values; power-on clears them. pico-sdk's
# watchdog_reboot() uses 4-7, and MicroPython does not touch 0-3, so 0-3
# are used here. Nothing is written to flash.
#
# The addresses do not fit in a small int, so they are created once here
# and never inside an interrupt.

SCRATCH0 = 0x4005800C  # MARK + reason
SCRATCH1 = 0x40058010  # stage * 256 + (wlan.status() & 0xFF)
SCRATCH2 = 0x40058014  # last RSSI with the sign flipped (-67 -> 67)
SCRATCH3 = 0x40058018  # seconds since boot

MARK = 0x5A00

RECOVERY_FAILED = 1
FATAL = 2
SOFT_WDT = 3

_REASONS = {
    RECOVERY_FAILED: "recovery_failed",
    FATAL: "fatal",
    SOFT_WDT: "soft_wdt",
}

STAGES = ("", "wifi_down", "zbx_connect", "zbx_send", "zbx_recv")


def _stage_code(stage):
    try:
        return STAGES.index(stage)
    except ValueError:
        return 0


def note_stage(stage, status):
    """Keep where the last send failed. stage=None clears it."""
    code = _stage_code(stage) if stage else 0
    if status is None:
        status = 0
    machine.mem32[SCRATCH1] = code * 256 + (status & 0xFF)


def note_alive(rssi, uptime):
    """Keep the last RSSI and the seconds since boot."""
    machine.mem32[SCRATCH2] = -rssi if rssi and rssi < 0 else 0
    machine.mem32[SCRATCH3] = uptime if uptime > 0 else 0


def mark(reason):
    """Record the reason just before machine.reset()."""
    machine.mem32[SCRATCH0] = MARK | reason


def take(cause_name, power_on):
    """Read what the last run left, clear it, and describe it.

    Returns a string such as
    "WDT_RESET recovery_failed stage=zbx_connect status=3 rssi=-72 up=5400".
    """
    regs = [machine.mem32[a] for a in (SCRATCH0, SCRATCH1, SCRATCH2, SCRATCH3)]

    for a in (SCRATCH0, SCRATCH1, SCRATCH2, SCRATCH3):
        machine.mem32[a] = 0

    if power_on:
        # Power was lost. Whatever is left is not from the last run.
        return cause_name

    parts = [cause_name]

    if regs[0] & 0xFF00 == MARK:
        reason = regs[0] & 0xFF
        parts.append(_REASONS.get(reason, "reason{}".format(reason)))
    else:
        parts.append("unknown")

    stage = (regs[1] >> 8) & 0xFF
    if 0 < stage < len(STAGES):
        status = regs[1] & 0xFF
        if status >= 128:
            status -= 256
        parts.append("stage={}".format(STAGES[stage]))
        parts.append("status={}".format(status))

    if regs[2]:
        parts.append("rssi=-{}".format(regs[2]))

    if regs[3]:
        parts.append("up={}".format(regs[3]))

    return " ".join(parts)
