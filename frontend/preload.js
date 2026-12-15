// 只向控制台暴露选择目录的能力。
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("desktop", {
  pickDirectory: () => ipcRenderer.invoke("dialog:pick-directory"),
});
