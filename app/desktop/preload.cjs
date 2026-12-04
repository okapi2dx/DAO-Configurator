const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('daoNative', {
  getVersion: () => ipcRenderer.invoke('dao:get-version'),
  inspectSS001Firmware: language => ipcRenderer.invoke('dao:ss001-inspect-firmware', language),
  flashSS001Firmware: async (sha256, onProgress, language) => {
    const listener = (_event, bytesSent) => onProgress(bytesSent);
    ipcRenderer.on('dao:ss001-flash-progress', listener);
    try { return await ipcRenderer.invoke('dao:ss001-flash-firmware', sha256, language); }
    finally { ipcRenderer.removeListener('dao:ss001-flash-progress', listener); }
  },
  probeSS001UpdateDevice: () => ipcRenderer.invoke('dao:ss001-probe-update-device'),
  monitorSS001Gamepad: callback => {
    const listener = (_event, sample) => callback(sample);
    ipcRenderer.on('dao:ss001-gamepad-sample', listener);
    void ipcRenderer.invoke('dao:ss001-gamepad-monitor', true).catch(() => callback(null));
    return () => {
      ipcRenderer.removeListener('dao:ss001-gamepad-sample', listener);
      void ipcRenderer.invoke('dao:ss001-gamepad-monitor', false).catch(() => {});
    };
  },
  monitorSS001Phases: callback => {
    const listener = (_event, sample) => callback(sample);
    ipcRenderer.on('dao:ss001-phase-sample', listener);
    void ipcRenderer.invoke('dao:ss001-phase-monitor', true).catch(() => callback(null));
    return () => {
      ipcRenderer.removeListener('dao:ss001-phase-sample', listener);
      void ipcRenderer.invoke('dao:ss001-phase-monitor', false).catch(() => {});
    };
  },
  monitorSS001Chatter: callback => {
    const listener = (_event, sample) => callback(sample);
    ipcRenderer.on('dao:ss001-chatter-sample', listener);
    void ipcRenderer.invoke('dao:ss001-chatter-monitor', true).catch(() => callback(null));
    return () => {
      ipcRenderer.removeListener('dao:ss001-chatter-sample', listener);
      void ipcRenderer.invoke('dao:ss001-chatter-monitor', false).catch(() => {});
    };
  },
  readSS001Deadzone: () => ipcRenderer.invoke('dao:ss001-read-deadzone'),
  onSS001DevicesChanged: callback => {
    const listener = () => callback();
    ipcRenderer.on('dao:ss001-devices-changed', listener);
    return () => ipcRenderer.removeListener('dao:ss001-devices-changed', listener);
  },
  setSS001Deadzone: pulses => ipcRenderer.invoke('dao:ss001-set-deadzone', pulses),
  setSS001UsbMode: mode => ipcRenderer.invoke('dao:ss001-set-usb-mode', mode),
  setSS001Digital: digital => ipcRenderer.invoke('dao:ss001-set-digital', digital),
  setSS001Reverse: reverse => ipcRenderer.invoke('dao:ss001-set-reverse', reverse),
  setSS001Gain: gain => ipcRenderer.invoke('dao:ss001-set-gain', gain),
  setSS001Keyboard: (field, value) => ipcRenderer.invoke('dao:ss001-set-keyboard', field, value),
  setSS001Timing: (field, value) => ipcRenderer.invoke('dao:ss001-set-timing', field, value)
});
