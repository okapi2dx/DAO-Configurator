"""Share the USB copy loop between release thresholds and monitor samples.

CPU test image with a versioned compact monitor report and a physically
placed split settings journal. RAM and EEPROM are still model allocations.
"""
from chatter_split_new_only_reference import image as original, sizes as original_sizes
from build_quadrature_probe import assemble

image = bytearray(original)
sizes = dict(original_sizes)

def replace_once(start, end, old, new):
    old, new = bytes.fromhex(old), bytes.fromhex(new)
    assert len(old) == len(new) and image[start:end].count(old) == 1
    pos = image.index(old, start, end)
    image[pos:pos + len(new)] = new

# Move sequence and last raw before the ring. Ring indices are even;
# addition handles carries which an OR against the new base would lose.
replace_once(0x1938, 0x197e, "90 81 b1", "90 81 a1")
replace_once(0x1938, 0x197e, "23 44 a0", "23 24 a2")
replace_once(0x1d98, 0x1dc3, "90 81 b0", "90 81 a0")
replace_once(0x1d98, 0x1dc3, "7c a0 7e 10", "7c a2 7e 17")
tail = assemble(0x1987, "d0 e0 f8 d0 e0 fc 7e 10 e4 02 38 a6")
image[0x1987:0x199b] = tail.ljust(20, b'\xff')
retired = sizes.pop(0x5300)
image[0x5300:0x5300 + retired] = b'\xff' * retired

# Entry identity is fixed before either main-loop call can occur. Restore
# the two OEM calls and retire the identity-switch-only detach/delay path.
def rewrite(address, old, new):
    old, new = bytes.fromhex(old), bytes.fromhex(new)
    assert image[address:address+len(old)] == old and len(new) <= len(old)
    image[address:address+len(old)] = new.ljust(len(old), b'\xff')

for caller in (0x23f3, 0x241c):
    rewrite(caller, "12 1d 7a", "12 15 42")
rewrite(0x1d7a, "31 7e 60 17 7f 00 7e 10 12 33 c2 31 7e 60 0c c2 af 53 d9 bf ee f0 d2 af 12 34 ab 02 15 42", "")
rewrite(0x197e, "90 81 90 e0 fe a3 e0 6e 22", "")
rewrite(0x1d58, "75 58 27 90 81 91 e0 60 03 75 58 94 01 f4", "75 58 94 01 f4")
rewrite(0x390f, "21 1c", "a1 f4")
rewrite(0x391c, "02 3d f4", "")

# Preserve the old digital flag's parity encoding and fixed Entry bit.
rewrite(0x1924, "b9 03 07 fe 90 81 90 e0 23 4e 44 80 a2 d0 b3 92 e6 02 3b b2",
        "b9 03 02 44 02 44 80 a2 d0 b3 92 e6 02 3b b2")

# Stream sequence, previous mask, eight samples and release thresholds
# from one contiguous RAM range. The desktop strips the previous mask.
rewrite(0x1d66, "90 81 90 e0 ff a3 e0 90 ff dc cf f0 ef f0 74 c7 f0 02 1d 98",
        "90 ff dc 7f 01 ef f0 f0 74 c8 f0 02 1d 98")
old_body = image[0x1d98:0x1dc3]
assert bytes.fromhex("90 81 a0 e0 90 ff dc f0 7c a2 7e 17") in old_body
body = old_body.replace(bytes.fromhex("90 81 a0 e0 90 ff dc f0 7c a2 7e 17"),
                        bytes.fromhex("7c a0 7e 19"))
image[0x1d98:0x1dc3] = body.ljust(len(old_body), b'\xff')
rewrite(0x198d, "7e 10", "7e 0f")

# Link the setter and boot restore back at their original Entry addresses.
# Both paths apply the committed journal record through the same copy routine.
from chatter_split_shared_reference import blocks
from chatter_split_new_only_reference import restore

def place(start, limit, source):
    code = assemble(start, source)
    assert len(code) <= limit-start, (hex(start), len(code), limit-start)
    assert image[start:start+len(code)] == b'\xff' * len(code)
    image[start:start+len(code)] = code
    return len(code)

rewrite(0x3c27, "02 52 00", "")
rewrite(0x3e6c, "12 56 00", "12 29 df")
setter, _ = blocks[0x5200].split("78 c2 7c 61", 1)
setter = (setter.replace("ef c3 94 02", "bf 02 00").replace("ee c3 94 11", "be 11 00").replace("12 3d c7", "b1 c7").replace("12 3a 8c", "51 8c") +
          "78 c2 12 1d 74 02 1d 82\nbad:\n41 82")
setter_bytes = place(0x3c27, 0x3c92, setter)
place(0x1d74, 0x1d82, "7c 61 7a 0a 12 3d c7 7c b2 7a 07 02 3d c7")
place(0x1d82, 0x1d98, """
90 82 14 e0 b4 47 @fine
gain:
02 3b df
fine:
a3 e0 60 @gain
02 3a 00
""")
place(0x197b, 0x1987, "90 81 b2 7e 07 e4 f0 a3 de fc 22")
before, rest = restore.split("8f 00", 1)
_, after = rest.split("e5 f0 22", 1)
restore_bytes = place(0x29df, 0x2a32,
                      "12 19 7b " + before + "8f 00 12 1d 74 e5 f0 22" + after)
for address, length in sizes.items():
    image[address:address+length] = b'\xff' * length
sizes.clear()
assert all(byte == 255 for byte in image[0x4000:])

if __name__ == "__main__":
    print("Compact split final ROM: %d non-FF bytes in 0x0000..0x3f3f" %
          sum(value != 255 for value in image[:0x3f40]))
