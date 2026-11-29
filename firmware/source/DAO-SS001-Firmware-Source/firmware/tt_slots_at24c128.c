#include "tt_persist.h"
#include "mp01006_at24c128_writer.h"

/* Explicit board configuration is required. Calls run in bank 0 with
 * exclusive bus ownership across reads, writes and recovery. */
#if !defined(TT_EEPROM_SLOT0) || !defined(TT_EEPROM_SLOT1) || \
    !defined(TT_EEPROM_DEVICE) || !defined(TT_EEPROM_POLL_ATTEMPTS)
#error Configure the AT24C128 device, both slots and ACK-poll bound
#endif
#if TT_EEPROM_SLOT0 < 0 || TT_EEPROM_SLOT1 < 0 || \
    TT_EEPROM_SLOT0 + TT_RECORD_SIZE > 0x4000 || \
    TT_EEPROM_SLOT1 + TT_RECORD_SIZE > 0x4000 || \
    (TT_EEPROM_SLOT0 + TT_RECORD_SIZE > TT_EEPROM_SLOT1 && \
     TT_EEPROM_SLOT1 + TT_RECORD_SIZE > TT_EEPROM_SLOT0) || \
    (TT_EEPROM_SLOT0 >> 6) == (TT_EEPROM_SLOT1 >> 6) || \
    (TT_EEPROM_SLOT0 & 63) > 64 - TT_RECORD_SIZE || \
    (TT_EEPROM_SLOT1 & 63) > 64 - TT_RECORD_SIZE || \
    TT_EEPROM_DEVICE < 0 || TT_EEPROM_DEVICE > 7 || \
    TT_EEPROM_POLL_ATTEMPTS < 1 || TT_EEPROM_POLL_ATTEMPTS > 255
#error Invalid AT24C128 slot layout or device configuration
#endif

static uint16_t slot_address(uint8_t slot) {
    return slot == 0 ? TT_EEPROM_SLOT0 : TT_EEPROM_SLOT1;
}

uint8_t tt_slot_read(uint8_t slot, uint8_t TT_BUFFER *record) {
    if (slot > 1 || !record) return 0;
    return ss001_mp_at24c128_read_candidate(1, TT_EEPROM_DEVICE,
                                           slot_address(slot), record, TT_RECORD_SIZE);
}

static uint8_t write_byte(uint16_t address, uint8_t value) {
    return ss001_mp_at24c128_write_candidate(1, TT_EEPROM_DEVICE, address,
              value, TT_EEPROM_POLL_ATTEMPTS) == SS001_AT24_WRITE_VERIFIED;
}

uint8_t tt_slot_write(uint8_t slot, const uint8_t TT_BUFFER *record) {
    uint16_t address;
    uint8_t offset;
    if (slot > 1 || !record) return 0;
    address = slot_address(slot);
    if (!write_byte(address, 0)) return 0;
    for (offset = 1; offset < TT_RECORD_SIZE; ++offset)
        if (!write_byte(address + offset, record[offset])) return 0;
    return write_byte(address, record[0]);
}
