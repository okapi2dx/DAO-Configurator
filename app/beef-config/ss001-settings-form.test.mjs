import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { test } from 'node:test';

const hook = registerHooks({
  resolve(specifier, context, nextResolve) {
    return nextResolve(
      specifier.endsWith('/ss001-turntable-settings')
        ? `${specifier}.ts`
        : specifier,
      context
    );
  }
});
const { settingsFromForm } = await import('./src/lib/ss001-settings/settings-form.ts');
const {
  encodeSs001TurntableSettings,
  decodeSs001TurntableSettings
} = await import('./src/lib/ss001-settings/types/ss001-turntable-settings.ts');
hook.deregister();

test('PC form normalization round-trips every supported milli-gain value', () => {
  for (let gainMilli = 0; gainMilli <= 2000; gainMilli += 1) {
    const settings = settingsFromForm({
      reverse: true,
      digital: false,
      deadzone: 50,
      hold: 255,
      delay: 0,
      gain: gainMilli / 1000
    });
    const report = encodeSs001TurntableSettings(settings);
    assert.deepEqual(
      decodeSs001TurntableSettings(new DataView(report.buffer)),
      settings
    );
  }
});

test('PC form normalization rejects out-of-range and fractional values', () => {
  const base = {
    reverse: false,
    digital: false,
    deadzone: 0,
    hold: 0,
    delay: 0,
    gain: 1
  };
  for (const [field, value] of [
    ['deadzone', 51],
    ['deadzone', 1.5],
    ['hold', 256],
    ['delay', -1],
    ['gain', 2.001],
    ['gain', 0.0005]
  ]) {
    assert.throws(() => settingsFromForm({ ...base, [field]: value }));
  }
});
