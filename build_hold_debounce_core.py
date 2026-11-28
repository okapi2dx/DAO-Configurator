"""Build the SS001 hold and per-button debounce routines for CPU verification.

The XDATA addresses here belong to the emulator fixture. Hardware integration
must use a verified RAM range and an independently calibrated scan period.
"""

from build_quadrature_probe import assemble


HOLD_ARM = 0x4000
HOLD_REPORT = 0x4020
DEBOUNCE_SCAN = 0x4040


def build_timing_core():
    # Input A is the B13/B14 mask. The configured hold is the number of
    # reports to keep sending it, with at least one report for hold=0.
    hold_arm = assemble(HOLD_ARM, """
        fb
        90 80 50 e0 70 @duration
        04
    duration:
        a3 f0 a3 eb f0 22
    """)
    # Called on a scan used for reporting. Return the active mask in A and
    # consume one tick. A newly accepted edge replaces the previous direction.
    hold_report = assemble(HOLD_REPORT, """
        90 80 51 e0 60 @done
        14 f0 a3 e0
    done:
        22
    """)
    # R7 raw report byte, R4 accepted B1–B7, R5 bit mask, R6 loop count.
    # Use one consecutive-sample counter per key. B8 passes through directly.
    debounce = assemble(DEBOUNCE_SCAN, """
        ff 90 80 60 e0 54 7f fc
        7d 01 7e 07 78 61 79 68
    key:
        ef 6c 5d 60 @reset
        88 82 e0 fb 60 @accept
        89 82 e0 04 c3 9b 50 @accept
        2b f0 80 @next
    accept:
        ec 6d fc
    reset:
        89 82 e4 f0
    next:
        08 09 ed 23 fd de @key
        90 80 60 ec f0
        ef 54 80 4c 22
    """)
    return {HOLD_ARM: hold_arm, HOLD_REPORT: hold_report, DEBOUNCE_SCAN: debounce}

