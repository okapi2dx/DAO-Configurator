import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from audit_full_tt_rom import FIRMWARE, MOTION
from audit_paged_memory import link_paged_overlay

FIXTURE = r"""
#include <stdint.h>
#include <stdio.h>
#include "tt_runtime.h"
int main(void) {
    tt_runtime state;
    uint8_t axis=0, buttons=0;
    uint32_t seed=1;
    if (!tt_runtime_restore(&state,127)) return 1;
    for (unsigned i=0;i<4096;i++) {
        seed=seed*1664525u+1013904223u;
        int8_t edge=(int8_t)((seed>>24)%3)-1;
        uint16_t elapsed=(i%31==0)?1001:(i%13==0)?255:(i%7==0)?30:1;
        if (i%127==0) edge=2;
        uint8_t ok=tt_runtime_step(&state,edge,elapsed,&axis,&buttons);
        printf("%u %u %u\n",ok,axis,buttons);
    }
    return 0;
}
"""

class FixedOutputOnlyTests(unittest.TestCase):
    def test_digital_outputs_match(self):
        gcc=shutil.which("gcc")
        if not gcc:
            self.skipTest("GCC required")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            fixture=root/"fixture.c"
            fixture.write_text(FIXTURE)
            for mode in (1,3):
                for zone,hold in ((0,0),(0,255),(50,0),(50,255),(12,30)):
                    for gain in (1,5,10):
                        with self.subTest(mode=mode,zone=zone,hold=hold,gain=gain):
                            outputs=[]
                            for flags in ([],["-DSS001_TT_FIXED_OUTPUT_ONLY"]):
                                exe=root/"fixture.exe"
                                subprocess.run([gcc,"-std=c99","-Wall","-Wextra","-Werror","-DSS001_TT_SMALL_RUNTIME","-DSS001_TT_BUILD_FIXED",f"-DSS001_TT_FIXED_MODE={mode}",f"-DSS001_TT_FIXED_SENSITIVITY={gain}",f"-DSS001_TT_FIXED_DEADZONE={zone}",f"-DSS001_TT_FIXED_HOLD_MS={hold}",*flags,"-I"+str(FIRMWARE),"-I"+str(MOTION),str(FIRMWARE/"tt_runtime.c"),str(FIRMWARE/"tt_small_motion.c"),str(fixture),"-o",str(exe)],check=True)
                                outputs.append(subprocess.check_output([str(exe)]))
                            self.assertEqual(*outputs)
    def test_rom_budget(self):
        options=dict(with_io=True,fixed_config=True,sensitivity=5,deadzone=12,hold_ms=30,mode=3)
        _, baseline=link_paged_overlay(**options)
        _, compact=link_paged_overlay(**options,fixed_output_only=True)
        self.assertLess(compact["candidate_rom_bytes"],baseline["candidate_rom_bytes"])
        self.assertFalse(compact["hardware_validated"])
        with self.assertRaises(ValueError):
            link_paged_overlay(fixed_config=True,mode=0,fixed_output_only=True)
