const titleSearch = { key: "title_keyword", label: "标题含任一词（用 | 分隔）", optional: true, fallback: "" };
const boards = new Map([
  [7, "艾泽拉斯议事厅"], [-7, "网事杂谈"], [-202020, "程序员职业交流"],
  [436, "消费电子 IT 新闻"], [-576177, "音乐影视"], [-8725919, "小窗视界"], [-1459709, "职场人生"],
  [-608808, "厨艺美食交流"], [-343809, "寂寞的车"], [843, "国际新闻"], [524, "漩涡书院"],
]);

const catalog = {
  nga: {
    name: "NGA", mark: "N", tone: "forest", detail: "按版块采集",
    hint: "选择常用版块或输入 fid。免登录可先试 7，网事杂谈可能要求登录。",
    fields: [{ key: "fid", id: "input-nga-fid", label: "版块 ID（fid）", type: "number", fallback: 7 }, titleSearch,
      { key: "max_reply_pages", label: "每帖最多读取页数", type: "number", min: 1, max: 50, fallback: 3 }],
  },
  tieba: {
    name: "百度贴吧", mark: "吧", tone: "blue", detail: "按吧名采集",
    hint: "填写吧名，例如「摄影」。若弹出安全验证，请在贴吧窗口中完成。",
    fields: [
      { key: "forum", label: "贴吧吧名", fallback: "摄影" }, titleSearch,
      { key: "source_mode", label: "数据来源", fallback: "public", options: { public: "公开网页", example: "本地示例" } },
      { key: "max_reply_pages", label: "最多读取回复页数", type: "number", min: 1, max: 10, fallback: 3 },
    ],
  },
  xiaohongshu: {
    name: "小红书", mark: "红", tone: "rose", detail: "公开笔记",
    hint: "自动搜索关键词。填写笔记链接时只读该篇，清空链接可恢复搜索。",
    fields: [
      { key: "keyword", label: "话题关键词", fallback: "城市徒步", optional: true },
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
    if (id === "nga") {
      const label = document.createElement("label");
      label.textContent = "常用版块";
      const select = document.createElement("select");
      select.id = "nga-boards";
      select.add(new Option("自定义 fid", ""));
      for (const [fid, name] of boards) select.add(new Option(name, String(fid)));
      const input = controls.get("fid");
      select.onchange = () => {
        if (select.value) input.value = select.value;
        else input.select();
      };
      input.oninput = () => { select.value = boards.has(input.valueAsNumber) ? input.value : ""; };
      label.appendChild(select);
      form.prepend(label);
    }
    if (id === "nga" || id === "tieba") {
      const label = document.createElement("label");
      label.className = "full follow-replies";
      const control = document.createElement("input");
      control.type = "checkbox";
      control.id = "input-" + id + "-follow";
      control.disabled = true;
      label.append(control, "追更回复", Object.assign(document.createElement("small"), {
        className: "muted", textContent: "检查扫描范围内回复数增长的帖子，仍受每帖页数限制",
      }));
      controls.set("follow_replies", control);
      form.appendChild(label);
    }
    fields.appendChild(form);
    forms.set(id, { form, controls });
  }

  function render() {
    for (const [id, button] of buttons) button.setAttribute("aria-pressed", id === active);
    for (const [id, { form }] of forms) form.hidden = id !== active;

    hint.textContent = catalog[active].hint;
    const example = active === "tieba" && forms.get(active).controls.get("source_mode").value === "example";
    login.hidden = example;
    forms.get("tieba").form.querySelector(".follow-replies").hidden = example;
    badge.textContent = example ? "本地示例" : active === "nga" ? "论坛采集" : "公开网页";
  }

  fields.addEventListener("change", render);
  render();
  return {
    get platform() { return active; },
    load(settings) {
      for (const [id, { controls }] of forms) {
        const follow = controls.get("follow_replies");
        if (follow) follow.checked = settings[id]?.follow_replies === true;
        for (const { key, fallback } of catalog[id].fields) {
          const control = controls.get(key);
          control.value = settings[id]?.[key] ?? fallback;
          control.disabled = false;
        }
      }
      forms.get("nga").controls.get("fid").oninput();
      render();
    },
    read(platform) {
      const values = {};
      if (platform === "xiaohongshu") {
        const controls = forms.get(platform).controls;
        controls.get("keyword").required = !controls.get("entry_url").value.trim();
      }
      for (const [key, control] of forms.get(platform).controls) {
        if (control.type === "checkbox") {
          values[key] = control.checked;
          continue;
        }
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
