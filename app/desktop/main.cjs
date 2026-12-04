const { app, BrowserWindow, session, dialog, shell, net, ipcMain } = require('electron');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const { pathToFileURL } = require('node:url');
const { loadSS001Firmware } = require('./ss001-firmware-image.cjs');
const { accessDeadzone, startGamepadMonitor, stopGamepadMonitor, startPhaseMonitor, startChatterMonitor, stopPhaseMonitor, probeUpdateDevice, flashUpdateDevice } = require('./ss001-deadzone.cjs');

const ORIGIN = 'https://dao.local';
const experimentalUpdate32 = require('./package.json').experimentalUpdate32 === true;
const startupLogPath = path.join(os.tmpdir(), 'DAO Configurator-startup.log');
let startupLogEnabled = false;
let window;
let activateWhenReady = false;

function startupLog(message) {
  if (!startupLogEnabled) return;
  try {
    fs.appendFileSync(startupLogPath, '[' + new Date().toISOString() + '] ' + message + '\n', 'utf8');
  } catch { /* Logging must never block startup. */ }
}

function trusted(url) {
  try { return new URL(url).origin === ORIGIN; } catch { return false; }
}

function activateMainWindow() {
  if (!window || window.isDestroyed()) {
    activateWhenReady = true;
    return;
  }
  activateWhenReady = false;
  if (window.isMinimized()) window.restore();
  window.show();
  window.focus();
}

async function loadUiWithRetry(targetUrl, attempts = 3) {
  let lastError;
  for (let attempt = 1; attempt <= attempts; attempt++) {
    try {
      startupLog('UI load attempt ' + attempt + '/' + attempts);
      await window.loadURL(targetUrl);
      startupLog('UI load attempt ' + attempt + ' succeeded');
      return;
    } catch (error) {
      lastError = error;
      startupLog('UI load attempt ' + attempt + ' failed: ' + (error?.stack || error));
      if (attempt < attempts) await new Promise(resolve => setTimeout(resolve, 500));
    }
  }
  throw lastError || new Error('UI load failed');
}

process.on('uncaughtException', error => {
  startupLog('uncaughtException: ' + (error?.stack || error));
  try { dialog.showErrorBox('起動エラー', String(error)); } catch { /* best effort */ }
  app.quit();
});
process.on('unhandledRejection', error => {
  startupLog('unhandledRejection: ' + (error?.stack || error));
});

const hasInstanceLock = app.requestSingleInstanceLock();
if (!hasInstanceLock) {
  app.quit();
} else {
  try { fs.writeFileSync(startupLogPath, '', 'utf8'); } catch { /* best effort */ }
  startupLogEnabled = true;
  startupLog('process start pid=' + process.pid + ' packaged=' + app.isPackaged);
  app.on('second-instance', activateMainWindow);
  app.whenReady().then(start).catch(error => {
    startupLog('startup failure: ' + (error?.stack || error));
    dialog.showErrorBox('起動エラー', String(error));
    app.quit();
  });
}

app.on('window-all-closed', () => app.quit());

async function start() {
  let firmware;
  let flashing = false;
  const ses = session.fromPartition('persist:dao-configurator');
  ses.on('select-hid-device', (event, details, callback) => {
    event.preventDefault();
    const matches = details.deviceList.filter(d =>
      (d.vendorId === 0x1ccf && d.productId === 0x1018) ||
      (d.vendorId === 0xfeed && d.productId === 0) ||
      (d.vendorId === 0x034c && d.productId === 0x0368 && d.name === 'DAO SS001'));
    callback(trusted(details.frame?.url) && matches.length === 1 ? matches[0].deviceId : '');
  });
  const root = app.isPackaged ? path.join(__dirname, 'ui') : path.join(__dirname, '../dao-config/build');

  function authorize(event) {
    if (event.sender !== window?.webContents ||
        event.senderFrame !== window.webContents.mainFrame ||
        !trusted(event.senderFrame.url)) {
      throw new Error('Unauthorized');
    }
  }

  ipcMain.handle('dao:get-version', event => {
    authorize(event);
    const match = /^(\d+)\.0\.(\d+)$/.exec(app.getVersion());
    return match ? match[1] + '.' + match[2].padStart(2, '0') : app.getVersion();
  });
  ipcMain.handle('dao:ss001-gamepad-monitor', (event, enabled) => {
    authorize(event);
    if (!enabled) return stopGamepadMonitor();
    startGamepadMonitor(sample => {
      if (!event.sender.isDestroyed()) event.sender.send('dao:ss001-gamepad-sample', sample);
    });
  });
  ipcMain.handle('dao:ss001-phase-monitor', (event, enabled) => {
    authorize(event);
    if (!enabled) return stopPhaseMonitor();
    return startPhaseMonitor(sample => {
      if (!event.sender.isDestroyed()) event.sender.send('dao:ss001-phase-sample', sample);
    });
  });
  ipcMain.handle('dao:ss001-chatter-monitor', (event, enabled) => {
    authorize(event);
    if (!enabled) return stopPhaseMonitor();
    return startChatterMonitor(sample => {
      if (!event.sender.isDestroyed()) event.sender.send('dao:ss001-chatter-sample', sample);
    });
  });
  ipcMain.handle('dao:ss001-read-deadzone', event => {
    authorize(event);
    return accessDeadzone();
  });
  ipcMain.handle('dao:ss001-set-deadzone', (event, pulses) => {
    authorize(event);
    if (!Number.isInteger(pulses)) throw new Error('デッドゾーンは整数で指定してください。');
    return accessDeadzone(pulses);
  });
  ipcMain.handle('dao:ss001-set-usb-mode', (event, mode) => {
    authorize(event);
    if (mode !== 0 && mode !== 1) throw new Error('Invalid USB mode');
    return accessDeadzone(undefined, undefined, undefined, undefined, undefined, undefined, mode);
  });
  ipcMain.handle('dao:ss001-set-digital', (event, digital) => {
    authorize(event);
    if (typeof digital !== 'boolean') throw new Error('ターンテーブル入力モードが不正です。');
    return accessDeadzone(undefined, undefined, undefined, digital);
  });
  ipcMain.handle('dao:ss001-set-reverse', (event, reverse) => {
    authorize(event);
    if (typeof reverse !== 'boolean') throw new Error('回転方向の反転設定が不正です。');
    return accessDeadzone(undefined, undefined, reverse);
  });
  ipcMain.handle('dao:ss001-set-gain', (event, gain) => {
    authorize(event);
    return accessDeadzone(undefined, gain);
  });
  ipcMain.handle('dao:ss001-set-keyboard', (event, field, value) => {
    authorize(event);
    return accessDeadzone(undefined, undefined, undefined, undefined, undefined, { field, value });
  });
  ipcMain.handle('dao:ss001-set-timing', (event, field, value) => {
    authorize(event);
    return accessDeadzone(undefined, undefined, undefined, undefined, { field, value });
  });
  ipcMain.handle('dao:ss001-probe-update-device', event => {
    authorize(event);
    return probeUpdateDevice();
  });
  ipcMain.handle('dao:ss001-inspect-firmware', async (event, language) => {
    authorize(event);
    if (flashing) throw new Error('ファームウェアを転送中です。');
    firmware = undefined;
    const result = await dialog.showOpenDialog(window, {
      title: language === 'en' ? 'Inspect SS001 HEX' : 'SS001用HEXを検査',
      properties: ['openFile'],
      filters: [{ name: 'Intel HEX', extensions: ['hex'] }]
    });
    if (result.canceled) return null;
    firmware = await loadSS001Firmware(result.filePaths[0]);
    return firmware.metadata;
  });
  ipcMain.handle('dao:ss001-flash-firmware', async (event, sha256, language) => {
    authorize(event);
    if (flashing) throw new Error('ファームウェアを転送中です。');
    if (!firmware || firmware.metadata.transferSha256 !== sha256) {
      throw new Error('転送するHEXを選び直してください。');
    }
    flashing = true;
    const english = language === 'en';
    try {
      if (experimentalUpdate32) {
        const choice = await dialog.showMessageBox(window, {
          type: 'warning',
          title: english ? 'Experimental 32-byte transfer' : '32バイト転送の実験',
          message: english
            ? 'The SS001 may fail to start after this test.'
            : 'この試験後にSS001が起動しなくなる可能性があります。',
          detail: english
            ? 'Sends 32 bytes per report and waits 47 ms after each send. The device has only been verified with 8-byte reports.'
            : '1レポート32バイトを送信し、送信完了後に毎回47 ms待機します。実機で書き込みを確認できているのは8バイト方式です。',
          buttons: english ? ['Cancel', 'Start test'] : ['キャンセル', '試験を開始'],
          defaultId: 0,
          cancelId: 0
        });
        if (choice.response !== 1) throw new Error(english ? 'Test canceled.' : '試験をキャンセルしました。');
      }
      const result = await flashUpdateDevice(firmware.transferImage, bytesSent => {
        if (!event.sender.isDestroyed()) event.sender.send('dao:ss001-flash-progress', bytesSent);
      }, experimentalUpdate32);
      try { shell.beep(); } catch (error) { startupLog(String(error)); }
      try {
        if (window.isMinimized()) window.restore();
        window.show();
        await dialog.showMessageBox(window, {
          type: 'none',
          title: english ? 'Firmware transfer complete' : 'ファームウェアの転送完了',
          message: english ? 'The SS001 firmware transfer is complete.' : 'SS001へのファームウェア転送が完了しました。',
          detail: english
            ? 'Reconnect the USB cable, then check that the controller starts in normal mode.'
            : 'USBを挿し直し、通常モードで起動することを確認してください。',
          buttons: ['OK']
        });
      } catch (error) {
        startupLog(String(error));
      }
      return result;
    } finally {
      flashing = false;
    }
  });
  await ses.protocol.handle('https', request => {
    if (!trusted(request.url)) return new Response('Forbidden', { status: 403 });
    let name;
    try { name = decodeURIComponent(new URL(request.url).pathname); }
    catch { return new Response('Bad request', { status: 400 }); }
    const file = path.resolve(root, '.' + name);
    if (file !== root && !file.startsWith(root + path.sep)) return new Response('Forbidden', { status: 403 });
    const target = name === '/'
      ? path.join(root, fs.existsSync(path.join(root, 'index.html')) ? 'index.html' : '404.html')
      : file;
    if (!fs.existsSync(target) || !fs.statSync(target).isFile()) return new Response('Not found', { status: 404 });
    return net.fetch(pathToFileURL(target).href);
  });

  app.on('before-quit', () => { stopGamepadMonitor(); void stopPhaseMonitor(); });
  window = new BrowserWindow({
    width: 980,
    height: 750,
    minWidth: 720,
    minHeight: 650,
    show: false,
    title: 'DAO Configurator',
    autoHideMenuBar: true,
    webPreferences: {
      backgroundThrottling: false,
      session: ses,
      preload: path.join(__dirname, 'preload.cjs'),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true
    }
  });

  let recoveryCount = 0;
  let startupTimer = setTimeout(() => {
    if (window && !window.isDestroyed() && !window.isVisible()) activateMainWindow();
  }, 4000);
  const clearStartupTimer = () => {
    if (startupTimer) clearTimeout(startupTimer);
    startupTimer = null;
  };

  window.once('ready-to-show', () => {
    clearStartupTimer();
    activateMainWindow();
  });
  window.webContents.on('did-finish-load', () => {
    clearStartupTimer();
    recoveryCount = 0;
    activateMainWindow();
  });
  window.webContents.on('render-process-gone', (_event, details) => {
    startupLog('render-process-gone reason=' + details.reason + ' exitCode=' + details.exitCode);
    if (details.reason === 'clean-exit' || !window || window.isDestroyed() || recoveryCount >= 2) return;
    recoveryCount++;
    setTimeout(() => {
      if (!window || window.isDestroyed()) return;
      void loadUiWithRetry(ORIGIN + '/', 2).then(activateMainWindow).catch(error => {
        startupLog('renderer recovery failed: ' + (error?.stack || error));
      });
    }, 300);
  });
  window.on('unresponsive', activateMainWindow);
  let deviceChangeTimer;
  window.hookWindowMessage(0x0219, wParam => {
    // WM_DEVICECHANGE / DBT_DEVNODES_CHANGED
    if (wParam.readUInt32LE(0) !== 7 || flashing) return;
    clearTimeout(deviceChangeTimer);
    deviceChangeTimer = setTimeout(() => {
      if (!flashing && window && !window.isDestroyed()) {
        window.webContents.send('dao:ss001-devices-changed');
      }
    }, 250);
  });
  window.on('close', event => { if (flashing) event.preventDefault(); });
  window.on('closed', () => {
    clearTimeout(deviceChangeTimer);
    clearStartupTimer();
    window = undefined;
  });
  window.removeMenu();
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://github.com/')) void shell.openExternal(url);
    return { action: 'deny' };
  });
  window.webContents.on('will-navigate', (event, url) => {
    if (!trusted(url)) {
      event.preventDefault();
      if (url.startsWith('https://github.com/')) void shell.openExternal(url);
    }
  });

  startupLog('loading UI');
  await loadUiWithRetry(ORIGIN + '/');
  clearStartupTimer();
  activateMainWindow();
  if (activateWhenReady) activateMainWindow();
}
