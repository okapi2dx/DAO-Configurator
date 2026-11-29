"""Check every wire gain and each setting index against the 8051 setter."""

import argparse
from pathlib import Path
import tempfile

from build_timing_setter_probe import SETTING_ENTRY, build_timing_setter
from verify_hold_debounce_core import run_fixture


CHECKS = r"""
static int set_value(struct em8051 *cpu, unsigned field, unsigned raw, int valid) {
    uint8_t expected[10], fraction[2];
    memcpy(expected, memory + 0x8061, sizeof expected);
    memcpy(fraction, memory + 0x8072, sizeof fraction);
    memory[0x8215]=(uint8_t)field;
    memory[0x821e]=(uint8_t)raw;
    memory[0x821f]=(uint8_t)(raw>>8);
    if(valid && field==0) {
        expected[0]=(uint8_t)raw;
        expected[1]=(uint8_t)(raw>>8);
        fraction[0]=fraction[1]=0;
    } else if(valid) {
        expected[field+1]=(uint8_t)raw;
    }
    return run(cpu,0x4040,0)>=0 && ((cpu->mSFR[REG_PSW]>>7)==valid) &&
        !memcmp(expected,memory+0x8061,sizeof expected) &&
        !memcmp(fraction,memory+0x8072,sizeof fraction);
}

static int test(struct em8051 *cpu) {
    init(cpu);
    for(unsigned value=0;value<=65535;value++) {
        memory[0x8072]=0x39;memory[0x8073]=0xf5;
        if(!set_value(cpu,0,value,value<=2000)) {
            fprintf(stderr,"gain validation failed at %u\n",value);return 0;
        }
    }
    for(unsigned field=1;field<=8;field++)for(unsigned value=0;value<=255;value++)
        if(!set_value(cpu,field,value,1)||!set_value(cpu,field,value+256,0))return 0;
    for(unsigned field=9;field<=255;field++)
        if(!set_value(cpu,field,0,0)||!set_value(cpu,field,2000,0))return 0;
    puts("PASS 65536 gain values, every hold/debounce byte, unsupported selectors and no partial writes");
    return 1;
}
"""


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    work = parser.parse_args().legacy_work.resolve()
    code = build_timing_setter()
    image = bytearray(65536)
    image[SETTING_ENTRY:SETTING_ENTRY + len(code)] = code
    with tempfile.TemporaryDirectory() as directory:
        run_fixture(work, Path(directory), CHECKS, image)
    print(f'Setter instruction size: {len(code)} bytes')

