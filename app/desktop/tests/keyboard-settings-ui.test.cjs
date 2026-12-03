const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('@playwright/test');
(async () => {
  const browser = await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
  try {
    const page = await browser.newPage();
    const root = path.resolve(__dirname, '../../dao-config/build');
    await page.route('https://dao.test/**', async route => {
      const pathname = new URL(route.request().url()).pathname;
      const file = path.join(root, pathname === '/' ? 'index.html' : pathname);
      await route.fulfill({path:file});
    });
    await page.addInitScript(() => {
      const keyboard=[0,...Array.from({length:14},(_,i)=>4+i),79,80];
      window.delayWrites=[];let delayMs=0,holdMs=0;window.holdWrites=[];
      const read=()=>({delayMs,keyboard:[...keyboard],pulses:0,gain:10,gainMilli:1000,holdMs,atomicHold:true,extendedHold:true,maxDelayMs:100,debounceMs:Array(7).fill(0),
        releaseMs:Array(7).fill(0),persistent:true,sensorAB:0,reverse:false,digital:false});
      window.daoNative={getVersion:async()=>'1.00',readSS001Deadzone:async()=>read(),
        setSS001Timing:async(field,value)=>{window.holdWrites.push([field,value]);holdMs=value;return read();},
        monitorSS001Phases:()=>()=>{}, setSS001Keyboard:async(field,value)=>{if(field===17){delayMs=value;window.delayWrites.push(value);}else keyboard[field]=value;return read();}};
    });
    page.on('pageerror', error => console.error(error));
    await page.goto('https://dao.test/');
    await page.locator('.sidebar-nav button').first().click();
    const delay=page.locator('#tt-delay-ms');
    const hold=page.locator('#tt-hold');
    await hold.fill('500');
    await hold.press('Enter');
    await page.waitForFunction(()=>window.holdWrites.length>0);
    assert.deepEqual(await page.evaluate(()=>window.holdWrites),[[1,500]]);
    await delay.fill('100');
    await delay.press('Enter');
    await page.waitForFunction(()=>window.delayWrites.includes(100));
    await page.getByRole('button',{name:/Reconnect|再接続/}).click();
    assert.equal(await delay.inputValue(),'100');
    await page.locator('.mode-input [data-slot=select-trigger]').click({timeout:5000});
    await page.getByRole('option',{name:/Keyboard|キーボード/}).click();
    const nav=page.getByRole('button',{name:/Key Bindings|キー割り当て/i});
    await nav.click();
    const selects=page.locator('.bindings select');
    assert.equal(await selects.count(),11);
    const labels = await page.locator('.bindings label > span').allTextContents();
    assert.deepEqual(labels.slice(0, 9), ['B1','B2','B3','B4','B5','B6','B7','START','SELECT']);
    assert.match(labels[9], /↑$/);
    assert.match(labels[10], /↓$/);
    await selects.nth(10).selectOption('231');
    await page.getByRole('button',{name:/Reconnect|再接続/}).click();
    await page.waitForFunction(()=>document.querySelectorAll('.bindings select')[10]?.value==='231');
    console.log('PASS mode selection, 11 bindings, turntable key and reconnect readback (mock device)');
  } finally {await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
