import assert from 'node:assert/strict';
import { test } from 'node:test';
import { registerHooks } from 'node:module';
const hook=registerHooks({resolve(specifier,context,next){return next(specifier==='./ss001-native-settings'?specifier+'.ts':specifier,context);}});
const { isSs001NativeDevice, readSs001NativeSettings, writeSs001NativeSettings, writeSs001TurntableMode }=await import('./src/lib/types/ss001-native-connection.ts');
hook.deregister();
const settings={iram86:1,iram5e:0,iram85:2,flags:3,iram97:1};
function device() {
  let data=Uint8Array.of(1,0x65,0,0,0,0,0);
  return {vendorId:0x1ccf,productId:0x8048,opened:true,
    collections:[{usagePage:0xff00,usage:1,featureReports:[{reportId:1,items:[{reportSize:8,reportCount:6}]}]}],
    writes:0,async sendFeatureReport(id,payload){assert.equal(id,1);assert.equal(payload.length,6);this.writes++;data=Uint8Array.of(id,...payload);},
    async receiveFeatureReport(id){assert.equal(id,1);return new DataView(data.buffer);}};
}
test('explicit save sends payload without ID and verifies numbered readback',async()=>{
 const d=device();assert(isSs001NativeDevice(d));await writeSs001NativeSettings(d,settings);assert.equal(d.writes,1);
});
test('stock, closed, wrong size and invalid settings never write',async()=>{
 for(const mutate of [d=>d.collections=[],d=>d.opened=false,d=>d.collections[0].featureReports[0].items[0].reportCount=7]){
  const d=device();mutate(d);await assert.rejects(writeSs001NativeSettings(d,settings));assert.equal(d.writes,0);
 }
 const d=device();await assert.rejects(writeSs001NativeSettings(d,{...settings,flags:8}));assert.equal(d.writes,0);
});
test('mismatched readback is an error',async()=>{
 const d=device();d.receiveFeatureReport=async()=>new DataView(Uint8Array.of(1,0x65,0,0,0,0,0).buffer);
 await assert.rejects(writeSs001NativeSettings(d,settings),/readback/);
});


test('turntable action preserves freshly read non-mode fields for all 384 settings and three modes', async()=>{
 let count=0;
 for(let a=0;a<3;a++)for(let b=0;b<2;b++)for(let c=0;c<4;c++)for(let flags=0;flags<8;flags++)for(let e=0;e<2;e++)for(let mode=0;mode<3;mode++){
  const d=device();
  const current={iram86:a,iram5e:b,iram85:c,flags,iram97:e};
  await writeSs001NativeSettings(d,current);d.writes=0;
  assert.deepEqual(await writeSs001TurntableMode(d,mode),{...current,iram86:mode});
  assert.deepEqual(await readSs001NativeSettings(d),{...current,iram86:mode});
  assert.equal(d.writes,1);count++;
 }
 assert.equal(count,1152);
});

test('invalid mode is rejected before any device access',async()=>{
 for(const mode of [-1,3,1.5,NaN,Infinity,'1',undefined]){
  const d=device();d.receiveFeatureReport=async()=>{assert.fail('unexpected read');};
  await assert.rejects(writeSs001TurntableMode(d,mode),/turntable mode/);assert.equal(d.writes,0);
 }
});

test('turntable read failure or disconnect between read and save never writes',async()=>{
 for(const fail of [true,false]){
  const d=device();d.receiveFeatureReport=async()=>{
   if(fail)throw new Error('read failed');
   d.opened=false;return new DataView(Uint8Array.of(1,0x65,0,0,0,0,0).buffer);
  };
  await assert.rejects(writeSs001TurntableMode(d,1));assert.equal(d.writes,0);
 }
});
