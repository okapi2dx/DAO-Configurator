import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { registerHooks } from 'node:module';
import { encodeSs001TurntableSettings as encode, decodeSs001TurntableSettings as decode } from './src/lib/ss001-settings/types/ss001-turntable-settings.ts';
const hook=registerHooks({resolve(s,c,next){return next(s.startsWith('.')&&!/\.[a-z0-9]+$/i.test(s)?s+'.ts':s,c);}});
const {isSs001TurntableDevice, readSs001TurntableSettings, writeSs001TurntableSettings}=await import('./src/lib/types/ss001-turntable-connection.ts');
hook.deregister();
const vectors=JSON.parse(readFileSync(new URL('./fixtures/ss001-turntable-settings.json',import.meta.url),'utf8'));
const view=x=>new DataView(Uint8Array.from(x).buffer);
const settings={reverse:true,digital:true,deadzoneCounts:50,holdMs:255,delayMs:254,gainMilli:2000};
test('540 actual C full-Feature GET replies match all six Configurator fields',()=>{
 assert.equal(vectors.length,540);
 for(const wire of vectors){
  const expected={reverse:!!(wire[3]&1),digital:!!(wire[3]&2),deadzoneCounts:wire[4],holdMs:wire[5],delayMs:wire[6],gainMilli:wire[7]+256*wire[8]};
  assert.deepEqual(decode(view(wire)),expected);assert.deepEqual([...encode(expected)],wire.slice(1));
  assert.deepEqual(decode(view(wire.slice(1))),expected);
  const padded=Uint8Array.from([0xaa,...wire,0xbb]);assert.deepEqual(decode(new DataView(padded.buffer,1,9)),expected);
 }
});
test('all 2304 byte mutations validate IDs, schema, flags, units and bounds',()=>{
 const base=[1,...encode(settings)];
 for(let k=0;k<9;k++)for(let value=0;value<256;value++){
  const wire=[...base];wire[k]=value;
  const valid=wire[0]===1 && wire[1]===0x74 && wire[2]===1 && wire[3]<4 && wire[4]<=50 && wire[7]+256*wire[8]<=2000;
  if(valid)assert.deepEqual([...encode(decode(view(wire)))],wire.slice(1));else assert.throws(()=>decode(view(wire)));
 }
 for(let n=0;n<20;n++)if(n!==8 && n!==9)assert.throws(()=>decode(view(new Array(n).fill(0))));
});
test('invalid outgoing fields fail before write',async()=>{
 for(const [key,value] of [['reverse',1],['digital',0],['deadzoneCounts',51],['deadzoneCounts',1.5],['holdMs',256],['delayMs',-1],['gainMilli',2001],['gainMilli',NaN],['gainMilli',1.5]]){
  const d=device();await assert.rejects(writeSs001TurntableSettings(d,{...settings,[key]:value}));assert.equal(d.writes,0);
 }
});
function device(){let data=Uint8Array.of(1,...encode(settings));return {
 vendorId:0x1ccf,productId:0x8048,opened:true,writes:0,
 collections:[{usagePage:0xff00,usage:1,featureReports:[{reportId:1,items:[{reportSize:8,reportCount:8}]}]}],
 async receiveFeatureReport(id){assert.equal(id,1);return new DataView(data.buffer);},
 async sendFeatureReport(id,payload){assert.equal(id,1);assert.equal(payload.length,8);this.writes++;data=Uint8Array.of(id,...payload);}
};}
test('explicit full-settings write sends eight payload bytes and checks readback',async()=>{
 const d=device();assert(isSs001TurntableDevice(d));assert.deepEqual(await readSs001TurntableSettings(d),settings);
 const changed={...settings,reverse:false,digital:false,deadzoneCounts:0,holdMs:0,delayMs:255,gainMilli:1};
 await writeSs001TurntableSettings(d,changed);assert.deepEqual(await readSs001TurntableSettings(d),changed);assert.equal(d.writes,1);
});
test('stock and native-only profiles, closed and wrong identity never write',async()=>{
 for(const mutate of [d=>d.collections=[],d=>d.opened=false,d=>d.vendorId=0,d=>d.productId=0,d=>d.collections[0].featureReports[0].items[0].reportCount=6]){
  const d=device();mutate(d);assert(!d.opened || !isSs001TurntableDevice(d));
  await assert.rejects(writeSs001TurntableSettings(d,settings));assert.equal(d.writes,0);
 }
});
test('failed send, mismatched readback and read-time disconnect propagate errors',async()=>{
 const a=device();a.sendFeatureReport=async()=>{throw new Error('send failed');};await assert.rejects(writeSs001TurntableSettings(a,settings),/send failed/);
 const b=device();b.receiveFeatureReport=async()=>view([1,0x74,1,0,0,0,0,0xe8,3]);await assert.rejects(writeSs001TurntableSettings(b,settings));
 const c=device();c.sendFeatureReport=async function(){this.opened=false;this.writes++;};await assert.rejects(writeSs001TurntableSettings(c,settings));assert.equal(c.writes,1);
});
test('every one of six settings must survive readback independently',async()=>{
 const alternatives=[
  {reverse:false}, {digital:false}, {deadzoneCounts:49},
  {holdMs:254}, {delayMs:253}, {gainMilli:1999}
 ];
 for(const delta of alternatives){
  const d=device();
  d.sendFeatureReport=async function(id,payload){
   assert.equal(id,1);assert.equal(payload.length,8);this.writes++;
  };
  d.receiveFeatureReport=async()=>view([1,...encode({...settings,...delta})]);
  await assert.rejects(writeSs001TurntableSettings(d,settings),/読戻しが一致しません/);
  assert.equal(d.writes,1);
 }
});
test('concurrent save is rejected until readback completes, then released',async()=>{
 const d=device();let release;let readStarted;
 const gate=new Promise(resolve=>{release=resolve;});
 const entered=new Promise(resolve=>{readStarted=resolve;});
 const read=d.receiveFeatureReport;
 d.receiveFeatureReport=async function(id){readStarted();await gate;return read.call(this,id);};
 const first=writeSs001TurntableSettings(d,settings);
 await entered;
 await assert.rejects(writeSs001TurntableSettings(d,{...settings,holdMs:1}),/書込み処理中/);
 assert.equal(d.writes,1);
 release();await first;
 await writeSs001TurntableSettings(d,{...settings,holdMs:1});
 assert.equal(d.writes,2);
});
test('failed save unlocks subsequent writes',async()=>{
 const d=device();const send=d.sendFeatureReport;
 d.sendFeatureReport=async()=>{throw new Error('mock write failure');};
 await assert.rejects(writeSs001TurntableSettings(d,settings),/mock write failure/);
 d.sendFeatureReport=send;
 await writeSs001TurntableSettings(d,settings);
 assert.equal(d.writes,1);
});
test('disconnect while pending readback cannot confirm a save',async()=>{
 const d=device();const receive=d.receiveFeatureReport;
 d.receiveFeatureReport=async function(id){
  const response=await receive.call(this,id);
  this.opened=false;
  return response;
 };
 await assert.rejects(writeSs001TurntableSettings(d,settings),/専用ファームへ接続/);
 assert.equal(d.writes,1);
 d.opened=true;d.receiveFeatureReport=receive;
 await writeSs001TurntableSettings(d,settings);
 assert.equal(d.writes,2);
});
test('disconnect during direct read cannot return stale settings',async()=>{
 const d=device();const receive=d.receiveFeatureReport;
 d.receiveFeatureReport=async function(id){
  const result=await receive.call(this,id);
  this.opened=false;
  return result;
 };
 await assert.rejects(readSs001TurntableSettings(d),/専用ファームへ接続/);
 assert.equal(d.writes,0);
});
