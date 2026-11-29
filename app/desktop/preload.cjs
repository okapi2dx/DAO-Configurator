const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('daoNative', {
  getVersion: () => ipcRenderer.invoke('dao:get-version'),
  selectSS001Firmware: () => ipcRenderer.invoke('dao:ss001-select-firmware'),
  launchSS001Updater: () => ipcRenderer.invoke('dao:ss001-launch-updater'),
  monitorSS001Phases: callback => {
    const listener = (_event, sample) => callback(sample);
    ipcRenderer.on('dao:ss001-phase-sample', listener);
    void ipcRenderer.invoke('dao:ss001-phase-monitor', true).catch(() => callback(null));
    return () => {
      ipcRenderer.removeListener('dao:ss001-phase-sample', listener);
      void ipcRenderer.invoke('dao:ss001-phase-monitor', false).catch(() => {});
    };
  },
  readSS001Deadzone: () => ipcRenderer.invoke('dao:ss001-read-deadzone'),
  setSS001Deadzone: pulses => ipcRenderer.invoke('dao:ss001-set-deadzone', pulses),
  setSS001Digital: digital => ipcRenderer.invoke('dao:ss001-set-digital', digital),
  setSS001Reverse: reverse => ipcRenderer.invoke('dao:ss001-set-reverse', reverse),
  setSS001Gain: gain => ipcRenderer.invoke('dao:ss001-set-gain', gain),
  setSS001Timing: (field, value) => ipcRenderer.invoke('dao:ss001-set-timing', field, value)
});
