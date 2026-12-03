"""Offline Select-multiclick removal sizing experiment, not a firmware build."""
from chatter_split_compact_reference import image as base

image = bytearray(base)
start, end = 0x16a2, 0x170b
assert image[start:start + 6] == bytes.fromhex("78 5e e6 ff 70 05")
assert image[0x287b:0x2881] == bytes.fromhex("ed 30 e0 02 d2 20")

# Disable both flags, retain the original 2P value in R7, and reset the
# long-press timer and latch as the original inactive path does.
replacement = bytes.fromhex("c2 20 c2 28 78 5e e6 ff e4 78 68 f6 c2 27 22")
image[start:end] = replacement.ljust(end - start, b'\xff')

# Do not restore an old enabled value at boot. Keep MOV A,R5 for the next
# boot routine's original accumulator input.
image[0x287b:0x2881] = bytes.fromhex("ed c2 20 00 00 00")

print("original Select toggle block:", end-start, "bytes")
print("replacement:", len(replacement), "bytes")
print("candidate reclaimed:", end-start-len(replacement), "bytes")
print(f"candidate address range 0x{start + len(replacement):04x}..0x{end - 1:04x}")
print("CPU probe only; complete reachability and device behavior not validated")
