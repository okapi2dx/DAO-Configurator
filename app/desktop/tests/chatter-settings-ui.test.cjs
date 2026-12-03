const assert = require('node:assert/strict');
const { chromium } = require('@playwright/test');

(async () => {
  const browser = await chromium.launch({headless:true, executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe'});
  const page = await browser.newPage();
  await page.addInitScript(() => {
    const values = [0,0,0,0,0,0,0];
    window.testWrites = [];
    const read = () => ({pulses:0,gain:10,gainMilli:1000,holdMs:15,debounceMs:[...values],persistent:true,sensorAB:0,reverse:false,digital:false});
    window.daoNative = {
      getVersion:async ()=>'1.00', readSS001Deadzone:async()=>read(),
      monitorSS001Phases:()=>()=>{}, monitorSS001Chatter:()=>()=>{},
      setSS001Timing:async(field,value)=>{window.testWrites.push([field,value]);values[field-2]=value;return read();}
    };
  });
  await page.goto('http://127.0.0.1:5173/', {waitUntil:'networkidle'});
  await page.getByRole('button',{name:/チャタリングテスト|Chatter Test/}).click();
  const input=page.locator('#chatter-press-0');
  await input.waitFor({state:'visible'});
  await input.fill('16');
  await page.waitForFunction(() => window.testWrites?.some(([f,v])=>f===2&&v===16));
  await page.waitForFunction(() => document.querySelector('#chatter-press-0')?.value==='16.0');
  assert.equal(await page.getByRole('button',{name:/解放時|On release/}).isDisabled(),true);
  assert.equal(await page.getByText(/各ボタンの設定値を押下時・解放時の両方|applies each button setting to both/).count(),1);
  console.log('PASS settings page saves and reads back 16 ms; shared edge setting shown');
  await browser.close();
})().catch(error=>{console.error(error);process.exitCode=1;});
