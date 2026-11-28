const {spawn}=require('node:child_process');
const net=require('node:net');
const {chromium}=require('@playwright/test');
exports.launchPortable=async function(file,env){
 const server=net.createServer();await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));const port=server.address().port;await new Promise(resolve=>server.close(resolve));
 const child=spawn(file,[`--remote-debugging-port=${port}`],{env,windowsHide:true,stdio:'ignore'});
 let browser;
 try{
  const deadline=Date.now()+60000;let endpoint;
  while(Date.now()<deadline){
   if(child.exitCode!==null)throw Error('Portable exited before UI: '+child.exitCode);
   try{const response=await fetch(`http://127.0.0.1:${port}/json/version`);endpoint=(await response.json()).webSocketDebuggerUrl;if(endpoint)break;}catch{}
   await new Promise(resolve=>setTimeout(resolve,250));
  }
  if(!endpoint)throw Error('Portable UI startup timed out');
  browser=await chromium.connectOverCDP(endpoint);const context=browser.contexts()[0];let page=context.pages()[0];if(!page)page=await context.waitForEvent('page');
  return {firstWindow:async()=>page,evaluate:async()=>{},close:async()=>{
   await page.evaluate(()=>window.close()).catch(()=>{});await browser.close().catch(()=>{});
   if(child.exitCode===null)await Promise.race([new Promise(resolve=>child.once('exit',resolve)),new Promise(resolve=>setTimeout(resolve,10000))]);
   if(child.exitCode===null)child.kill();
  }};
 }catch(error){await browser?.close().catch(()=>{});child.kill();throw error;}
};
