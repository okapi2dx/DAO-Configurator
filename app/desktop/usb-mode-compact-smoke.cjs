const { _electron: electron } = require('@playwright/test');
const assert = require('node:assert/strict');
const path = require('node:path');
(async () => {
 const app=await (process.env.BEEF_TEST_PORTABLE ? require('./portable-test-launch.cjs').launchPortable(process.env.BEEF_TEST_PORTABLE,{...process.env,BEEF_TEST_NO_USB:'1',BEEF_TEST_USER_DATA:path.resolve(__dirname,'../../../../work/p23-portable-ui-profile')}) : electron.launch({...(process.env.BEEF_TEST_EXE?{executablePath:process.env.BEEF_TEST_EXE,args:[]}:{args:[__dirname]}),env:{...process.env,BEEF_TEST_NO_USB:'1',BEEF_TEST_USER_DATA:path.resolve(__dirname,'../../../../work/p23-ui-v2-profile')}}));
 try {
  await app.evaluate(({BrowserWindow})=>BrowserWindow.getAllWindows().forEach(w=>w.hide()));
  const page=await app.firstWindow();await page.waitForLoadState('load');await page.locator('.app-sidebar').waitFor();page.setDefaultTimeout(15000);const errors=[];page.on('pageerror',e=>errors.push(String(e)));
  await page.addInitScript(({rp})=>{
   window.modeWrites=[];window.modeValue=1;window.savedValue=1;window.absent=false;window.modeGrants=[];let generation=0;let connected=true;
   const grants=new Set();let primaryGranted=false;
   const control=()=>{const own=generation;return {vendorId:window.modeValue?0x1ccf:0xfeed,productId:window.modeValue?0x8048:rp?3:0,productName:!window.modeValue&&rp?'BEEF BOARD RP2354B':'BEEF BOARD',opened:false,
    collections:[{usagePage:0xffeb,usage:2,featureReports:[{reportId:0,items:[{reportSize:8,reportCount:16}]}]}],
    async open(){this.opened=true;},async close(){this.opened=false;},
    async receiveFeatureReport(id){if(!connected||window.absent||own!==generation)throw Error('Disconnected');if(id!==0)throw Error('wrong report');const b=new Uint8Array(16);b.set([66,69,69,70,85,83,66,49]);b[8]=1;b[9]=window.modeValue;b[10]=window.savedValue;b[11]=255;b[15]=b.slice(0,15).reduce((n,v)=>(n+v)&255,0);return new DataView(b.buffer);},
    async sendFeatureReport(id,data){if(id!==0)throw Error('wrong write');const b=new Uint8Array(data);window.modeWrites.push([...b]);const target=b[9];window.savedValue=target;
     if(target!==window.modeValue){connected=false;setTimeout(()=>{window.modeValue=target;generation++;modeDevice=control();connected=true;},350);}
    }};};
   let modeDevice=control();
   const packet=new Uint8Array(1025);packet[0]=1;packet[1]=20;packet[5]=1;packet[31]=4;packet[81]=16;
   const primary={vendorId:0xfeed,productId:rp?3:0,productName:rp?'BEEF BOARD RP2354B':'BEEF BOARD',opened:false,collections:[{usagePage:0xffeb,usage:1}],
    async open(){this.opened=true;},async close(){this.opened=false;},
    async receiveFeatureReport(id){if(id===6)throw Error('legacy board info');return id===3?new DataView(new Uint8Array([3,0x78,0x56,0x34,0x12]).buffer):new DataView(packet.buffer);},async sendFeatureReport(){}};
   Object.setPrototypeOf(primary, class MockHidDevice {}.prototype);
   Object.defineProperty(navigator.hid,'getDevices',{configurable:true,value:async()=>!connected||window.absent?[]:[...(grants.has(window.modeValue)?[modeDevice]:[]),...(window.modeValue===0&&primaryGranted?[primary]:[])]});
   Object.defineProperty(navigator.hid,'requestDevice',{configurable:true,value:async({filters})=>{
    if(!connected||window.absent)return[];
    if(filters.every(f=>f.usage===2)){grants.add(window.modeValue);window.modeGrants.push(window.modeValue);return[modeDevice];}
    primaryGranted=true;return[primary];
   }});
  },{rp:process.env.BEEF_TEST_RP==='1'});
  await page.reload();
  await page.addStyleTag({content:"*,*::before,*::after{animation:none!important;transition:none!important;}"});
  const row=page.locator('.device-info-grid [aria-label="USBモード"]');await row.getByText('DXOLLER',{exact:true}).waitFor();
  await page.getByRole('heading',{name:'接続中の基板',exact:true}).waitFor();
  assert.equal(await page.locator('.app-sidebar .mode-trigger').count(),0);
  assert.equal(await page.locator('.device-info-grid > *').count(),8);
  assert.equal(await page.getByText('ハードウェア改訂',{exact:true}).count(),0);
  const cards=page.locator('.device-info-grid > *');
  assert.ok((await cards.nth(0).innerText()).includes('USBモード'));assert.ok((await cards.nth(1).innerText()).includes('ファームウェア'));
  const positions=await cards.evaluateAll(nodes=>nodes.map(n=>{const r=n.getBoundingClientRect();return {top:r.top,left:r.left};}));
  assert.equal(new Set(positions.map(r=>Math.round(r.top))).size,4);assert.equal(positions[0].top,positions[1].top);assert.ok(positions[0].left<positions[1].left);
  assert.equal(await page.getByRole('button',{name:/基板を選/}).count(),0);
  const helpCard=page.locator('.device-info-grid [aria-label="ボタンコンボ"]');
  await helpCard.getByRole('button',{name:'ヘルプを表示',exact:true}).click();
  const dxHelp=page.getByRole('alertdialog',{name:'DXOLLERのボタンコンボ',exact:true});await dxHelp.waitFor();
  assert.ok((await dxHelp.innerText()).includes('初期割り当てはボタン9〜12'));assert.ok(!(await dxHelp.innerText()).includes('物理ボタン8〜11'));
  assert.ok((await dxHelp.innerText()).includes('Fn1'));assert.equal(await dxHelp.getByText('感度倍率を0.100増やす（上限2.000）',{exact:true}).count(),0);
  await page.screenshot({path:path.resolve(__dirname,'../../../../outputs/Beefconfig-combo-help-dx.png')});
  await dxHelp.getByRole('button',{name:'閉じる',exact:true}).evaluate(el=>el.click());await dxHelp.waitFor({state:'hidden'});
  assert.deepEqual(await page.evaluate(()=>window.modeWrites),[]);
  await page.screenshot({path:path.resolve(__dirname,'../../../../outputs/'+(process.env.BEEF_TEST_RP?'Beefconfig-RP2354B-R1-':'Beefconfig-P23-device-info-')+'main.png')});
  await row.getByRole('button',{name:'切替',exact:true}).click();
  const modal=page.getByRole('alertdialog',{name:'USBモード切替',exact:true});await modal.waitFor();
  assert.equal(await modal.locator('option[value="0"]').textContent(),'Beefboard');
  assert.ok((await modal.innerText()).includes('DXOLLERモードの設定は、DXOLLER Optionsから行ってください。'));
  assert.equal(await modal.getByText(/通常|選び直す/).count(),0);
  await page.screenshot({path:path.resolve(__dirname,'../../../../outputs/'+(process.env.BEEF_TEST_RP?'Beefconfig-RP2354B-R1-':'Beefconfig-P23-device-info-')+'dialog.png')});
  await modal.getByRole('button',{name:'キャンセル',exact:true}).evaluate(el=>el.click());await modal.waitFor({state:'hidden'});assert.deepEqual(await page.evaluate(()=>window.modeWrites),[]);
  await row.getByRole('button',{name:'切替',exact:true}).click();await modal.locator('select').selectOption('0');await modal.getByRole('button',{name:'切り替える',exact:true}).evaluate(el=>el.click());
  await modal.waitFor({state:'hidden'});await row.getByText('Beefboard',{exact:true}).waitFor();
  await helpCard.getByRole('button',{name:'ヘルプを表示',exact:true}).click();
  const beefHelp=page.getByRole('alertdialog',{name:'Beefboardのボタンコンボ',exact:true});await beefHelp.waitFor();
  if(process.env.BEEF_TEST_RP==='1'){assert.ok((await beefHelp.innerText()).includes('本体ボタンコンボはありません'));}
  else {assert.ok((await beefHelp.innerText()).includes('感度倍率を0.100増やす'));}
  assert.equal(await beefHelp.getByText('Fn1のホイール操作を送信',{exact:true}).count(),0);
  await page.screenshot({path:path.resolve(__dirname,'../../../../outputs/Beefconfig-combo-help-'+(process.env.BEEF_TEST_RP?'rp':'avr')+'.png')});
  await beefHelp.getByRole('button',{name:'閉じる',exact:true}).evaluate(el=>el.click());await beefHelp.waitFor({state:'hidden'});
  assert.deepEqual(await page.evaluate(()=>window.modeWrites.map(b=>b[9])),[0]);

  await page.screenshot({path:path.resolve(__dirname,'../../../../outputs/'+(process.env.BEEF_TEST_RP?'Beefconfig-RP2354B-R1-':'Beefconfig-P23-device-info-')+'beefboard.png')});
  await page.getByRole('button',{name:/^ファームウェア/}).click();await row.waitFor({state:'hidden'});await page.getByRole('button',{name:'ボード情報を表示'}).click();await row.waitFor();assert.deepEqual(await page.evaluate(()=>window.modeWrites.map(b=>b[9])),[0]);
  await row.getByRole('button',{name:'切替',exact:true}).click();await modal.locator('select').selectOption('1');await modal.getByRole('button',{name:'切り替える',exact:true}).evaluate(el=>el.click());
  await modal.waitFor({state:'hidden'});await row.getByText('DXOLLER',{exact:true}).waitFor();
  assert.deepEqual(await page.evaluate(()=>window.modeWrites.map(b=>b[9])),[0,1]);
  assert.ok((await page.evaluate(()=>window.modeGrants)).includes(0));
  await page.evaluate(()=>{window.absent=true;});await page.waitForTimeout(1200);
  await row.getByRole('button',{name:'切替',exact:true}).click();await modal.getByText(/Beefboardを再接続してください/).waitFor();
  assert.ok(await modal.getByRole('button',{name:'切り替える',exact:true}).isDisabled());
  assert.deepEqual(errors,[]);
  console.log('PASS mode-specific combo help (AVR/RP), read-only dialog, switching explanation and four-row device information UI: USB mode before firmware, no hardware revision, switch survives navigation; auto discovery and cross-identity permissions; card + modal; no picker or normal label; cancel is read-only; both-way confirmed reconnect; missing-board state; mode writes mocked');
 }finally{await app.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
