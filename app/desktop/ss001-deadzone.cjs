const { execFile, spawn } = require('node:child_process');
const { createInterface } = require('node:readline');
const path = require('node:path');
const { promisify } = require('node:util');

const execute = promisify(execFile);
let pending = false;
let firmwareTransfer = false;

let gamepadMonitor;
function stopGamepadMonitor() {
  const current = gamepadMonitor;
  gamepadMonitor = undefined;
  current?.kill();
}

function startGamepadMonitor(report) {
  stopGamepadMonitor();
  if (process.platform !== 'win32' || process.env.DAO_TEST_NO_USB === '1' || firmwareTransfer) return;
  const { powershell, args } = helperCommand();
  const child = spawn(powershell, [...args, '-MonitorGamepad'], {
    windowsHide: true, stdio: ['ignore', 'pipe', 'ignore']
  });
  gamepadMonitor = child;
  const lines = createInterface({ input: child.stdout });
  lines.on('line', line => {
    if (gamepadMonitor !== child) return;
    const match = /^(\d{1,3}),(\d{1,5})$/.exec(line);
    if (match) report({ axis: Number(match[1]), buttons: Number(match[2]) });
  });
  child.on('error', () => { /* The close callback clears the sample. */ });
  child.once('close', () => {
    lines.close();
    if (gamepadMonitor !== child) return;
    gamepadMonitor = undefined;
    report(null);
  });
}

let phaseMonitor;
let phaseMonitorRequest = 0;

function helperCommand() {
  const helper = path.join(__dirname, 'ss001-deadzone.ps1').replace(/\.asar(?=[\\/])/i, '.asar.unpacked');
  const powershell = path.join(process.env.SystemRoot || 'C:\\Windows',
    'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
  return { powershell, args: ['-NoProfile', '-NonInteractive', '-File', helper] };
}

function closePhaseMonitor(notify = true) {
  if (!phaseMonitor) return;
  if (notify && phaseMonitor.chatter) phaseMonitor.report(null);
  phaseMonitor.child.kill();
  return phaseMonitor.done;
}

function stopPhaseMonitor(notify = true) {
  phaseMonitorRequest++;
  return closePhaseMonitor(notify);
}

async function startMonitor(report, chatter = false) {
  const request = ++phaseMonitorRequest;
  await closePhaseMonitor();
  if (request !== phaseMonitorRequest || firmwareTransfer || (pending && chatter) || phaseMonitor || process.platform !== 'win32') {
    if (chatter && request === phaseMonitorRequest) report(null);
    return;
  }
  const { powershell, args } = helperCommand();
  const child = spawn(powershell, [...args, chatter ? '-MonitorChatter' : '-MonitorPhases'], {
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'ignore']
  });
  const lines = createInterface({ input: child.stdout });
  const monitor = { child, done: null, chatter, report };
  phaseMonitor = monitor;
  lines.on('line', line => {
    if (phaseMonitor !== monitor || child.killed) return;
    if (!chatter && /^[0-3]$/.test(line)) report(Number(line));
    if (chatter && /^[A-Za-z0-9+/]{26}==$/.test(line)) {
      const data = Buffer.from(line, 'base64');
      if (data.length === 19) report([...data]);
    }
  });
  child.on('error', () => { /* The close event clears the displayed sample. */ });
  monitor.done = new Promise(resolve => {
    child.once('close', () => {
      lines.close();
      if (phaseMonitor === monitor) phaseMonitor = undefined;
      resolve();
      if (request === phaseMonitorRequest && !child.killed) report(null);
    });
  });
}

function startPhaseMonitor(report) { return startMonitor(report); }
function startChatterMonitor(report) { return startMonitor(report, true); }

async function accessDeadzone(pulses, gain, reverse, digital, timing, keyboard, usbMode) {
  if (process.env.DAO_TEST_NO_USB === '1') throw new Error('USB disabled in test mode.');
  if (pulses !== undefined && (!Number.isInteger(pulses) || pulses < 0 || pulses > 50))
    throw new Error('デッドゾーンは0〜50パルスで指定してください。');
  if (gain !== undefined && (!Number.isInteger(gain) || gain < 0 || gain > 20))
    throw new Error('感度は0.0〜2.0倍で指定してください。');
  if (reverse !== undefined && typeof reverse !== 'boolean') throw new Error('回転方向の反転設定が不正です。');
  if (digital !== undefined && typeof digital !== 'boolean') throw new Error('ターンテーブル入力モードが不正です。');
  if (timing !== undefined && (!timing || !Number.isInteger(timing.field) || timing.field < 0 || timing.field > 15 ||
      !Number.isInteger(timing.value) || timing.value < 0 || timing.value > (timing.field === 0 ? 2000 : timing.field === 1 ? 500 : 255)))
    throw new Error('感度・保持時間・デバウンス設定が不正です。');
  if (timing && timing.field >= 2 && timing.value > 16) throw new Error('チャタリング設定は0〜16 msです。');
  if (keyboard && (!Number.isInteger(keyboard.field) || keyboard.field < 0 || keyboard.field > 17 ||
      !Number.isInteger(keyboard.value) || keyboard.value < 0 || keyboard.value > (keyboard.field === 0 ? 1 : keyboard.field === 17 ? 100 : 231)))
    throw new Error('キー割り当ての値が不正です。');
  if ([pulses, gain, reverse, digital, timing, keyboard, usbMode].filter(value => value !== undefined).length > 1)
    throw new Error('一度に1項目を変更してください。');
  if (process.platform !== 'win32') throw new Error('実機設定はWindows版に対応しています。');
  if (pending) throw new Error('デッドゾーンの通信中です。');
  const { powershell, args } = helperCommand();
  if (pulses !== undefined) args.push('-Pulses', String(pulses));
  if (gain !== undefined) args.push('-Gain', String(gain));
  if (reverse !== undefined) args.push('-ReverseDirection', reverse ? '1' : '0');
  if (usbMode !== undefined) {
    if (usbMode !== 0 && usbMode !== 1) throw new Error('Invalid USB mode');
    args.push('-UsbMode', String(usbMode));
  }
  if (digital !== undefined) args.push('-DigitalMode', digital ? '1' : '0');
  if (timing !== undefined) args.push('-TimingField', String(timing.field), '-TimingValue', String(timing.value));
  if (keyboard) args.push('-KeyboardField', String(keyboard.field), '-KeyboardValue', String(keyboard.value));
  const readOnly = [pulses, gain, reverse, digital, timing, keyboard, usbMode].every(value => value === undefined);
  if (readOnly) args.push('-AllowStockStatus');
  pending = true;
  try {
    // Both monitors use read-only feature requests and can remain subscribed.
    const { stdout } = await execute(powershell, args, { windowsHide: true, timeout: 15000, maxBuffer: 8192 });
    const result = JSON.parse(stdout);
    if (usbMode !== undefined && result.usbModeAccepted === true) return;

    if (readOnly && result.stockMode === true) return { stockMode: true };
    if (result.error === 'device') {
      if (readOnly) {
        const loader = await probeUpdateDevice();
        if (loader.matchingDevices === 1 && loader.inputBytes === 49 &&
            loader.outputBytes === 49 && loader.featureBytes === 49) return { updateMode: true };
        if (result.normalInterfacePresent === false && loader.matchingDevices === 0) return null;
      }
      throw new Error('デッドゾーン対応ファーム（REV9651〜REV9665 / REV9667〜REV9675）のDAOを1台つないでください。');
    }
    if (result.error === 'unsupported-reverse') throw new Error('回転方向の反転にはREV9657が必要です。');
    if (result.error === 'unsupported-digital') throw new Error('デジタル入力にはREV9658が必要です。');
    if (result.error === 'unsupported-keyboard') throw new Error('キーボード対応ファームが必要です。');
    if (result.keyboard !== undefined && (!Array.isArray(result.keyboard) || result.keyboard.length !== 17 ||
        result.keyboard.some((v,i) => !Number.isInteger(v) || v < 0 || v > (i ? 231 : 1))))
      throw new Error('キー割り当ての読み戻しに失敗しました。');
    if (!result.error && keyboard && (keyboard.field === 17 ? result.delayMs : result.keyboard?.[keyboard.field]) !== keyboard.value)
      throw new Error('キー割り当ての保存を確認できませんでした。');
    if (result.error === 'write')
      throw new Error(`SS001へのUSB書き込みが失敗しました（Windows エラー ${result.win32}）。上部の接続ボタンで現在値を確認してください。`);
    if (result.error === 'unsupported-timing') throw new Error('細かな感度・保持時間・デバウンスにはREV9667以降が必要です。');
    if (result.error === 'read') throw new Error('デッドゾーン設定を読み取れませんでした。');
    if (result.error || typeof result.persistent !== 'boolean' || !Number.isInteger(result.gain) ||
        !Number.isInteger(result.sensorAB) || result.sensorAB < -1 || result.sensorAB > 3 ||
        !Number.isInteger(result.reverse) || result.reverse < -1 || result.reverse > 1 ||
        (reverse !== undefined && result.reverse !== Number(reverse)) ||
        !Number.isInteger(result.digital) || result.digital < -1 || result.digital > 1 ||
        (digital !== undefined && result.digital !== Number(digital)) ||
        result.gain < -1 || result.gain > 20 || (gain !== undefined && result.gain !== gain) ||
        !Number.isInteger(result.pulses) || result.pulses < 0 || result.pulses > 50 ||
        (pulses !== undefined && result.pulses !== pulses))
      throw new Error('反映を確認できませんでした。上部の接続ボタンで現在値を確認してください。');
    const hasTiming = result.gainMilli !== undefined;
    if (hasTiming && (!Number.isInteger(result.gainMilli) || result.gainMilli < 0 || result.gainMilli > 2000 ||
        Math.floor(result.gainMilli / 100) !== result.gain || !Number.isInteger(result.holdMs) || result.holdMs < 0 || result.holdMs > (result.atomicHold ? 500 : 255) ||
        !Array.isArray(result.debounceMs) || result.debounceMs.length !== 7 ||
        result.debounceMs.some(value => !Number.isInteger(value) || value < 0 || value > 255) ||
        (result.releaseMs !== undefined && (!Array.isArray(result.releaseMs) || result.releaseMs.length !== 7 ||
          result.releaseMs.some(value => !Number.isInteger(value) || value < 0 || value > 255)))))
      throw new Error('タイミング設定の読戻しが不正です。');
    if (timing && (!hasTiming || [result.gainMilli, result.holdMs, ...result.debounceMs, ...(result.releaseMs ?? [])][timing.field] !== timing.value))
      throw new Error('タイミング設定の反映を確認できませんでした。');
    const hasMode = result.controllerMode !== undefined || result.activeControllerMode !== undefined;
    if (hasMode && (result.controllerMode !== 1 || result.activeControllerMode !== 1))
      throw new Error('DAOはIIDX Entry Model固定ファームウェアに接続してください。');
    if (result.delayMs !== undefined && (!Number.isInteger(result.delayMs) || result.delayMs < 0 || result.delayMs > (result.maxDelayMs === 100 ? 100 : 50)))
      throw new Error('入力ディレイの読み戻しに失敗しました。');
    return { savedUsbMode: result.savedUsbMode, defaultIdentity: result.defaultIdentity === true, atomicHold: result.atomicHold === true, extendedHold: result.extendedHold === true, boardLed: result.boardLed === true, turntableLed: result.turntableLed === true, delayMs: result.delayMs, maxDelayMs: result.maxDelayMs, keyboard: result.keyboard, ...(hasTiming ? { gainMilli: result.gainMilli, holdMs: result.holdMs, debounceMs: result.debounceMs, releaseMs: result.releaseMs } : {}), pulses: result.pulses, gain: result.gain, persistent: result.persistent, sensorAB: result.sensorAB < 0 ? null : result.sensorAB, reverse: result.reverse < 0 ? null : Boolean(result.reverse), digital: result.digital < 0 ? null : Boolean(result.digital) };
  } finally {
    pending = false;
  }
}

async function probeUpdateDevice() {
  if (process.platform !== 'win32') throw new Error('更新モードの検出にはWindows版が必要です。');
  const { powershell, args } = helperCommand();
  const { stdout } = await execute(powershell, [...args, '-ProbeUpdateDevice'], {
    windowsHide: true, timeout: 10000, maxBuffer: 4096
  });
  return JSON.parse(stdout);
}

async function flashUpdateDevice(image, onProgress, experimental = false) {
  if (process.platform !== 'win32') throw new Error('直接更新にはWindows版が必要です。');
  if (pending) throw new Error('SS001との通信中です。');
  const { powershell, args } = helperCommand();
  firmwareTransfer = true;
  pending = true;
  try {
    stopGamepadMonitor();
    await stopPhaseMonitor();
    const flashArgs = [...args, '-FlashUpdateDevice'];
    if (experimental) flashArgs.push('-ExperimentalUpdate32');
    const execution = execute(powershell, flashArgs, {
      windowsHide: true, timeout: 240000, maxBuffer: 32768
    });
    const child = execution.child;
    child.stdin.on('error', () => { /* The process result carries the failure. */ });
    const lines = createInterface({ input: child.stdout });
    lines.on('line', line => {
      const progress = /^progress=(\d+)$/.exec(line);
      if (progress) onProgress(Number(progress[1]));
    });
    child.stdin.end(image.toString('base64'), 'ascii');
    const { stdout } = await execution;
    const result = JSON.parse(stdout.trim().split(/\r?\n/).at(-1));
    if (typeof result.error === 'string') throw new Error(result.error);
    if (result.bytesSent !== image.length) {
      throw new Error('書き込みモードのSS001を1台接続してください。');
    }
    return result;
  } finally {
    pending = false;
    firmwareTransfer = false;
  }
}

module.exports = { accessDeadzone, startGamepadMonitor, stopGamepadMonitor, startPhaseMonitor, startChatterMonitor, stopPhaseMonitor, probeUpdateDevice, flashUpdateDevice };
