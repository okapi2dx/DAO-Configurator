const {app,BrowserWindow}=require('electron');
const fs=require('node:fs'),path=require('node:path');
const out=path.join(__dirname,'work/native-smoke');fs.mkdirSync(out,{recursive:true});
process.env.BEEF_TEST_USER_DATA=path.join(out,'profile');process.env.BEEF_TEST_NO_USB='1';
Object.defineProperty(app,'isPackaged',{value:true});
for(const method of ['show','focus','restore'])BrowserWindow.prototype[method]=function(){};
const timeout=setTimeout(()=>{fs.writeFileSync(path.join(out,'RESULT.json'),JSON.stringify({status:'FAIL',reason:'timeout'}));app.exit(1);},20000);
app.on('browser-window-created',(_,win)=>win.webContents.on('did-finish-load',async()=>{
 try{
  await win.webContents.executeJavaScript(`new Promise(resolve=>{const poll=()=>{const select=document.querySelector('select[aria-label="コントローラー"]');if(!select)return setTimeout(poll,25);select.value='ss001';select.dispatchEvent(new Event('change',{bubbles:true}));setTimeout(resolve,200);};poll();})`);
  const state=await win.webContents.executeJavaScript(`({title:document.querySelector('h1')?.textContent,deviceInfoVisible:getComputedStyle(document.querySelector('.device-info-page')).display!=='none',unsupported:[...document.querySelectorAll('button.sidebar-item[title="SS001では非対応"]')].map(b=>({disabled:b.disabled,opacity:getComputedStyle(b).opacity})),sixSettings:!!document.querySelector('button')&&!!document.querySelector('#tt-ratio') && ![...document.querySelectorAll('.sidebar-nav .nav-title')].some(e=>e.textContent==='DAO SS001'),errors:[]})`);
  if(!state.title?.includes('DAO Configurator') || !state.deviceInfoVisible || state.unsupported.length!==5 || state.unsupported.some(b=>!b.disabled) || !state.sixSettings)throw Error(JSON.stringify(state));
  fs.writeFileSync(path.join(out,'RESULT.json'),JSON.stringify({status:'PASS',hidden:!win.isVisible(),usbSelectionDisabled:true,state},null,2));clearTimeout(timeout);app.exit(0);
 }catch(e){fs.writeFileSync(path.join(out,'RESULT.json'),JSON.stringify({status:'FAIL',reason:String(e)}));clearTimeout(timeout);app.exit(1);}
}));
require(path.join(__dirname,'../build/win-unpacked/resources/app.asar/main.cjs'));
