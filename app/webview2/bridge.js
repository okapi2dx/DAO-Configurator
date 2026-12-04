if (window.top === window && location.origin === 'https://dao-configurator.local') {
  const pending = new Map();
  const listeners = new Map();
  let next = 0;
  window.chrome.webview.addEventListener('message', ({ data }) => {
    if (data.topic) {
      for (const listener of listeners.get(data.topic) ?? []) listener(data.sample);
      return;
    }
    const entry = pending.get(data.id);
    if (!entry) return;
    clearTimeout(entry.timeout);
    pending.delete(data.id);
    if (data.error) entry.reject(new Error(data.error));
    else entry.resolve(data.result);
  });

  function call(Method, args = {}, deadline = 27000) {
    return new Promise((resolve, reject) => {
      const Id = ++next;
      const timeout = setTimeout(() => {
        pending.delete(Id);
        reject(new Error('SS001 did not respond.'));
      }, deadline);
      pending.set(Id, { resolve, reject, timeout });
      window.chrome.webview.postMessage({ Id, Method, ...args });
    });
  }

  function subscribe(topic, callback, monitor = false) {
    const group = listeners.get(topic) ?? new Set();
    listeners.set(topic, group);
    group.add(callback);
    if (monitor && group.size === 1)
      void call('monitor', { Topic: topic, Value: 1 }).catch(() => callback(null));
    return () => {
      if (!group.delete(callback) || group.size) return;
      listeners.delete(topic);
      if (monitor) void call('monitor', { Topic: topic, Value: 0 }).catch(() => {});
    };
  }

  window.daoNative = {
    getVersion: async () => '__DAO_VERSION__',
    readSS001Deadzone: () => call('read'),
    probeSS001UpdateDevice: () => call('probe'),
    monitorSS001Gamepad: callback => subscribe('gamepad', callback, true),
    monitorSS001Phases: callback => subscribe('phases', callback, true),
    monitorSS001Chatter: callback => subscribe('chatter', callback, true),
    onSS001DevicesChanged: callback => subscribe('devices', callback),
    startSS001Led: Value => call('ledStart', { Value }),
    updateSS001Led: Value => call('ledUpdate', { Value }),
    stopSS001Led: () => call('ledStop'),
    onSS001LedStopped: callback => subscribe('ledStopped', callback),
    inspectSS001Firmware: Language => call('inspect', { Language }, 0x7fffffff),
    flashSS001Firmware: async (Hash, callback, Language) => {
      const unsubscribe = subscribe('flash', callback);
      try { return await call('flash', { Hash, Language }, 0x7fffffff); }
      finally { unsubscribe(); }
    },
    setSS001Deadzone: Value => call('pulses', { Value }),
    setSS001UsbMode: mode => call('usbMode', { Value: mode }),
    setSS001Digital: flag => call('digital', { Value: Number(flag) }),
    setSS001Reverse: flag => call('reverse', { Value: Number(flag) }),
    setSS001Gain: Value => call('gain', { Value }),
    setSS001Keyboard: (Field, Value) => call('keyboard', { Field, Value }),
    setSS001Timing: (Field, Value) => call('timing', { Field, Value }),
  };
}
