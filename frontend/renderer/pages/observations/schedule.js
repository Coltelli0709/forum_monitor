import { api } from "../../shared/api.js";

export function mountSchedule(root, endpoint, onResult) {
  const panel = document.createElement("section");
  panel.className = "observation-schedule";
  panel.innerHTML = `<div class="row gap">
    <label>定时复查<select aria-label="复查间隔">
      <option value="15">每 15 分钟</option>
      <option value="30">每 30 分钟</option>
      <option selected value="60">每小时</option>
      <option value="180">每 3 小时</option>
      <option value="360">每 6 小时</option>
      <option value="1440">每 24 小时</option></select></label>
    <button type="button" class="btn ghost" data-arm>按所选记录开启</button>
    <button type="button" class="btn ghost" data-trigger hidden>立即复查</button>
    <button type="button" class="btn danger" data-disarm hidden>停止复查</button>
    </div>
    <p class="muted">沿用所选历史条件，保持天数不变，截止日随当天滚动。退出程序或切换保存路径即停止。</p>
    <p class="muted" role="status" data-note></p>`;
  root.querySelector(".observation-history").after(panel);
  const interval = panel.querySelector("select");
  const arm = panel.querySelector("[data-arm]");
  const trigger = panel.querySelector("[data-trigger]");
  const disarm = panel.querySelector("[data-disarm]");
  const note = panel.querySelector("[data-note]");
  const history = root.querySelector("[data-history]");
  const url = endpoint + "/schedule";
  let last = "";
  let version = 0;
  let timer;
  let state = {};
  let pending = false;

  function paint() {
    const {active, running, minutes, label, days, next_at, runs} = state;
    panel.hidden = !history.value && !active && !running && !state.note;
    interval.disabled = pending || active || running;
    if (active) interval.value = String(minutes);
    arm.hidden = !!active;
    arm.disabled = pending || running || !history.value || history.disabled;
    trigger.hidden = disarm.hidden = !active;
    trigger.disabled = pending || running;
    disarm.disabled = pending;
    const parts = active ? ["基于 "+label+" 的条件", "近 "+days+" 天", "已复查 "+runs+" 次"] : [];
    if (running && !active) parts.push("正在结束本轮请求");
    if (state.note) parts.push(state.note);
    if (active && next_at) parts.push("下次 "+new Date(next_at*1000).toLocaleString());
    note.textContent = parts.join(" · ");
  }

  async function refresh(action, body) {
    const stamp = ++version;
    clearTimeout(timer);
    pending = !!action;
    paint();
    let retry = false;
    try {
      const result = await api(url + (action || ""), action === undefined ? {} : {method:"POST",body});
      if (version !== stamp) return;
      state = result;
      if (state.last_id && last !== state.last_id) {
        last = state.last_id;
        onResult();
      }
    } catch (error) {
      if (version !== stamp) return;
      retry = action === undefined;
      state = {...state,note:error.message};
    } finally {
      if (version === stamp) {
        pending = false;
        paint();
        if (state.active || state.running || retry) {
          timer = setTimeout(() => refresh(),state.running ? 1200 : 5000);
        }
      }
    }
  }
  arm.onclick = () => refresh("",{identifier:history.value,minutes:Number(interval.value)});
  trigger.onclick = () => refresh("/now");
  disarm.onclick = () => refresh("/stop");
  window.addEventListener("monitor-storage-changed", () => { last=""; refresh(); });
  new MutationObserver(paint).observe(history,{childList:true,attributes:true});
  refresh();
}
