"""Exercise all fixed-field mismatches in the compact USB receive routine."""

import argparse
from pathlib import Path
import tempfile

from build_usb_compaction_probe import build_usb_compaction_probe
from verify_hold_debounce_core import run_fixture
from verify_persistent_gain import verify as verify_settings


CHECKS = r"""
static int until(struct em8051 *cpu, unsigned entry, unsigned target) {
    cpu->mPC = entry;
    cpu->mTickDelay = 0;
    for (unsigned step=0; step<300 && !faults; ++step) {
        if (cpu->mPC==target) return 1;
        if (cpu->mPC==0x391f || cpu->mPC==0x3a89 ||
            cpu->mPC==0x3991 || cpu->mPC==0x3a82) return 0;
        tick(cpu);
    }
    return 0;
}

static int setup_check(struct em8051 *cpu, unsigned field, unsigned value) {
    static const uint8_t expected[] = {0x21,0x09,0,3,0,0,0x40,0};
    memcpy(cpu->mLowerData+0x4a,expected,sizeof expected);
    cpu->mLowerData[0x4a+field]=(uint8_t)value;
    cpu->mSFR[REG_PSW]=0x88;
    cpu->mSFR[REG_DPL]=0x34;
    cpu->mSFR[REG_DPH]=0x12;
    cpu->mLowerData[8]=0xa5;
    unsigned diff=value^expected[field];
    if (!until(cpu,0x38d7,diff?0x3a89:0x391f) ||
        (cpu->mSFR[REG_PSW]&0xfe)!=0x88 ||
        cpu->mSFR[REG_DPL]!=0x34 || cpu->mSFR[REG_DPH]!=0x12 ||
        cpu->mLowerData[8]!=0xa5 || cpu->mSFR[REG_SP]!=0xac ||
        cpu->mSFR[REG_ACC]!=diff) return 0;
    return 1;
}

static int staged_check(struct em8051 *cpu, unsigned field, unsigned value) {
    static const uint8_t expected[] = {'S','6','C','1',1,1};
    memcpy(memory+0x820e,expected,sizeof expected);
    memory[0x820e + field]=(uint8_t)value;
    return until(cpu,0x3958,value==expected[field]?0x3991:0x3a82);
}

static int test(struct em8051 *cpu) {
    init(cpu);
    for (unsigned field=0;field<8;++field)
        for (unsigned value=0;value<256;++value)
            if(!setup_check(cpu,field,value)) return 0;
    for (unsigned field=0;field<6;++field)
        for (unsigned value=0;value<256;++value)
            if(!staged_check(cpu,field,value)) return 0;
    puts("PASS 2048 SETUP field values, 1536 staged header values, and stock fallback register context");
    return 1;
}
"""


def verify(work: Path) -> None:
    with tempfile.TemporaryDirectory() as directory:
        run_fixture(work, Path(directory), CHECKS, build_usb_compaction_probe(work))
    verify_settings(work, builder=build_usb_compaction_probe, phase=True, reverse=True, digital=True,
                    dma_reset=True, restore_rejected=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    verify(parser.parse_args().legacy_work.resolve())

