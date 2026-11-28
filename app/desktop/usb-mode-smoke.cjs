// Automated UI test: all HID access is replaced with a fake board.
const { _electron: electron } = require('@playwright/test');
const assert = require('node:assert/strict');
const path = require('node:path');
(async () => {
  const app = await electron.launch({ ...(process.env.BEEF_TEST_EXE ? {executablePath: process.env.BEEF_TEST_EXE, args: []} : {args: [__dirname]}), env: { ...process.env,
    BEEF_TEST_USER_DATA: path.resolve(__dirname, '../../../../p23-ui-test-profile') } });
  try {
    await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().forEach(w => w.hide()));
    const page = await app.firstWindow(); page.setDefaultTimeout(10000);
    const errors = []; page.on('pageerror', e => errors.push(String(e)));
    const section = page.locator('section[aria-label="USBモード切替"]');
    await section.waitFor();
    await page.evaluate(() => {
      window.modeWrites = []; window.modeValue = 0; window.savedValue = 0; window.badModeReply = false;
      const device = { vendorId: 0x1ccf, productId: 0x8048, opened: false,
        collections: [{ usagePage: 0xffeb, usage: 2, featureReports: [{ reportId: 0, items: [{ reportSize: 8, reportCount: 16 }] }] }],
        async open() { this.opened = true; }, async close() { this.opened = false; },
        async receiveFeatureReport(id) {
          if (id !== 0) throw Error('Wrong feature');
          const bytes = new Uint8Array(16); bytes.set([66,69,69,70,85,83,66,49]); bytes[8] = 1;
          bytes[9] = window.modeValue; bytes[10] = window.savedValue; bytes[11] = 255;
          if (window.badModeReply) bytes[0] = 0;
          bytes[15] = bytes.slice(0, 15).reduce((n, v) => (n + v) & 255, 0); return new DataView(bytes.buffer);
        },
        async sendFeatureReport(id, data) {
          if (id !== 0) throw Error('Wrong write');
          const bytes = new Uint8Array(data); window.modeWrites.push([...bytes]); window.modeValue = window.savedValue = bytes[9];
        } };
      Object.defineProperty(navigator.hid, 'requestDevice', { configurable: true, value: async ({ filters }) => {
        if (!filters.every(f => f.usagePage === 0xffeb && f.usage === 2)) throw Error('Wrong interface');
        return [device];
      } });
    });
    const choose = section.getByRole('button', { name: '切替用の基板を選ぶ', exact: true });
    await choose.click(); await section.getByText('現在: Beefboard / 起動設定: Beefboard').waitFor();
    await section.locator('select').selectOption('1'); await section.getByRole('button', { name: 'モードを適用', exact: true }).click();
    await section.getByText(/切替要求を送信しました/).waitFor();
    await choose.click(); await section.getByText('現在: DXOLLER / 起動設定: DXOLLER').waitFor();
    await page.screenshot({ path: path.resolve(__dirname, '../../../../outputs/Beefconfig-P23-mode-switch.png') });
    await page.evaluate(() => { window.savedValue = 0; });
    await choose.click(); await section.getByText('現在: DXOLLER / 起動設定: Beefboard').waitFor();
    await section.getByRole('button', { name: 'モードを適用', exact: true }).click();
    await section.getByText('起動モードを保存しました。', { exact: true }).waitFor();
    await section.locator('select').selectOption('0'); await section.getByRole('button', { name: 'モードを適用', exact: true }).click();
    await section.getByText(/切替要求を送信しました/).waitFor();
    await choose.click(); await section.getByText('現在: Beefboard / 起動設定: Beefboard').waitFor();
    assert.deepEqual(await page.evaluate(() => window.modeWrites.map(b => b[9])), [1, 1, 0]);
    await page.evaluate(() => { window.badModeReply = true; });
    await choose.click(); await section.getByText(/対応したBeefboardではありません/).waitFor();
    assert.equal(await section.getByRole('button', { name: 'モードを適用', exact: true }).count(), 0);
    assert.deepEqual(errors, []);
    console.log('PASS Electron UI: both personalities, selected mode persistence, safe identity rejection; all HID mocked');
  } finally { await app.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
