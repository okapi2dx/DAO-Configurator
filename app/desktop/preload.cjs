const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('beefNative', {
  getWindowVisibility: () => ipcRenderer.invoke('beef:window-visible'),
  onWindowVisibility: callback => {
    const listener = (_event, visible) => callback(visible);
    ipcRenderer.on('beef:window-visibility', listener);
    return () => ipcRenderer.removeListener('beef:window-visibility', listener);
  },
  selectFirmware: () => ipcRenderer.invoke('beef:select-firmware'),
  flashFirmware: () => ipcRenderer.invoke('beef:flash-firmware'),
  selectSS001Firmware: () => ipcRenderer.invoke('beef:select-ss001-firmware'),
  launchSS001Updater: () => ipcRenderer.invoke('beef:launch-ss001-updater'),
  monitorSS001Phases: callback => {
    const listener = (_event, sample) => callback(sample);
    ipcRenderer.on('beef:ss001-phase-sample', listener);
    void ipcRenderer.invoke('beef:ss001-phase-monitor', true).catch(() => callback(null));
    return () => {
      ipcRenderer.removeListener('beef:ss001-phase-sample', listener);
      void ipcRenderer.invoke('beef:ss001-phase-monitor', false).catch(() => {});
    };
  },
  readSS001Deadzone: () => ipcRenderer.invoke('beef:ss001-read-deadzone'),
  setSS001Deadzone: pulses => ipcRenderer.invoke('beef:ss001-set-deadzone', pulses),
  setSS001Digital: digital => ipcRenderer.invoke('beef:ss001-set-digital', digital),
  setSS001Reverse: reverse => ipcRenderer.invoke('beef:ss001-set-reverse', reverse),
  setSS001Gain: gain => ipcRenderer.invoke('beef:ss001-set-gain', gain),
  setSS001Timing: (field, value) => ipcRenderer.invoke('beef:ss001-set-timing', field, value),
  restartDfu: () => ipcRenderer.invoke('beef:restart-dfu'),
  authorizeUsbMode: () => ipcRenderer.invoke('beef:authorize-usb-mode'),
  authorizeHidIdentity: identity => ipcRenderer.invoke('beef:authorize-hid-identity', identity),
  getVersion: () => ipcRenderer.invoke('beef:get-version'),
  checkForUpdates: () => ipcRenderer.invoke('beef:check-update'),
  checkForFirmwareUpdates: (board, version) => ipcRenderer.invoke('beef:check-firmware-update', board, version),
  openUpdate: url => ipcRenderer.invoke('beef:open-update', url),
  onLog: callback => {
    const listener = (_event, text) => callback(text);
    ipcRenderer.on('beef:flash-log', listener);
    return () => ipcRenderer.removeListener('beef:flash-log', listener);
  }
});
