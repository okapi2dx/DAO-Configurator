import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {registerHooks} from 'node:module';
const hook=registerHooks({resolve(s,c,next){return next(['./fixed64','./types/ss001-turntable-settings'].includes(s)?s+'.ts':s,c);}});
const {encodeFixed64HidReport:encode,decodeFixed64HidReport:decode,fixed64WebHidBody:webBody}=await import('./src/lib/ss001-settings/fixed64-hid.ts');
hook.deregister();
const view=b=>new DataView(b.buffer,b.byteOffset,b.byteLength);
const fixture=JSON.parse(readFileSync(new URL('./fixtures/ss001-fixed64-hid.json',import.meta.url),'utf8'));
test('540 six-setting HID reports preserve native64/WebHID63 framing and all fields',()=>{
 let count=0;
 for(let flags=0;flags<4;flags++)for(const deadzoneCounts of [0,25,50])for(const holdMs of [0,128,255])for(const delayMs of [0,127,255])for(const gainMilli of [0,1,999,1000,2000]){
  const settings={reverse:!!(flags&1),digital:!!(flags&2),deadzoneCounts,holdMs,delayMs,gainMilli};
  const sequence=[0,1,0x80000000,0xffffffff][count%4];const wire=encode(settings,sequence),expected={settings,sequence};
  assert.equal(wire.length,64);assert.equal(wire[0],1);assert.deepEqual(decode(view(wire)),expected);
  const body=webBody(wire);assert.equal(body.length,63);assert.deepEqual(decode(view(body)),expected);
  const offset=Uint8Array.from([0xaa,...wire,0xbb]);assert.deepEqual(decode(new DataView(offset.buffer,1,64)),expected);count++;
 }
 assert.equal(count,540);
});
test('actual encoder matches MCU FIFO/snapshot parity vector',()=>{
 assert.deepEqual([...encode(fixture.settings,fixture.sequence)],fixture.body);
});
test('all512 corrupt bits are rejected before legacy normalization can hide CRC failure',()=>{
 const wire=Uint8Array.from(fixture.body);
 for(let bit=0;bit<512;bit++){const bad=wire.slice();bad[bit>>3]^=1<<(bit&7);assert.throws(()=>decode(view(bad)));}
 for(const n of [0,8,9,62,65])assert.throws(()=>decode(view(new Uint8Array(n))));
 assert.throws(()=>webBody(new Uint8Array(63)));
});
