// 控制台使用的桌面操作。
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("desktop", {
  openStorage: () => ipcRenderer.invoke("storage:open"),
  pickDirectory: () => ipcRenderer.invoke("dialog:pick-directory"),
  openPublicLink: (url) => ipcRenderer.invoke("links:open-public", url),
});
