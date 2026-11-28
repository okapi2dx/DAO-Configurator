/* Headless DAO Configurator UI test. Native settings and USB APIs are mocked. */
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const assert = require('node:assert/strict');
const { chromium, expect } = require('@playwright/test');

const root = __dirname;
const assets = path.resolve(root, '../beef-config/build');
const output = path.join(root, 'work/ui-qa');
fs.mkdirSync(output, { recursive: true });

const server = http.createServer((request, response) => {
  const pathname = new URL(request.url, 'http://localhost').pathname;
  const file = path.resolve(assets, `.${pathname === '/' ? '/index.html' : pathname}`);
  if (!file.startsWith(`${assets}${path.sep}`)) {
    response.writeHead(403).end();
    return;
  }

  try {
    response.setHeader('Content-Type', file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html');
    response.end(fs.readFileSync(file));
  } catch {
    response.writeHead(404).end();
  }
});

async function run() {
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const browser = await chromium.launch({ channel: 'chrome', headless: true });

  try {
    const page = await browser.newPage({ viewport: { width: 1200, height: 1000 }, acceptDownloads: true });
    page.setDefaultTimeout(7000);
    const errors = [];
    page.on('pageerror', error => errors.push(String(error)));
    page.on('dialog', dialog => dialog.accept());
    await page.route('**/*', route => {
      const url = route.request().url();
      return url.startsWith('http://127.0.0.1:') || url.startsWith('blob:') ? route.continue() : route.abort();
    });

    await page.addInitScript(() => {
      const state = window.daoMock = {
        readCalls: 0,
        usbCalls: [],
        values: {
          pulses: 12,
          gain: 10,
          gainMilli: 1001,
          holdMs: 9,
          debounceMs: [1, 2, 3, 4, 5, 6, 7],
          persistent: true,
          sensorAB: null,
          reverse: false,
          digital: false
        }
      };
      const readback = () => ({ ...state.values, debounceMs: [...state.values.debounceMs] });
      window.beefNative = {
        getVersion: async () => '1.0.1',
        readSS001Deadzone: async () => { state.readCalls += 1; return readback(); },
        setSS001Deadzone: async pulses => { state.values.pulses = pulses; return readback(); },
        setSS001Gain: async gain => { state.values.gain = gain; return readback(); },
        setSS001Reverse: async reverse => { state.values.reverse = reverse; return readback(); },
        setSS001Digital: async digital => { state.values.digital = digital; return readback(); },
        setSS001Timing: async (field, value) => {
          if (field === 0) state.values.gainMilli = value;
          else if (field === 1) state.values.holdMs = value;
          else state.values.debounceMs[field - 2] = value;
          return readback();
        }
      };
      Object.defineProperty(navigator, 'usb', {
        value: {
          getDevices: async () => { state.usbCalls.push('usb.getDevices'); return []; },
          addEventListener() {},
          removeEventListener() {}
        }
      });
      Object.defineProperty(navigator, 'hid', {
        value: {
          requestDevice: async () => { state.usbCalls.push('hid.requestDevice'); throw Error('Physical USB is disabled in UI QA'); },
          getDevices: async () => { state.usbCalls.push('hid.getDevices'); return []; },
          addEventListener() {},
          removeEventListener() {}
        }
      });
      Object.defineProperty(navigator, 'getGamepads', {
        value: () => state.pad ? [state.pad] : []
      });
    });

    await page.goto(`http://127.0.0.1:${server.address().port}/`);
    await expect(page.getByRole('heading', { level: 1 })).toContainText('Beef Board Configurator');
    await expect(page.locator('.device-info-page')).toBeVisible();
    await expect(page.getByRole('button', { name: /RGB LED設定/ })).toHaveCount(0);
    await expect(page.getByRole('tab', { name: /RGB/ })).toHaveCount(0);

    const unsupportedMenus = page.locator('button.sidebar-item[title="SS001では非対応"]');
    await expect(unsupportedMenus).toHaveCount(3);
    for (const button of await unsupportedMenus.all()) {
      await expect(button).toBeDisabled();
      assert.ok(Number(await button.evaluate(element => getComputedStyle(element).opacity)) < 0.7);
    }

    await page.getByRole('button', { name: /入力設定/ }).click();
    await expect(page.locator('.input-card .mode-field:not(.mode-input)').getByText('IIDX Entry Model', { exact: true })).toBeVisible();
    await expect(page.locator('.mode-field:not(.mode-input) [data-slot="select-trigger"]')).toHaveCount(0);
    await expect(page.locator('.mode-input button')).toBeDisabled();
    assert.equal(await page.evaluate(() => typeof window.beefNative.setSS001Mode), 'undefined');
    await expect(page.locator('#tt-ratio')).toHaveValue('1.001');
    await expect(page.locator('#tt-deadzone')).toHaveValue('12');
    await expect(page.locator('#tt-sustain-ms')).toHaveValue('9');

    await page.locator('#tt-deadzone').fill('50');
    await page.locator('#tt-sustain-ms').fill('255');
    await page.locator('#tt-ratio').fill('1.999');
    await page.getByRole('switch', { name: '回転方向を反転', exact: true }).click();
    await page.getByRole('switch', { name: /ターンテーブル入力：アナログ/ }).click();
    await expect.poll(() => page.evaluate(() => ({ ...window.daoMock.values }))).toMatchObject({
      pulses: 50,
      holdMs: 255,
      gainMilli: 1999,
      reverse: true,
      digital: true
    });

    await page.evaluate(() => {
      window.daoMock.pad = { id: 'PS3Controller (Vendor: 1ccf Product: 1018)', connected: true, axes: [-1] };
    });
    await expect(page.getByTestId('turntable-value')).toHaveText('0 / 255');
    await page.evaluate(() => { window.daoMock.pad.axes[0] = 1; });
    await expect(page.getByTestId('turntable-value')).toHaveText('255 / 255');

    await page.setViewportSize({ width: 980, height: 750 });
    const scrollMetrics = await page.locator('.app-content').evaluate(element => {
      const inputCard = element.querySelector('.input-card');
      const documentElement = document.documentElement;
      return {
        clientHeight: element.clientHeight,
        scrollHeight: element.scrollHeight,
        verticalOverflow: element.scrollHeight - element.clientHeight,
        scrollWidth: element.scrollWidth,
        clientWidth: element.clientWidth,
        horizontalOverflow: element.scrollWidth - element.clientWidth,
        inputCardHeight: Math.round(inputCard?.getBoundingClientRect().height ?? 0),
        viewportHeight: window.innerHeight,
        documentHeight: documentElement.scrollHeight
      };
    });
    console.log('SETTINGS_SCROLL_980x750', JSON.stringify(scrollMetrics));
    assert.equal(scrollMetrics.verticalOverflow, 0);
    assert.equal(scrollMetrics.horizontalOverflow, 0);
    await expect(page.getByRole('option')).toHaveCount(0);
    await page.screenshot({ path: path.join(output, 'dao-configurator-settings-980x750.png'), fullPage: true });

    await page.setViewportSize({ width: 720, height: 900 });
    const narrowMetrics = await page.evaluate(() => ({
      viewportWidth: window.innerWidth,
      documentWidth: document.documentElement.scrollWidth,
      floatingPortal: (() => {
        const element = document.querySelector('#bits-1');
        if (!element) return null;
        const style = getComputedStyle(element);
        return {
          tag: element.tagName,
          display: style.display,
          visibility: style.visibility,
          position: style.position,
          left: style.left,
          right: style.right,
          text: element.textContent?.trim().slice(0, 100)
        };
      })(),
      offenders: [...document.querySelectorAll('body *')]
        .map(element => ({
          tag: element.tagName,
          className: typeof element.className === 'string' ? element.className : '',
          id: element.id,
          left: Math.round(element.getBoundingClientRect().left),
          right: Math.round(element.getBoundingClientRect().right),
          width: Math.round(element.getBoundingClientRect().width),
          scrollWidth: element.scrollWidth,
          clientWidth: element.clientWidth
        }))
        .filter(element => element.right > window.innerWidth + 1 || element.left < -1 || element.scrollWidth > element.clientWidth + 1)
        .slice(0, 20)
    }));
    console.log('NARROW_LAYOUT_720x900', JSON.stringify(narrowMetrics));
    const horizontalOverflow = narrowMetrics.documentWidth > narrowMetrics.viewportWidth + 1;
    assert.equal(horizontalOverflow, false);
    await page.screenshot({ path: path.join(output, 'dao-configurator-settings-720x900.png'), fullPage: true });

    await page.setViewportSize({ width: 704, height: 711 });
    const [modelField, inputModeField] = await page.locator('.input-card .mode-field').evaluateAll(
      elements => elements.map(element => ({ x: element.offsetLeft, y: element.offsetTop }))
    );
    assert.equal(modelField.y, inputModeField.y);
    assert.ok(modelField.x < inputModeField.x);
    assert.ok(await page.locator('#tt-deadzone').evaluate(
      input => input.labels[0].getBoundingClientRect().bottom <= input.getBoundingClientRect().top
    ));
    for (const width of [964, 704]) {
      await page.setViewportSize({ width, height: 711 });
      for (const name of [/^入力設定/, /^チャタリングテスト/, /^ファームウェア/, 'ボード情報を表示']) {
        await page.getByRole('button', { name }).click();
        for (const selector of ['.app-content', '.app-sidebar']) {
          const overflow = await page.locator(selector).evaluate(element => element.scrollHeight - element.clientHeight);
          assert.equal(overflow, 0, `${name} ${selector} should fit at ${width}x711`);
        }
      }
    }

    const usbCalls = await page.evaluate(() => window.daoMock.usbCalls);
    assert.equal(usbCalls.includes('hid.requestDevice'), false, 'the UI test must not request physical USB access');
    assert.deepEqual(errors, [], 'the page must not emit runtime errors');

    const result = {
      status: 'PASS',
      appName: 'Beef Board Configurator',
      startupView: 'device information',
      rgbNavigationRemoved: true,
      unsupportedMenusDisabled: 3,
      settingsReadAndWrite: true,
      controllerModel: 'IIDX Entry Model',
      controllerModeSwitchRemoved: true,
      physicalUsbRequests: usbCalls.filter(call => call === 'hid.requestDevice').length,
      hidEnumerationCalls: usbCalls.filter(call => call === 'hid.getDevices').length,
      settingsScroll980x750: scrollMetrics,
      horizontalOverflow720x900: horizontalOverflow,
      pageErrors: errors
    };
    fs.writeFileSync(path.join(output, 'INTEGRATED_RESULT.json'), JSON.stringify(result, null, 2));
    console.log('PASS DAO Configurator integrated UI, fixed IIDX Entry Model, settings read/write, RGB navigation removed, mocked native/USB APIs');
  } finally {
    await browser.close();
    server.close();
  }
}

run().catch(error => {
  server.close();
  console.error(error);
  process.exitCode = 1;
});
