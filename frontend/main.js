const { app, BrowserWindow, dialog, ipcMain, shell } = require("electron");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const readline = require("node:readline");
const path = require("node:path");

// Keep the application profile, browser caches and child-process scratch files together.
const rootDir = app.isPackaged ? path.dirname(process.execPath) : path.resolve(__dirname, "..");
const dataDir = path.resolve(process.env.MONITOR_DATA_DIR || (app.isPackaged ? path.join(rootDir, "data") : rootDir));
const runtime = path.join(dataDir, ".runtime");
try {
  for (const [key, name] of Object.entries({temp: "tmp", userData: "profile", sessionData: "session", crashDumps: "crashes", logs: "logs"})) {
    const dir = path.join(runtime, name);
    fs.mkdirSync(dir, {recursive: true});
    app.setPath(key, dir);
  }
  process.env.TEMP = process.env.TMP = process.env.TMPDIR = app.getPath("temp");
  app.commandLine.appendSwitch("disk-cache-dir", path.join(runtime, "cache"));
} catch (error) {
  dialog.showErrorBox("Monitor 需要可写目录", dataDir + "\n" + error.message);
  app.exit(1);
}

let backendProc;
let mainWindow;

async function startBackend() {
  const root = app.isPackaged ? process.resourcesPath : path.resolve(__dirname, "..");
  const logPath = path.join(dataDir, "backend.log");
  fs.mkdirSync(dataDir, { recursive: true });
  const log = fs.createWriteStream(logPath, { flags: "w" });
  const useBundled = app.isPackaged && !process.env.MONITOR_PYTHON;
  const command = useBundled
    ? path.join(root, "monitor-backend", "monitor-backend.exe")
    : process.env.MONITOR_PYTHON || (process.platform === "win32" ? "python" : "python3");
  backendProc = spawn(command, useBundled ? [] : ["-m", "backend.api.server"], {
    cwd: root,
    env: {
      ...process.env,
      MONITOR_RESOURCE_DIR: root,
      MONITOR_DATA_DIR: dataDir,
      MONITOR_DESKTOP: "1",
      PYTHONUNBUFFERED: "1",
    },
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: true,
  });
  const child = backendProc;
  child.on("close", () => {
    if (backendProc === child) backendProc = undefined;
    log.end();
  });
  child.stderr.pipe(log, { end: false });

  const deadline = Date.now() + 30000;
  const port = await new Promise((resolve, reject) => {
    function fail(error) {
      clearTimeout(timer);
      reject(new Error(error + "\n日志：" + logPath));
    }
    const timer = setTimeout(() => fail("后端启动超时"), 30000);
    child.once("error", (error) => fail(error.message));
    child.once("close", (code) => fail("后端已退出，代码 " + code));
    const lines = readline.createInterface({ input: child.stdout });
    lines.on("line", (line) => {
      log.write(line + "\n");
      const match = /^MONITOR_PORT=(\d+)$/.exec(line);
      if (match) {
        clearTimeout(timer);
        resolve(Number(match[1]));
      }
    });
  });

  const url = "http://127.0.0.1:" + port;
  while (backendProc && Date.now() < deadline) {
    try {
      const response = await fetch(url + "/api/health", { signal: AbortSignal.timeout(800) });
      if (response.ok && (await response.json()).name === "monitor") return url;
    } catch {
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
  }
  throw new Error("后端未能启动\n日志：" + logPath);
}

function stopBackend() {
  if (!backendProc?.pid) return;
  if (process.platform === "win32") {
    const killer = spawn("taskkill", ["/pid", String(backendProc.pid), "/t", "/f"], {
      windowsHide: true,
      stdio: "ignore",
    });
    killer.on("error", () => backendProc?.kill());
  } else {
    backendProc.kill();
  }
}

function createWindow(url) {
  mainWindow = new BrowserWindow({
    width: 1200,
    height: 860,
    minWidth: 960,
    minHeight: 640,
    backgroundColor: "#f4f5f7",
    title: "Monitor 控制台",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  mainWindow.setMenuBarVisibility(false);
  const profileHosts = new Set([
    "github.com", "xiaohongshu.com", "www.xiaohongshu.com", "douyin.com", "www.douyin.com", "weibo.com", "www.weibo.com",
  ]);
  mainWindow.webContents.setWindowOpenHandler(({ url: target }) => {
    const link = new URL(target);
    if (link.protocol === "https:" && profileHosts.has(link.hostname) && !link.port && !link.username && !link.password) {
      shell.openExternal(link.href).catch((error) => console.warn("Unable to open profile:", error.message));
    }
    return { action: "deny" };
  });
  mainWindow.webContents.on("will-navigate", (event, target) => {
    if (new URL(target).origin !== url) event.preventDefault();
  });
  return mainWindow.loadURL(url);
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow?.isMinimized()) mainWindow.restore();
    mainWindow?.focus();
  });
  app.whenReady().then(async () => {
    try {
      const url = await startBackend();
      ipcMain.handle("storage:open", async (event) => {
        if (event.sender !== mainWindow?.webContents || new URL(event.senderFrame.url).origin !== url) return;
        const response = await fetch(url + "/api/settings");
        const directory = (await response.json()).resolved_storage_root;
        if (!path.isAbsolute(directory) || directory.startsWith("\\\\")) return "请手动打开网络目录";
        if (!fs.statSync(directory, { throwIfNoEntry: false })?.isDirectory()) return "采集后会自动创建目录";
        return shell.openPath(directory);
      });
      ipcMain.handle("dialog:pick-directory", async (event) => {
        if (event.sender !== mainWindow?.webContents || new URL(event.senderFrame.url).origin !== url) {
          return null;
        }
        const result = await dialog.showOpenDialog(mainWindow, {
          properties: ["openDirectory", "createDirectory"],
        });
        return result.canceled ? null : result.filePaths[0];
      });
      ipcMain.handle("links:open-public", async (event, value) => {
        if (event.sender !== mainWindow?.webContents || new URL(event.senderFrame.url).origin !== url) return;
        const target = new URL(value);
        if (!["http:", "https:"].includes(target.protocol) || target.username || target.password
            || target.port || !target.hostname.includes(".")) return;
        await shell.openExternal(target.href);
      });
      await createWindow(url);
    } catch (error) {
      dialog.showErrorBox("Monitor 启动失败", error.message);
      app.quit();
    }
  });
  app.on("window-all-closed", () => app.quit());
  app.on("before-quit", stopBackend);
}
