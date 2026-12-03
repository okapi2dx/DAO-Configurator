"""Offline mode-zero experiment. Do not flash or treat as a finished build.

Mode zero is a hypothesis based on the OEM mode-cycle order. Confirmation
against the actual two-light controller and other call sites is still needed.
"""
from chatter_split_compact_reference import image as original

image = bytearray(original)
start, end = 0x154e, 0x15b9
assert image[start:start + 5] == bytes.fromhex("78 69 e6 30 e0")
assert image[0x2846:0x284d] == bytes.fromhex("78 86 a6 07 12 36 f8")

# A short branch skips the mode-cycle body. Preserve the rest of the chord
# handler, including the separate LED on/off action.
image[start:end] = b'\xff' * (end - start)
image[start:start + 3] = bytes.fromhex("02 15 b9")

# The OEM boot loader has just read the stored mode. Discard that byte and
# initialize both the live mode (86) and the next OEM shadow-copy to zero.
boot = 0x1560
stub = bytes.fromhex("78 86 76 00 02 28 4a")
image[boot:boot + len(stub)] = stub
image[0x2846:0x284a] = bytes.fromhex("02 15 60 00")

print("original mode-cycle region:", end-start, "bytes")
print("skip and boot stub:", 3+len(stub), "bytes")
print("candidate reclaim:", end-start-3-len(stub), "bytes in two regions")
print("candidate blocks: 0x1551..0x155f 15 bytes, 0x1567..0x15b8 82 bytes")
print("mode zero and reachability unverified; CPU experiment only")
