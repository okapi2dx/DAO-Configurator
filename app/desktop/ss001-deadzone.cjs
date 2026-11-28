const { execFile, spawn } = require('node:child_process');
const { createInterface } = require('node:readline');
const path = require('node:path');
const { promisify } = require('node:util');

const execute = promisify(execFile);
let pending = false;

let phaseMonitor;
let phaseMonitorRequest = 0;

function helperCommand() {
  const helper = path.join(__dirname, 'ss001-deadzone.ps1').replace(/\.asar(?=[\\/])/i, '.asar.unpacked');
  const powershell = path.join(process.env.SystemRoot || 'C:\\Windows',
    'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
  return { powershell, args: ['-NoProfile', '-NonInteractive', '-File', helper] };
}

function closePhaseMonitor() {
  if (!phaseMonitor) return;
  phaseMonitor.child.kill();
  return phaseMonitor.done;
}

function stopPhaseMonitor() {
  phaseMonitorRequest++;
  return closePhaseMonitor();
}

async function startPhaseMonitor(report) {
  const request = ++phaseMonitorRequest;
  await closePhaseMonitor();
  if (request !== phaseMonitorRequest || pending || phaseMonitor || process.platform !== 'win32') return;
  const { powershell, args } = helperCommand();
  const child = spawn(powershell, [...args, '-MonitorPhases'], {
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'ignore']
  });
  const lines = createInterface({ input: child.stdout });
  const monitor = { child, done: null };
  phaseMonitor = monitor;
  lines.on('line', line => {
    if (phaseMonitor === monitor && !child.killed && /^[0-3]$/.test(line)) report(Number(line));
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

async function accessDeadzone(pulses, gain, reverse, digital, timing) {
  if (process.env.BEEF_TEST_NO_USB === '1') throw new Error('USB disabled in test mode.');
  if (pulses !== undefined && (!Number.isInteger(pulses) || pulses < 0 || pulses > 50))
    throw new Error('デッドゾーンは0〜50パルスで指定してください。');
  if (gain !== undefined && (!Number.isInteger(gain) || gain < 0 || gain > 20))
    throw new Error('感度は0.0〜2.0倍で指定してください。');
  if (reverse !== undefined && typeof reverse !== 'boolean') throw new Error('回転方向の反転設定が不正です。');
  if (digital !== undefined && typeof digital !== 'boolean') throw new Error('ターンテーブル入力モードが不正です。');
  if (timing !== undefined && (!timing || !Number.isInteger(timing.field) || timing.field < 0 || timing.field > 8 ||
      !Number.isInteger(timing.value) || timing.value < 0 || timing.value > (timing.field === 0 ? 2000 : 255)))
    throw new Error('感度・保持時間・デバウンス設定が不正です。');
  if ([pulses, gain, reverse, digital, timing].filter(value => value !== undefined).length > 1)
    throw new Error('一度に1項目を変更してください。');
  if (process.platform !== 'win32') throw new Error('実機設定はWindows版に対応しています。');
  if (pending) throw new Error('デッドゾーンの通信中です。');
  const { powershell, args } = helperCommand();
  if (pulses !== undefined) args.push('-Pulses', String(pulses));
  if (gain !== undefined) args.push('-Gain', String(gain));
  if (reverse !== undefined) args.push('-ReverseDirection', reverse ? '1' : '0');
  if (digital !== undefined) args.push('-DigitalMode', digital ? '1' : '0');
  if (timing !== undefined) args.push('-TimingField', String(timing.field), '-TimingValue', String(timing.value));
  pending = true;
  try {
    await stopPhaseMonitor();
    const { stdout } = await execute(powershell, args, { windowsHide: true, timeout: 15000, maxBuffer: 8192 });
    const result = JSON.parse(stdout);

    if (result.error === 'device') throw new Error('デッドゾーン対応ファーム（REV9651〜REV9665 / REV9667〜REV966A）のDAOを1台つないでください。');
    if (result.error === 'unsupported-reverse') throw new Error('回転方向の反転にはREV9657が必要です。');
    if (result.error === 'unsupported-digital') throw new Error('デジタル入力にはREV9658が必要です。');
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
        Math.floor(result.gainMilli / 100) !== result.gain || !Number.isInteger(result.holdMs) || result.holdMs < 0 || result.holdMs > 255 ||
        !Array.isArray(result.debounceMs) || result.debounceMs.length !== 7 ||
        result.debounceMs.some(value => !Number.isInteger(value) || value < 0 || value > 255)))
      throw new Error('タイミング設定の読戻しが不正です。');
    if (timing && (!hasTiming || [result.gainMilli, result.holdMs, ...result.debounceMs][timing.field] !== timing.value))
      throw new Error('タイミング設定の反映を確認できませんでした。');
    const hasMode = result.controllerMode !== undefined || result.activeControllerMode !== undefined;
    if (hasMode && (result.controllerMode !== 1 || result.activeControllerMode !== 1))
      throw new Error('DAOはIIDX Entry Model固定ファームウェアに接続してください。');
    return { ...(hasTiming ? { gainMilli: result.gainMilli, holdMs: result.holdMs, debounceMs: result.debounceMs } : {}), pulses: result.pulses, gain: result.gain, persistent: result.persistent, sensorAB: result.sensorAB < 0 ? null : result.sensorAB, reverse: result.reverse < 0 ? null : Boolean(result.reverse), digital: result.digital < 0 ? null : Boolean(result.digital) };
  } finally {
    pending = false;
  }
}

module.exports = { accessDeadzone, startPhaseMonitor, stopPhaseMonitor };
