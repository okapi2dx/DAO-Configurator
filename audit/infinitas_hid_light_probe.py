"""Offline HID-Light output experiment. Not a flashable firmware build."""
from infinitas_mode_space_probe import image as base

image = bytearray(base)
normal = bytes(image[0x056f:0x05a1])
light = bytes(image[0x05a1:0x0707])
assert normal[:6] == bytes.fromhex("05 01 09 04 a1 01")
assert normal[-2:] == bytes.fromhex("c0 c0")
led_start = light.index(bytes.fromhex("05 0a 0a 01 00 a1 02"))
led_end = light.index(bytes.fromhex("06 55 ff 0a 07 b0"), led_start)
original_output = light[led_start:led_end]
# HID global report size/count persist across logical collections. The
# preceding input padding already sets count 1. Keep every LED collection.
assert normal[-8:] == bytes.fromhex("75 08 95 01 81 03 c0 c0")
output = bytearray()
for ordinal in range(1, 12):
    original_led = bytes.fromhex("05 0a 0a") + bytes([ordinal]) + bytes.fromhex(
        "00 a1 02 05 08 0a 4b 00 75 01 95 01 91 02 c0")
    offset = (ordinal - 1) * len(original_led)
    assert original_output[offset:offset + len(original_led)] == original_led
    output.extend(bytes.fromhex("05 0a 09") + bytes([ordinal]))
    output.extend(bytes.fromhex("a1 02 05 08 09 4b"))
    if ordinal == 1:
        output.extend(bytes.fromhex("75 01"))
    output.extend(bytes.fromhex("91 02 c0"))
assert original_output[11 * len(original_led):] == bytes.fromhex("95 01 75 05 91 01")
output.extend(bytes.fromhex("75 05 91 01"))

# Use HID-Light's original 11 LED usages and padding. Assign report ID 1
# to the original INFINITAS input fields as well, as HID IDs are global.
descriptor = normal[:6] + bytes.fromhex("85 01") + normal[6:-2] + output + normal[-2:]
previous_length = len(normal) + 2 + len(original_output)
assert len(descriptor) < 256 and previous_length <= len(light)
assert image[0x046b:0x046d] == bytes.fromhex("32 00")
image[0x046b:0x046d] = len(descriptor).to_bytes(2, "little")
image[0x05a1:0x05a1 + len(descriptor)] = descriptor
image[0x05a1 + len(descriptor):0x05a1 + previous_length] = b'\xff' * (previous_length - len(descriptor))

assert image[0x18c8:0x18d3] == bytes.fromhex("75 47 32 75 57 05 75 58 6f 01 e7")
# AJMP to the adjacent OEM pointer setup and common USB reply path.
assert image[0x18c0:0x18c8] == bytes.fromhex("75 57 05 75 58 a1 01 ea")
image[0x18c8:0x18d3] = bytes.fromhex("75 46 00 75 47") + bytes([len(descriptor)]) + bytes.fromhex("01 c0 ff ff ff")

# Prefix the original input payload with the report ID.
assert image[0x1551:0x155b] == b'\xff' * 10
image[0x1551:0x155a] = bytes.fromhex("90 ff dc 74 01 f0 02 36 0e")
assert image[0x326a:0x3270] == bytes.fromhex("12 36 0e 75 fa 05")
image[0x326a:0x3270] = bytes.fromhex("12 15 51 75 fa 06")

print("descriptor length", len(descriptor), "bytes; LED output block", len(output), "bytes")
print("INFINITAS input report ID 1 plus five existing payload bytes")
print("Unverified physical ROM ownership and USB host behavior; DO NOT FLASH")
