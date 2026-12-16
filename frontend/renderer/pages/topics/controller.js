import { mountLibrary } from "./library.js";
import { mountActivity } from "./activity.js";
import { api } from '../../shared/api.js';
import { createSourcePicker, platformName } from './sources.js';
import { mountTrend } from './trend.js';

export function mountTopics() {

  const $ = (id) => document.getElementById(id);
  const updateTrend = mountTrend($("crawl-trend"));

  let platformsStatus = {};
  let loginState = "idle";
  let settingsLoaded = false;
  let lastCrawl = {};
  let starting = false;
  let savingSource = false;
  let persistedSources = {};
  let savingGuestMode = false;
  let savedStorageRoot = "";
  let storageSaving = null;
  let statusRequest = 0;
  const library = mountLibrary();
  const updateActivity = mountActivity($("crawl-history"), library);

  const source = createSourcePicker({
    nav: $("topic-platforms"), fields: $("platform-fields"), hint: $("platform-hint"),
    badge: $("source-mode"), login: $("platform-login"),
    onSelect() {
      $("source-message").textContent = "";
      showSession();
      library.select(source.platform);
      renderCrawl(lastCrawl);
    },
  });

  // ---------- 格式化 ----------
  function fmtUnix(ts) {
    if (!ts) return "—";
    const d = new Date(Number(ts) * 1000);
    return isNaN(d.getTime()) ? "—" : d.toLocaleString();
  }

  function setPill(el, text, kind) {
    el.textContent = text;
    el.className = "pill " + (kind || "pill-muted");
  }

  // ---------- 渲染：登录 ----------
  function showSession() {
    const guest = persistedSources[source.platform]?.guest_mode === true;
    $("input-guest-mode").checked = guest;
    $("guest-mode-msg").textContent = guest ? "只读访客可见内容，不使用已保存的会话" : "首次使用将自动打开登录窗口";
    renderLogin(platformsStatus[source.platform]?.login);
  }

  function renderLogin(login) {
    login = login || {};
    loginState = login.state || "idle";
    const el = $("login-status");
    const stateText = login.logged_in
      ? "已登录"
      : loginState === "pending"
        ? "等待登录…"
        : loginState === "failed"
          ? "登录失败"
          : "未登录";
    const guest = $("input-guest-mode").checked && loginState !== "pending" && loginState !== "failed";
    el.textContent = guest ? "访客模式 · " + (login.logged_in ? "已保存的会话不会用于本次采集" : "可直接开始采集") :
      stateText + (login.message ? " · " + login.message : "");
    el.className =
      "status-line " + (login.logged_in ? "ok" : loginState === "pending" ? "pending" : "off");

    const pending = loginState === "pending" && !login.logged_in;
    const startBtn = $("btn-login-start");
    startBtn.disabled = pending;
    startBtn.textContent = login.logged_in ? "重新登录" : pending ? "等待窗口登录…" : "唤起窗口登录";
    $("btn-logout").textContent = pending ? "取消登录" : "退出登录";
    $("btn-logout").disabled = !login.logged_in && !pending;
  }

  // ---------- 渲染：爬取 ----------
  function updateCrawlControls() {
    $("btn-crawl-start").disabled = !!lastCrawl.running || !settingsLoaded || starting || savingSource || savingGuestMode || !!storageSaving;
    $("btn-crawl-once").disabled = $("btn-crawl-start").disabled;
    $("btn-save-source").disabled = !settingsLoaded || savingSource || starting;
    const locked = lastCrawl.running && lastCrawl.platforms?.includes(source.platform);
    $("input-guest-mode").disabled = !settingsLoaded || savingGuestMode || starting || locked;
    $("btn-save-source").disabled ||= !!locked;
    $("btn-save-settings").disabled = !settingsLoaded || starting || !!lastCrawl.running;
    for (const el of $("platform-fields").querySelectorAll("input, select")) el.disabled = !settingsLoaded || !!locked;
    if (locked) {
      $("btn-login-start").disabled = true;
      $("btn-logout").disabled = true;
    }
  }

  function updateStorageControls() {
    const disabled = !settingsLoaded || !!storageSaving;
    $("input-storage-root").disabled = disabled;
    $("btn-save-path").disabled = disabled;
    $("btn-pick-dir").disabled = disabled;
    updateCrawlControls();
  }

  function renderCrawl(crawl) {
    crawl = crawl || {};
    const previous = lastCrawl;
    lastCrawl = crawl;
    const platforms = crawl.platforms || [];
    const selected = platforms.includes(source.platform);
    const running = !!crawl.running && selected;
    const otherRunning = !!crawl.running && !selected;
    source.markRunning(crawl.running ? platforms : []);
    const notice = $("other-platform-job");
    notice.hidden = !otherRunning;
    notice.textContent = otherRunning ? platforms.map(platformName).join("、") + " 的采集正在运行" : "";
    updateCrawlControls();
    $("btn-crawl-start").textContent = running ? "任务进行中…" : "开始爬取";
    $("btn-crawl-once").hidden = !!running;
    $("btn-scan-now").hidden = !running || !crawl.next_cycle_at || crawl.stopping;
    $("btn-crawl-stop").disabled = !crawl.running || crawl.stopping;
    $("btn-crawl-stop").textContent = crawl.stopping ? "停止中…" : otherRunning ? "停止 " + platforms.map(platformName).join("、") : "停止";
    const current = selected ? crawl : {};
    updateTrend(current);
    updateActivity(current.recent);
    if ((current.kept_total || current.updated_total) && (current.kept_total !== previous.kept_total ||
        current.updated_total !== previous.updated_total || current.started_at !== previous.started_at)) {
      library.changed();
    }

    const progress = $("crawl-progress");
    const next = current.next_cycle_at ? new Date(current.next_cycle_at * 1000).toLocaleTimeString() : "";
    progress.textContent = current.stopping ? "正在结束当前操作…" : current.current ||
      (next && current.retry ? "网络中断 · 第 " + current.retry + " / 3 次重试将在 " + next + " 开始" :
        next ? (current.matched === 0 ? "本轮没有匹配的主题" : "本轮完成") + " · 下次搜索 " + next :
        running ? "正在准备采集…" : current.started_at ?
          current.once && !current.last_error && current.completed ? "本轮采集完成" : "任务已结束" : "选择来源后点击开始爬取");
    const items = [
      ["状态", running ? "运行中" : "已停止"],
      ["轮次", current.cycles || 0],
      ["已采集", current.kept_total || 0],
      ["已剪枝", current.pruned_total || 0],
      ["本轮发现", current.discovered || 0],
      ["标题匹配", current.matched || 0],
      ["已去重", current.duplicates || 0],
      ["处理失败", current.failed || 0],
      ["追更次数", current.updated_total || 0],
      ["补入回复", current.added_replies || 0],
      ["本轮待处理", running && !next ? current.remaining || 0 : "—"],
      ["最近一轮", fmtUnix(current.last_cycle_at)],
    ];
    const box = $("crawl-stats");
    box.innerHTML = "";
    for (const [label, value] of items) {
      const cell = document.createElement("div");
      cell.className = "stat";
      const k = document.createElement("span");
      k.className = "stat-label";
      k.textContent = label;
      const v = document.createElement("span");
      v.className = "stat-value";
      v.textContent = String(value);
      cell.appendChild(k);
      cell.appendChild(v);
      box.appendChild(cell);
    }

    const errBox = $("crawl-error");
    const error = crawl.platform_errors?.[source.platform] || (selected && platforms.length === 1 ? crawl.last_error : "");
    if (error) {
      errBox.textContent = error;
      errBox.classList.remove("hidden");
    } else {
      errBox.textContent = "";
      errBox.classList.add("hidden");
    }
  }

  // ---------- 渲染：设置 ----------
  async function loadSettings() {
    try {
      const res = await api("/api/settings");
      const s = res.settings || {};
      savedStorageRoot = s.storage_root || "storage";
      $("input-storage-root").value = savedStorageRoot;
      $("input-interval").value = (s.crawl && s.crawl.interval_seconds) || 120;
      $("input-batch").value = (s.crawl && s.crawl.max_threads_per_cycle) || 20;
      source.load(s);
      persistedSources = s;
      $("input-keywords").value = ((s.filters && s.filters.skip_keywords) || []).join("\n");
      $("input-keyword-threshold").value = s.filters?.min_keyword_hits ?? 3;
      $("input-pages").value = s.crawl?.pages_per_scan ?? 1;
      $("input-images").value = s.ocr?.max_images_per_thread ?? 100;
      showSession();
      $("resolved-storage").textContent = "当前生效路径：" + (res.resolved_storage_root || "—");
      settingsLoaded = true;
      updateStorageControls();
    } catch (err) {
      $("settings-msg").textContent = "读取设置失败：" + err.message;
    }
  }

  async function saveCurrentSource(platform = source.platform) {
    const values = source.read(platform);
    if (!values) return false;
    const saved = persistedSources[platform] || {};
    if (!Object.entries(values).every(([key, value]) => saved[key] === value)) {
      persistedSources[platform] = (await api("/api/settings", { method: "PUT", body: { [platform]: values } })).settings[platform];
    }
    return true;
  }

  async function saveGuestMode() {
    const checkbox = $("input-guest-mode");
    const guestMode = checkbox.checked;
    const platform = source.platform;
    const status = $("guest-mode-msg");
    savingGuestMode = true;
    status.textContent = "保存中…";
    updateCrawlControls();
    try {
      const result = await api("/api/settings", { method: "PUT", body: { [platform]: { guest_mode: guestMode } } });
      persistedSources[platform] = result.settings[platform];
      if (platform === source.platform) showSession();
    } catch (err) {
      if (platform !== source.platform) return;
      checkbox.checked = !guestMode;
      status.textContent = "保存失败：" + err.message;
    } finally {
      savingGuestMode = false;
      updateCrawlControls();
    }
  }

  function saveStoragePath() {
    if (storageSaving) return storageSaving;
    const input = $("input-storage-root");
    const storageRoot = input.value.trim();
    const status = $("storage-msg");
    if (!storageRoot) {
      status.textContent = "采集路径不能为空";
      return false;
    }
    if (storageRoot === savedStorageRoot) {
      input.value = savedStorageRoot;
      status.textContent = "路径已保存";
      return true;
    }
    status.textContent = "正在保存路径…";
    storageSaving = api("/api/settings", { method: "PUT", body: JSON.stringify({ storage_root: storageRoot }) })
      .then((res) => {
        savedStorageRoot = res.settings.storage_root;
        input.value = savedStorageRoot;
        $("resolved-storage").textContent = "当前生效路径：" + res.resolved_storage_root;
        status.textContent = "路径已保存";
        library.select(source.platform);
        window.dispatchEvent(new Event("monitor-storage-changed"));
        return true;
      })
      .catch((err) => {
        status.textContent = "路径保存失败：" + err.message;
        return false;
      })
      .finally(() => {
        storageSaving = null;
        updateStorageControls();
      });
    updateStorageControls();
    return storageSaving;
  }

  async function saveSettings(platform = source.platform, forStart = false) {
    for (const input of $("card-settings").querySelectorAll("input[type=number]")) {
      if (!input.value || !input.reportValidity()) throw new Error("请检查通用采集设置的数值");
    }
    const values = source.read(platform);
    if (!values) return;
    const keywords = $("input-keywords")
      .value.split(/\r?\n/)
      .map((x) => x.trim())
      .filter(Boolean);
    const patch = {
      [platform]: values,
      crawl: {
        interval_seconds: Number($("input-interval").value),
        max_threads_per_cycle: Number($("input-batch").value),
        pages_per_scan: Number($("input-pages").value),
      },
      ocr: { max_images_per_thread: Number($("input-images").value) },
      filters: { enabled: true, skip_keywords: keywords, min_keyword_hits: Number($("input-keyword-threshold").value) },
    };
    $("btn-save-settings").disabled = true;
    try {
      const pathSaved = await saveStoragePath();
      const result = await api("/api/settings", { method: "PUT", body: patch });
      persistedSources[platform] = result.settings[platform];
      if (!pathSaved) {
        $("settings-msg").textContent = "采集和剪枝设置已保存，采集路径保存失败";
        return;
      }
      $("settings-msg").textContent = "已保存 " + new Date().toLocaleTimeString();
      return true;
    } catch (err) {
      $("settings-msg").textContent = "保存失败：" + err.message;
      if (forStart) throw err;
    } finally {
      $("btn-save-settings").disabled = false;
    }
  }

  // ---------- 轮询 ----------
  async function refreshStatus() {
    const ticket = ++statusRequest;
    try {
      const st = await api("/api/status");
      if (ticket !== statusRequest) return;
      setPill($("backend-pill"), "后端已连接", "pill-ok");
      const platforms = platformsStatus = st.platforms || {};
      if (platforms[source.platform]) renderLogin(platforms[source.platform].login || {});
      renderCrawl(st.crawl || {});
      if (!settingsLoaded) await loadSettings();
    } catch (err) {
      setPill($("backend-pill"), "后端未连接", "pill-err");
    }
  }

  // ---------- 事件绑定 ----------
  function bindEvents() {
    $("btn-login-start").addEventListener("click", async () => {
      const platform = source.platform;
      try {
        const res = await api(`/api/login/${platform}/start`, { method: "POST" });
        if (platform === source.platform) renderLogin(res.login || {});
      } catch (err) {
        $("login-status").textContent = "唤起登录失败：" + err.message;
      }
    });

    $("btn-logout").addEventListener("click", async () => {
      const platform = source.platform;
      try {
        const res = await api(`/api/login/${platform}/logout`, { method: "POST" });
        if (platform === source.platform) renderLogin(res.login || {});
      } catch (err) {
        $("login-status").textContent = "退出登录失败：" + err.message;
      }
    });

    $("btn-crawl-start").addEventListener("click", () => start(false));
    $("btn-crawl-once").addEventListener("click", () => start(true));
    async function start(once) {
      const platform = source.platform;
      starting = true;
      updateCrawlControls();
      try {
        $("source-message").textContent = "";
        if (!await saveSettings(platform, true)) return;
        const res = await api("/api/crawl/start?platform=" + platform + "&once=" + once, { method: "POST" });
        statusRequest++;
        renderCrawl(res.crawl || {});
      } catch (err) {
        if (platform === source.platform) {
          $("source-message").textContent = "启动失败：" + err.message;
        }
      } finally {
        starting = false;
        updateCrawlControls();
      }
    }

    for (const [id, action] of [["btn-crawl-stop", "stop"], ["btn-scan-now", "scan-now"]]) {
      $(id).addEventListener("click", async () => {
        $(id).disabled = true;
        try {
          const res = await api("/api/crawl/" + action, { method: "POST" });
          statusRequest++;
          renderCrawl(res.crawl || {});
        } catch (err) {
          $("crawl-error").textContent = err.message;
          $("crawl-error").classList.remove("hidden");
        } finally {
          if (action === "scan-now") $(id).disabled = false;
        }
      });
    }

    $("btn-save-settings").addEventListener("click", () => saveSettings().catch(err => {
      $("settings-msg").textContent = err.message;
    }));
    if (window.desktop?.openStorage) {
      $("open-storage").hidden = false;
      $("open-storage").onclick = async () => {
        const error = await window.desktop.openStorage();
        if (error) $("data-count").textContent = error;
      };
    }
    $("btn-save-source").addEventListener("click", async () => {
      const platform = source.platform;
      savingSource = true;
      updateCrawlControls();
      try {
        if (await saveCurrentSource(platform) && platform === source.platform) $("source-message").textContent = "来源已保存";
      } catch (err) {
        if (platform === source.platform) $("source-message").textContent = "保存失败：" + err.message;
      } finally {
        savingSource = false;
        updateCrawlControls();
      }
    });
    $("btn-save-path").addEventListener("click", saveStoragePath);
    $("input-storage-root").addEventListener("change", saveStoragePath);
    $("input-storage-root").addEventListener("keydown", (event) => {
      if (event.key === "Enter") saveStoragePath();
    });
    $("input-guest-mode").addEventListener("change", saveGuestMode);

    const pickBtn = $("btn-pick-dir");
    if (window.desktop && typeof window.desktop.pickDirectory === "function") {
      pickBtn.classList.remove("hidden");
      pickBtn.addEventListener("click", async () => {
        const picked = await window.desktop.pickDirectory();
        if (picked) {
          $("input-storage-root").value = picked;
          await saveStoragePath();
        }
      });
    }
  }

  bindEvents();
  library.select(source.platform);
  refreshStatus();
  setInterval(refreshStatus, 1000);
}
