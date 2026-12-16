import { api } from '../../shared/api.js';
import { createSourcePicker, platformName } from './sources.js';
import { mountTrend } from './trend.js';

export function mountTopics() {

  const $ = (id) => document.getElementById(id);
  const updateTrend = mountTrend($("crawl-trend"));

  let loginState = "idle";
  let settingsLoaded = false;
  let lastCrawl = {};
  let starting = false;
  let savingSource = false;
  let persistedSources = {};
  let savingGuestMode = false;
  let savedStorageRoot = "";
  let storageSaving = null;
  let threadListRequest = 0;
  let previewRequest = 0;

  const source = createSourcePicker({
    nav: $("topic-platforms"), fields: $("platform-fields"), hint: $("platform-hint"),
    badge: $("source-mode"), login: $("platform-login"),
    onSelect() {
      $("source-message").textContent = "";
      $("collection-heading").textContent = platformName(source.platform) + " · 已采集内容";
      $("data-count").textContent = "…";
      $("thread-list").replaceChildren();
      clearPreview();
      renderCrawl(lastCrawl);
      loadThreads();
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
    el.textContent = stateText + (login.message ? " · " + login.message : "");
    el.className =
      "status-line " + (login.logged_in ? "ok" : loginState === "pending" ? "pending" : "off");

    const pending = loginState === "pending" && !login.logged_in;
    const startBtn = $("btn-login-start");
    startBtn.disabled = pending;
    startBtn.textContent = login.logged_in ? "重新登录" : pending ? "等待窗口登录…" : "唤起窗口登录";
    $("btn-logout").disabled = !login.logged_in && !pending;
  }

  // ---------- 渲染：爬取 ----------
  function updateCrawlControls() {
    $("btn-crawl-start").disabled = !!lastCrawl.running || !settingsLoaded || starting || savingSource || savingGuestMode || !!storageSaving;
    $("btn-save-source").disabled = !settingsLoaded || savingSource || starting;
    $("input-guest-mode").disabled = !settingsLoaded || savingGuestMode;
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
    $("btn-crawl-stop").disabled = !running;
    const current = selected ? crawl : {};
    updateTrend(current);
    if (current.kept_total > 0 && (current.kept_total !== previous.kept_total || current.started_at !== previous.started_at)) {
      loadThreads();
    }

    const items = [
      ["状态", running ? "运行中" : "已停止"],
      ["轮次", current.cycles || 0],
      ["已采集", current.kept_total || 0],
      ["已剪枝", current.pruned_total || 0],
      ["最近一轮", fmtUnix(current.last_cycle_at)],
      ["当前", current.current || "—"],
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
      $("input-guest-mode").checked = s.nga?.guest_mode === true;
      $("resolved-storage").textContent = "当前生效路径：" + (res.resolved_storage_root || "—");
      settingsLoaded = true;
      updateStorageControls();
    } catch (err) {
      $("settings-msg").textContent = "读取设置失败：" + err.message;
    }
  }

  function clearPreview() {
    previewRequest += 1;
    $("thread-preview").classList.add("hidden");
    $("thread-preview").textContent = "";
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
    const status = $("guest-mode-msg");
    savingGuestMode = true;
    status.textContent = "保存中…";
    updateCrawlControls();
    try {
      await api("/api/settings", { method: "PUT", body: JSON.stringify({ nga: { guest_mode: guestMode } }) });
      status.textContent = guestMode ? "只采集访客可读取正文的帖子" : "已切换为账号采集";
    } catch (err) {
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
        clearPreview();
        loadThreads();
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

  async function saveSettings() {
    const platform = source.platform;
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
      },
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
    } catch (err) {
      $("settings-msg").textContent = "保存失败：" + err.message;
    } finally {
      $("btn-save-settings").disabled = false;
    }
  }

  // ---------- 渲染：数据 ----------
  async function loadThreads() {
    const request = ++threadListRequest;
    try {
      const res = await api("/api/data/threads?platform=" + source.platform + "&limit=50");
      if (request !== threadListRequest) return;
      const rows = res.threads || [];
      $("data-count").textContent = (res.total || 0) + " 条";
      const box = $("thread-list");
      box.innerHTML = "";
      if (!rows.length) {
        const empty = document.createElement("div");
        empty.className = "empty";
        empty.textContent = "暂无已采集帖子";
        box.appendChild(empty);
        return;
      }
      for (const row of rows) {
        const item = document.createElement("div");
        item.className = "thread-item";

        const title = document.createElement("div");
        title.className = "thread-title";
        title.textContent = row.subject || "tid " + row.tid;

        const meta = document.createElement("div");
        meta.className = "thread-meta";
        const origin = row.source_kind === "example" ? "本地示例" : row.author || "未知作者";
        meta.textContent = origin + " · " + (row.kept_at || "");

        item.appendChild(title);
        item.appendChild(meta);
        item.addEventListener("click", () => previewThread(row.tid));
        box.appendChild(item);
      }
    } catch (err) {
      if (request !== threadListRequest) return;
      const box = $("thread-list");
      box.innerHTML = "";
      const empty = document.createElement("div");
      empty.className = "empty";
      empty.textContent = "读取失败：" + err.message;
      box.appendChild(empty);
    }
  }

  async function previewThread(tid) {
    const request = ++previewRequest;
    const pre = $("thread-preview");
    try {
      const res = await api("/api/data/threads/" + tid + "?platform=" + source.platform);
      if (request !== previewRequest) return;
      pre.textContent = res.markdown || "";
      pre.classList.remove("hidden");
      pre.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (err) {
      if (request !== previewRequest) return;
      pre.textContent = "读取失败：" + err.message;
      pre.classList.remove("hidden");
    }
  }

  // ---------- 轮询 ----------
  async function refreshStatus() {
    try {
      const st = await api("/api/status");
      setPill($("backend-pill"), "后端已连接", "pill-ok");
      const platforms = st.platforms || {};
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

    $("btn-crawl-start").addEventListener("click", async () => {
      const platform = source.platform;
      starting = true;
      updateCrawlControls();
      try {
        if (!await saveCurrentSource(platform)) return;
        const res = await api("/api/crawl/start?platform=" + platform, { method: "POST" });
        renderCrawl(res.crawl || {});
      } catch (err) {
        if (platform === source.platform) {
          $("source-message").textContent = "启动失败：" + err.message;
        }
      } finally {
        starting = false;
        updateCrawlControls();
      }
    });

    $("btn-crawl-stop").addEventListener("click", async () => {
      try {
        const res = await api("/api/crawl/stop", { method: "POST" });
        renderCrawl(res.crawl || {});
      } catch (err) {
        $("crawl-error").textContent = "停止失败：" + err.message;
        $("crawl-error").classList.remove("hidden");
      }
    });

    $("btn-save-settings").addEventListener("click", saveSettings);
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
    $("btn-refresh-data").addEventListener("click", loadThreads);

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
  $("collection-heading").textContent = platformName(source.platform) + " · 已采集内容";
  refreshStatus();
  loadThreads();
  setInterval(refreshStatus, 3000);
  setInterval(loadThreads, 10000);
}
