#ifndef SS001_STATE_MEMORY_H
#define SS001_STATE_MEMORY_H
/* Optional experimental ABI: all annotated state objects and subobjects must
 * reside in XRAM, including annotated eight-byte SETUP buffers. Backend/binding
 * tables must reside in code ROM. Compile EVERY caller/callee with the same flag.
 * This selects an address space; it does not establish actual MCU XRAM size. */
#if defined(SS001_COMPACT_IDATA_STATE)
#if !defined(__SDCC_mcs51) || defined(SS001_EXPERIMENTAL_XDATA_STATE)
#error Compact IDATA state requires MCS-51 and excludes XDATA state
#endif
#define SS001_STATE __idata
#define SS001_ROM __code
#elif defined(SS001_EXPERIMENTAL_XDATA_STATE)
#if !defined(__SDCC_mcs51)
#error SS001_EXPERIMENTAL_XDATA_STATE requires the SDCC MCS-51 target
#endif
#define SS001_STATE __xdata
#define SS001_ROM __code
#else
#define SS001_STATE
#define SS001_ROM
#endif
#endif
