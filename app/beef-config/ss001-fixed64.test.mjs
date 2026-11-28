import assert from 'node:assert/strict';
import {test} from 'node:test';
import {writeFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
const hook=registerHooks({resolve(s,c,next){return next(s==='./types/ss001-turntable-settings'?s+'.ts':s,c);}});
const {encodeFixed64,decodeFixed64,toNativeHidBuffer,fixed64Crc}=await import('./src/lib/ss001-settings/fixed64.ts');
hook.deregister();
const view=b=>new DataView(b.buffer,b.byteOffset,b.byteLength);
const vectors=[];
test('540 six-setting vectors roundtrip with offset views and native65 framing',()=>{
 for(let flags=0;flags<4;flags++)for(const deadzoneCounts of [0,25,50])for(const holdMs of [0,128,255])for(const delayMs of [0,127,255])for(const gainMilli of [0,1,999,1000,2000]){
  const settings={reverse:!!(flags&1),digital:!!(flags&2),deadzoneCounts,holdMs,delayMs,gainMilli};
  const sequence=[0,1,0x80000000,0xffffffff][vectors.length%4];
  const body=encodeFixed64(settings,sequence);vectors.push(body);
  assert.deepEqual(decodeFixed64(view(body)),{settings,sequence});
  const wire=toNativeHidBuffer(body);assert.equal(wire.length,65);assert.equal(wire[0],0);assert.deepEqual(wire.subarray(1),body);
  const offset=Uint8Array.from([0xaa,...body,0xbb]);assert.deepEqual(decodeFixed64(new DataView(offset.buffer,1,64)),{settings,sequence});
 }
 assert.equal(vectors.length,540);
 if(process.env.SS001_FIXED64_VECTORS)writeFileSync(process.env.SS001_FIXED64_VECTORS,Buffer.concat(vectors));
});
test('all512 single-bit corruptions and all truncated bodies rejected',()=>{
 const body=vectors.at(-1);
 for(let bit=0;bit<512;bit++){const bad=body.slice();bad[bit>>3]^=1<<(bit&7);assert.throws(()=>decodeFixed64(view(bad)));}
 for(let length=0;length<64;length++)assert.throws(()=>decodeFixed64(view(body.subarray(0,length))));
 assert.throws(()=>decodeFixed64(view(toNativeHidBuffer(body))));
});
test('recomputed CRC does not excuse bad schema, command, reserved bytes or settings',()=>{
 const mutations=[[0,0],[4,2],[5,2],[10,0],[11,2],[12,4],[13,51],[16,0xd1],[18,1],[61,1]];
 for(const [index,value] of mutations){
  const bad=vectors.at(-1).slice();bad[index]=value;new DataView(bad.buffer).setUint16(62,fixed64Crc(bad.subarray(0,62)),true);
  assert.throws(()=>decodeFixed64(view(bad)),`index${index}`);
  assert.throws(()=>toNativeHidBuffer(bad));
 }
});
test('canonical CRC and invalid host fields',()=>{
 assert.equal(fixed64Crc(new TextEncoder().encode('123456789')),0x29b1);
 for(const seq of [-1,0x100000000,0.5,NaN])assert.throws(()=>encodeFixed64({reverse:false,digital:false,deadzoneCounts:0,holdMs:0,delayMs:0,gainMilli:1000},seq));
 assert.throws(()=>encodeFixed64({reverse:false,digital:false,deadzoneCounts:51,holdMs:0,delayMs:0,gainMilli:1000},1));
});
