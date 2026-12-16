const catalog = {
  nga: {
    name: "NGA", mark: "N", tone: "forest", detail: "按版块采集",
    hint: "填写 NGA 链接中的 fid。需要登录时会打开 NGA 登录窗口。",
    fields: [{ key: "fid", id: "input-nga-fid", label: "版块 ID（fid）", type: "number", fallback: -7 }],
  },
  tieba: {
    name: "百度贴吧", mark: "吧", tone: "blue", detail: "按吧名采集",
    hint: "填写吧名，例如「摄影」。公开网页遇到站点验证时，可切换到本地示例。",
    fields: [
      { key: "forum", label: "贴吧吧名", fallback: "摄影" },
      { key: "source_mode", label: "数据来源", fallback: "public", options: { public: "公开网页", example: "本地示例" } },
      { key: "max_reply_pages", label: "最多读取回复页数", type: "number", min: 1, max: 10, fallback: 3 },
    ],
  },
  xiaohongshu: {
    name: "小红书", mark: "红", tone: "rose", detail: "公开笔记",
    hint: "按关键词搜索公开笔记，或直接填完整的笔记链接。读取受限时可使用自己在本机登录的平台会话。",
    fields: [
      { key: "keyword", label: "话题关键词", fallback: "城市徒步" },
      { key: "entry_url", label: "公开笔记链接（可选）", fallback: "", optional: true, maxLength: 1000 },
      { key: "content_kind", label: "笔记类型", fallback: "all", options: { all: "全部笔记", photo: "图文笔记", video: "视频笔记" } },
    ],
  },
  qzone: {
    name: "QQ 空间", mark: "Q", tone: "gold", detail: "按公开空间采集",
    hint: "填写公开空间地址或 QQ 号，选择要读取的内容类型。也可直接填公开日志或说说链接。",
    fields: [
      { key: "space", label: "公开空间链接或 QQ 号", fallback: "", maxLength: 1000 },
      { key: "content_kind", label: "内容类型", fallback: "moment", options: { moment: "动态", journal: "日志", album: "相册说明" } },
    ],
  },
};

export function platformName(id) {
  return catalog[id]?.name ?? id;
}

export function createSourcePicker({ nav, fields, hint, badge, login, onSelect }) {
  let active = "nga";
  const forms = new Map();
  const buttons = new Map();
  for (const [id, meta] of Object.entries(catalog)) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "platform-tile";
    button.setAttribute("aria-label", meta.name);
    button.innerHTML = `<span class="topic-platform-icon ${meta.tone}" aria-hidden="true">${meta.mark}</span><span><strong>${meta.name}</strong><small>${meta.detail}</small></span><span class="active-indicator" aria-hidden="true"></span>`;
    button.addEventListener("click", () => {
      if (id === active) return;
      active = id;
      render();
      onSelect();
    });
    nav.appendChild(button);
    buttons.set(id, button);
    const form = document.createElement("div");
    form.className = "form-grid source-fields";
    const controls = new Map();
    for (const field of meta.fields) {
      const label = document.createElement("label");
      label.textContent = field.label;
      const control = document.createElement(field.options ? "select" : "input");
      control.id = field.id ?? `input-${id}-${field.key}`;
      control.required = !field.optional;
      if (field.options) {
        for (const [value, text] of Object.entries(field.options)) control.add(new Option(text, value));
      } else if (field.type === "number") {
        control.type = "number";
        control.step = "1";
        if (field.min !== undefined) control.min = String(field.min);
        if (field.max !== undefined) control.max = String(field.max);
      } else {
        control.type = "text";
        control.maxLength = field.maxLength || 80;
      }
      control.value = field.fallback;
      control.disabled = true;
      label.appendChild(control);
      form.appendChild(label);
      controls.set(field.key, control);
    }
    fields.appendChild(form);
    forms.set(id, { form, controls });
  }

  function render() {
    for (const [id, button] of buttons) button.setAttribute("aria-pressed", id === active);
    for (const [id, { form }] of forms) form.hidden = id !== active;
    login.hidden = active === "tieba";
    login.querySelector(".guest-mode").hidden = active !== "nga";
    hint.textContent = catalog[active].hint;
    const example = active === "tieba" && forms.get(active).controls.get("source_mode").value === "example";
    badge.textContent = example ? "本地示例" : active === "nga" ? "论坛采集" : "公开网页";
  }

  fields.addEventListener("change", render);
  render();
  return {
    get platform() { return active; },
    load(settings) {
      for (const [id, { controls }] of forms) {
        for (const { key, fallback } of catalog[id].fields) {
          const control = controls.get(key);
          control.value = settings[id]?.[key] ?? fallback;
          control.disabled = false;
        }
      }
      render();
    },
    read(platform) {
      const values = {};
      for (const [key, control] of forms.get(platform).controls) {
        if (!control.reportValidity()) return null;
        values[key] = control.type === "number" ? control.valueAsNumber : control.value.trim();
      }
      return values;
    },
    markRunning(platforms) {
      for (const [id, button] of buttons) button.toggleAttribute("data-running", platforms.includes(id));
    },
  };
}
