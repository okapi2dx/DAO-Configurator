import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { decodeSs001NativeSettings, encodeSs001NativeSettings } from './src/lib/types/ss001-native-settings.ts';

const vectors = JSON.parse(readFileSync(new URL('./fixtures/ss001-native-settings.json', import.meta.url), 'utf8'));
const view = bytes => new DataView(Uint8Array.from(bytes).buffer);

test('all 384 C backend vectors match the Configurator payload codec', () => {
  assert.equal(vectors.length, 384);
  assert.equal(new Set(vectors.map(v => JSON.stringify(v))).size, 384);
  for (const [index, wire] of vectors.entries()) {
    const decoded = decodeSs001NativeSettings(view(wire));
    // C generator order: RAM86, RAM5E, RAM85, flags, RAM97, inner last.
    assert.deepEqual(decoded, {
      iram86: Math.floor(index / 128), iram5e: Math.floor(index / 64) % 2,
      iram85: Math.floor(index / 16) % 4, flags: Math.floor(index / 2) % 8,
      iram97: index % 2
    });
    assert.deepEqual(Array.from(encodeSs001NativeSettings(decoded)), wire.slice(1));
    assert.deepEqual(decodeSs001NativeSettings(view(wire.slice(1))), decoded);
    const padded = Uint8Array.from([0xaa, ...wire, 0xbb]);
    assert.deepEqual(decodeSs001NativeSettings(new DataView(padded.buffer, 1, 7)), decoded);
  }
});

test('all byte mutations obey raw bounds, marker and report ID', () => {
  const base = [1, 0x65, 1, 1, 2, 3, 1];
  for (let field = 0; field < 7; field++) for (let value = 0; value < 256; value++) {
    const wire = [...base]; wire[field] = value;
    const valid = wire[0] === 1 && wire[1] === 0x65 && wire[2] < 3 && wire[3] < 2 && wire[4] < 4 && wire[5] < 8 && wire[6] < 2;
    if (valid) assert.deepEqual([1, ...encodeSs001NativeSettings(decodeSs001NativeSettings(view(wire)))], wire);
    else assert.throws(() => decodeSs001NativeSettings(view(wire)));
  }
});

test('reject malformed lengths, IDs and noninteger outbound values', () => {
  for (let n = 0; n < 20; n++) if (n !== 6 && n !== 7) assert.throws(() => decodeSs001NativeSettings(view(new Array(n).fill(0x65))));
  for (const id of [0, -1, 256, NaN, 1.5]) assert.throws(() => decodeSs001NativeSettings(view(vectors[0]), id));
  const good = decodeSs001NativeSettings(view(vectors[0]));
  for (const field of Object.keys(good)) for (const value of [-1, 256, NaN, Infinity, 0.5, undefined]) {
    assert.throws(() => encodeSs001NativeSettings({ ...good, [field]: value }));
  }
});
