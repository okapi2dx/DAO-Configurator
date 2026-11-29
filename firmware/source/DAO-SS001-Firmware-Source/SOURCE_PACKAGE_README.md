# DAO SS001 Firmware Source Package

This directory contains the SS001 v1.23 stock-HEX-based firmware development source set.

Included content
- `firmware/` contains the 8051 C implementation modules and headers.
- Root Python files and `tests/` contain offline build, patch, audit, emulator, and regression-test sources.
- `stock/SS001_v1.23.hex` is the immutable OEM input image required by the build and verification scripts.
- Japanese project notes document the design history, assumptions, and verification results.
- `SOURCE_MANIFEST_SHA256.txt` records SHA-256 hashes for the packaged source files.

Verification commands
- `python -m unittest discover -s tests -v`
- `python rom_gate.py --report baseline-audit.json`

Qualification status
- The source modules and candidate HEX generation are development work based on offline analysis and emulation.
- The latest project record reports 190 offline tests passing as of 2026-11-24.
- Physical USB, EEPROM, turntable timing, hardware interrupt behavior, and on-device write/readback remain unqualified.
- All generated candidate profiles are marked `flash_ready=false`, `hardwareBringupApproved=false`, and `productQualified=false`.
- Do not treat an offline candidate HEX as a qualified firmware release.

OEM input image
- `stock/SS001_v1.23.hex`
- SHA-256 `fdfa6ab7abd55a7370a438dc9571b266aad1783882858ec94b3f6f1cd9454d3c`
