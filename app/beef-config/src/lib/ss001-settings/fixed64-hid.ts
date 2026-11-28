import {encodeFixed64,decodeFixed64,fixed64Crc} from './fixed64';
import type {Ss001TurntableSettings} from './types/ss001-turntable-settings';

/** Matched HID variant: Report ID1 +63 data bytes =64 wire/native bytes.
 * WebHID sends ID1 separately and63 data bytes. No device access is enabled. */
export function encodeFixed64HidReport(settings:Ss001TurntableSettings,sequence:number):Uint8Array {
  const wire=encodeFixed64(settings,sequence);wire[0]=1;
  new DataView(wire.buffer).setUint16(62,fixed64Crc(wire.subarray(0,62)),true);
  return wire;
}
export function decodeFixed64HidReport(data:DataView):{settings:Ss001TurntableSettings;sequence:number} {
  if(data.byteLength!==63&&data.byteLength!==64)throw new Error('Expected ID1/63-byte HID report');
  const wire=new Uint8Array(64);const offset=data.byteLength===63?1:0;
  wire[0]=1;for(let i=0;i<data.byteLength;i++)wire[i+offset]=data.getUint8(i);
  if(wire[0]!==1||new DataView(wire.buffer).getUint16(62,true)!==fixed64Crc(wire.subarray(0,62)))throw new Error('Invalid HID report ID/CRC');
  // Normalize only after verifying the ORIGINAL wire CRC; reuse value checks.
  wire[0]=0x53;new DataView(wire.buffer).setUint16(62,fixed64Crc(wire.subarray(0,62)),true);
  return decodeFixed64(new DataView(wire.buffer));
}
export function fixed64WebHidBody(report:Uint8Array):Uint8Array {
  const wire=Uint8Array.from(report);
  if(wire.byteLength!==64)throw new Error('Expected complete numbered report');
  decodeFixed64HidReport(new DataView(wire.buffer));return wire.slice(1);
}
