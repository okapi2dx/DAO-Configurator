/* Headless UI test. All WebHID methods are stubs; never opens a controller. */
const fs=require('node:fs');const path=require('node:path');const http=require('node:http');
const assert=require('node:assert/strict');
const {chromium,expect}=require('@playwright/test');
const root=__dirname,assets=path.join(root,'../beef-config/build'),out=path.join(root,'work/ui-qa');
fs.mkdirSync(out,{recursive:true});
const server=http.createServer((req,res)=>{
 const file=path.resolve(assets,'.'+(new URL(req.url,'http://localhost').pathname==='/'?'/index.html':new URL(req.url,'http://localhost').pathname));
 if(!file.startsWith(assets+path.sep)){res.writeHead(403).end();return;}
 try{res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':'text/html');res.end(fs.readFileSync(file));}
 catch{res.writeHead(404).end();}
});
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1200,height:1000},acceptDownloads:true});
  page.setDefaultTimeout(5000);
  const errors=[];page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());
  await page.route('**/*',route=>route.request().url().startsWith('http://127.0.0.1:') || route.request().url().startsWith('blob:')?route.continue():route.abort());
  await page.addInitScript(()=>{
   window.__hidCalls=[];
   Object.defineProperty(navigator,'usb',{value:{getDevices:async()=>[],addEventListener(){},removeEventListener(){}}});
   Object.defineProperty(navigator,'hid',{value:{
    requestDevice:async()=>{window.__hidCalls.push('requestDevice');throw Error('USB forbidden in UI QA');},
    getDevices:async()=>{window.__hidCalls.push('getDevices');return [];},addEventListener(){},removeEventListener(){}
   }});
  });
  await page.goto(`http://127.0.0.1:${server.address().port}/`);
  await expect(page.getByRole('heading',{level:1})).toContainText('DAO Configurator');
  await expect(page.locator('.device-info-page')).toBeVisible();
  await expect(page.locator('.sidebar-nav .nav-title').filter({hasText:'DAO SS001'})).toHaveCount(0);
  await page.getByRole('button',{name:/入力設定/}).click();
  const unsupported=page.locator('button.sidebar-item[title="SS001では非対応"]');
  await expect(unsupported).toHaveCount(5);
  for(const button of await unsupported.all()){
    await expect(button).toBeDisabled(); assert.ok(Number(await button.evaluate(e=>getComputedStyle(e).opacity))<0.7);
  }
  await expect(page.locator('.settings-card.input-card')).toBeVisible();
  await expect(page.getByRole('heading',{name:'ターンテーブル',exact:true})).toBeVisible();
  await expect(page.getByRole('heading',{name:'SS001 ターンテーブル設定'})).toHaveCount(0);
  await expect(page.getByRole('button',{name:/専用設定に接続/})).toHaveCount(0);
  await expect(page.locator('.mode-settings button').first()).toBeDisabled();
  await expect(page.locator('.mode-input button')).toBeDisabled();
  await expect(page.getByRole('status').filter({hasText:'PC内のプレビュー'})).toBeVisible();
  await page.getByRole('switch',{name:'回転方向を反転',exact:true}).click();
  await page.getByRole('switch',{name:'ターンテーブル入力：アナログ',exact:true}).click();
  await expect(page.getByRole('switch',{name:'ターンテーブル入力：デジタル',exact:true})).toHaveAttribute('aria-checked','true');
  for(const [id,value] of [['tt-deadzone','50'],['tt-sustain-ms','255'],['tt-delay-ms','254'],['tt-ratio','1.999']]){
    await page.locator('#'+id).fill(value);await expect(page.locator('#'+id)).toHaveValue(value);
  }
  await page.getByRole('button',{name:'接続',exact:true}).click();
  await expect(page.getByRole('status').filter({hasText:'設定通信は無効'})).toBeVisible();
  await expect(page.locator('#tt-ratio')).toHaveValue('1.999');
  await page.locator('.input-card').evaluate(e=>e.scrollIntoView({block:'start'}));
  await page.screenshot({path:path.join(out,'beef-ss001-native-desktop.png'),fullPage:true});
  await page.setViewportSize({width:720,height:900});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
  await page.screenshot({path:path.join(out,'beef-ss001-native-720.png'),fullPage:true});
  await page.getByLabel('コントローラー',{exact:true}).selectOption('beef');
  await expect(page.locator('button.sidebar-item[title="SS001では非対応"]')).toHaveCount(0);
  assert.ok((await page.evaluate(()=>window.__hidCalls)).every(call=>call==='getDevices')); assert.deepEqual(errors,[]);
  fs.writeFileSync(path.join(out,'NATIVE_RESULT.json'),JSON.stringify({status:'PASS',nativeConfigScreen:true,noSs001Tab:true,noSeparateSettingsScreen:true,sixFields:true,unsupportedMenus:5,fixedModesDisabled:true,physicalUsbCommands:0,viewports:[1200,720],consoleErrors:errors},null,2));
  console.log('PASS original ConfigScreen: no SS001 tab, original six controls, unsupported menus greyed, USB commands0');
 }finally{await browser.close();server.close();}
})().catch(error=>{server.close();console.error(error);process.exitCode=1;});
