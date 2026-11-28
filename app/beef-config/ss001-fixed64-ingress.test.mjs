import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {registerHooks} from 'node:module';
const hook=registerHooks({resolve(s,c,next){return next(s==='./types/ss001-turntable-settings'?s+'.ts':s,c);}});
const {encodeFixed64,decodeFixed64,toNativeHidBuffer}=await import('./src/lib/ss001-settings/fixed64.ts');
hook.deregister();
const fixture=JSON.parse(readFileSync(new URL('./fixtures/ss001-fixed64-ingress.json',import.meta.url),'utf8'));
test('actual Configurator encoder matches64-byte FIFO ingress vector and independent sequence',()=>{
 const body=encodeFixed64(fixture.settings,fixture.sequence);
 assert.deepEqual([...body],fixture.body);
 assert.deepEqual(decodeFixed64(new DataView(body.buffer)),{settings:fixture.settings,sequence:fixture.sequence});
 const wire=toNativeHidBuffer(body);assert.equal(wire.length,65);assert.equal(wire[0],0);assert.deepEqual([...wire.subarray(1)],fixture.body);
});
