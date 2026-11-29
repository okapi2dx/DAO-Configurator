#include <assert.h>
#include <string.h>
#include "tt_usb_service.h"
#include "mp01006_at24c128_writer.h"

static uint8_t eeprom[0x200];
static uint8_t packet[] = {0x74, 1, 2, 1, 5, 0, 244, 1};
static uint8_t response[8];
static uint8_t response_length, fifo_reads, sends, stalls, writes;
static uint8_t fail_on_write = 255;
static const uint8_t set[] = {0x21, 9, 0, 3, 1, 0, 8, 0};
static const uint8_t get[] = {0xa1, 1, 0, 3, 1, 0, 8, 0};
static const uint8_t oem[] = {0x80, 6, 0, 1, 0, 0, 18, 0};

uint8_t ss001_mp_ep0_read_candidate(uint8_t *out, uint8_t length, uint8_t capacity) {
    assert(length == 8 && capacity == 8);
    ++fifo_reads;
    memcpy(out, packet, length);
    return 1;
}

uint8_t ss001_mp_ep0_send(const uint8_t *in, uint8_t length) {
    ++sends;
    response_length = length;
    if (length) memcpy(response, in, length);
    return 1;
}

void ss001_mp_ep0_reject_candidate(void) { ++stalls; }

uint8_t ss001_mp_at24c128_read_candidate(uint8_t ready, uint8_t device,
                                        uint16_t address, uint8_t *out, uint8_t length) {
    assert(ready == 1 && device == 0 && length == 8);
    assert(address == 0x100 || address == 0x140);
    memcpy(out, eeprom + address, length);
    return 1;
}

uint8_t ss001_mp_at24c128_write_candidate(uint8_t ready, uint8_t device,
                                         uint16_t address, uint8_t data, uint8_t polls) {
    assert(ready == 1 && device == 0 && polls == 16);
    assert((address >= 0x100 && address < 0x108) ||
           (address >= 0x140 && address < 0x148));
    if (++writes == fail_on_write) return 0;
    eeprom[address] = data;
    return SS001_AT24_WRITE_VERIFIED;
}

int main(void) {
    tt_usb_transfer transfer;
    tt_runtime runtime;
    memset(eeprom, 0xff, sizeof(eeprom));
    tt_usb_cancel(&transfer);
    assert(tt_runtime_restore(&runtime, 127));

    assert(tt_usb_setup(&transfer, set, 1) == TT_EP0_SET);
    assert(tt_usb_mp_receive(&transfer, 0, 8) == TT_USB_NO_WORK);
    assert(tt_usb_mp_reply(&transfer, 1, &runtime) == TT_USB_NO_WORK);
    assert(tt_usb_mp_receive(&transfer, 1, 7) == TT_USB_STALL);
    assert(!fifo_reads && !writes && !sends && stalls == 1);

    assert(tt_usb_setup(&transfer, set, 2) == TT_EP0_SET);
    assert(tt_usb_mp_receive(&transfer, 2, 8) == TT_USB_STAGED);
    assert(tt_usb_setup(&transfer, oem, 3) == TT_EP0_OEM);
    assert(tt_usb_mp_reply(&transfer, 2, &runtime) == TT_USB_NO_WORK);
    assert(!writes);

    assert(tt_usb_setup(&transfer, set, 4) == TT_EP0_SET);
    assert(tt_usb_mp_receive(&transfer, 4, 8) == TT_USB_STAGED);
    assert(!writes);
    assert(tt_usb_mp_reply(&transfer, 4, &runtime) == TT_USB_SEND_STATUS);
    assert(sends == 1 && response_length == 0 && writes == 9 && eeprom[0x100] == 0xd5);
    assert(tt_usb_mp_reply(&transfer, 4, &runtime) == TT_USB_NO_WORK);

    assert(tt_usb_setup(&transfer, set, 5) == TT_EP0_SET);
    packet[3] = 7;
    fail_on_write = writes + 4;
    assert(tt_usb_mp_receive(&transfer, 5, 8) == TT_USB_STAGED);
    assert(tt_usb_mp_reply(&transfer, 5, &runtime) == TT_USB_STALL);
    assert(eeprom[0x140] == 0 && runtime.deadzone == 1 && stalls == 2);

    tt_usb_cancel(&transfer);
    assert(tt_runtime_restore(&runtime, 127));
    assert(tt_usb_setup(&transfer, get, 6) == TT_EP0_GET);
    assert(tt_usb_mp_reply(&transfer, 6, &runtime) == TT_USB_SEND_DATA);
    packet[3] = 1;
    assert(sends == 2 && response_length == 8 && !memcmp(response, packet, 8));
    return 0;
}
