import {encodeSs001TurntableSettings, decodeSs001TurntableSettings, type Ss001TurntableSettings} from './types/ss001-turntable-settings';

/** Proposed fixed64 application envelope. No HID I/O or persistence here.
 * WebHID body=64; native HidD buffer=00+64. Neither is Feature ID1/wire9.
 * Not compatible with diagnostic9637 or an advertised production firmware. */
export function fixed64Crc(bytes: Uint8Array): number {
  let crc=0xffff;
  for(const byte of bytes){
    crc^=byte<<8;
    for(let bit=0;bit<8;bit++)crc=((crc&0x8000)?(crc<<1)^0x1021:crc<<1)&0xffff;
  }
  return crc;
}
export function encodeFixed64(settings:Ss001TurntableSettings,sequence:number):Uint8Array {
  if(!Number.isInteger(sequence)||sequence<0||sequence>0xffffffff)throw new Error('Invalid sequence');
  const settingsBody=encodeSs001TurntableSettings(settings);
  const body=new Uint8Array(64);const view=new DataView(body.buffer);
  body.set([0x53,0x36,0x43,0x31,1,1]);view.setUint32(6,sequence,true);
  body.set(settingsBody,10);view.setUint16(62,fixed64Crc(body.subarray(0,62)),true);
  return body;
}
export function decodeFixed64(data:DataView):{settings:Ss001TurntableSettings;sequence:number} {
  if(data.byteLength!==64)throw new Error('Expected64-byte body');
  // Own a snapshot so caller mutations cannot separate validation from decode.
  const body=new Uint8Array(64);for(let i=0;i<64;i++)body[i]=data.getUint8(i);
  const view=new DataView(body.buffer);
  if(body[0]!==0x53||body[1]!==0x36||body[2]!==0x43||body[3]!==0x31||body[4]!==1||body[5]!==1)throw new Error('Invalid fixed64 header');
  if(body.subarray(18,62).some(byte=>byte!==0))throw new Error('Invalid reserved byte');
  if(view.getUint16(62,true)!==fixed64Crc(body.subarray(0,62)))throw new Error('Invalid fixed64 CRC');
  return {settings:decodeSs001TurntableSettings(new DataView(body.buffer,10,8)),sequence:view.getUint32(6,true)};
}
export function toNativeHidBuffer(body:Uint8Array):Uint8Array {
  const snapshot=Uint8Array.from(body);
  decodeFixed64(new DataView(snapshot.buffer));
  const wire=new Uint8Array(65);wire.set(snapshot,1);return wire;
}
