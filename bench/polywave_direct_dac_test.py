# PolyWave (tt_um_odgrip_polywave) - direct DAC mode test
# For the Tiny Tapeout demoboard MicroPython SDK.
#
# It writes static codes to the 4 DACs, so the outputs ua[0..3] can be
# measured with a multimeter or a DC-coupled scope (no bandwidth problem).
#
# Direct mode (from docs/info.md):
#   ui_in[7]   = 1 -> direct DAC mode
#   ui_in[5:4] = DAC channel (0..3 -> ua[0..3])
#   ui_in[3]   = byte select (0 = low byte, 1 = high byte)
#   uio_in     = byte value
#   ui_in[6]   = load strobe, the byte is loaded on the rising edge

import time
from ttboard.demoboard import DemoBoard
from ttboard.mode import RPMode

DIRECT = 1 << 7
LOAD = 1 << 6
HIGH = 1 << 3

tt = DemoBoard.get()
tt.shuttle.tt_um_odgrip_polywave.enable()
tt.mode = RPMode.ASIC_RP_CONTROL
tt.uio_oe_pico.value = 0xFF       # the RP2040 drives uio (the design only reads it)
tt.clock_project_PWM(1000000)     # 1 MHz clock, in case the strobe is sampled on the clock


def ctrl(ch, high):
    return DIRECT | (ch << 4) | (HIGH if high else 0)


def write_byte(ch, high, value):
    tt.uio_in.value = value & 0xFF
    tt.ui_in.value = ctrl(ch, high)          # strobe low
    time.sleep_ms(1)
    tt.ui_in.value = ctrl(ch, high) | LOAD   # rising edge: load
    time.sleep_ms(1)
    tt.ui_in.value = ctrl(ch, high)          # strobe low again
    time.sleep_ms(1)


def write_code(ch, code):
    write_byte(ch, False, code & 0xFF)
    write_byte(ch, True, (code >> 8) & 0xFF)


def all_dacs(code):
    for ch in range(4):
        write_code(ch, code)


# Reset with direct mode already selected
tt.ui_in.value = DIRECT
tt.reset_project(True)
time.sleep_ms(10)
tt.reset_project(False)
time.sleep_ms(10)
print("uo_out =", hex(int(tt.uo_out.value)))

# 1) Static levels: measure the DC voltage on ua[0..3] during each pause.
#    Expected: about 0 V, half of the supply, full supply.
for code in (0x0000, 0x8000, 0xFFFF):
    all_dacs(code)
    print("All DACs at", hex(code), "- measure ua[0..3] now (10 s)")
    time.sleep(10)

# 2) Slow staircase on all DACs: 256 steps of the high byte, about 8 s.
print("Slow ramp on all DACs")
all_dacs(0x0000)
for hi in range(256):
    for ch in range(4):
        write_byte(ch, True, hi)
    time.sleep_ms(20)

# 3) Mid-scale carry on DAC A (ua[0]): 0x7FFF <-> 0x8000, 1 s each.
print("DAC A: 0x7FFF <-> 0x8000")
for _ in range(5):
    write_code(0, 0x7FFF)
    time.sleep(1)
    write_code(0, 0x8000)
    time.sleep(1)

print("Done")
