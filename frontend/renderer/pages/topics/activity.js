import { element } from "../../shared/dom.js";

const labels = { kept: "已保存", pruned: "已剪枝", update: "追更", error: "失败", scan: "扫描" };

export function mountActivity(panel, library) {
  const list = panel.querySelector("ol");
  let latest;
  return function render(events = []) {
    panel.hidden = !events.length;
    const key = events[0]?.time;
    if (key === latest) return;
    latest = key;
    list.replaceChildren(...events.map(event => {
      const line = element("li");
      const stamp = new Date(event.time * 1000);
      const time = element("time", stamp.toLocaleTimeString("zh-CN", { hour12: false }));
      time.dateTime = stamp.toISOString();
      const tag = element("span", labels[event.kind], "tag " + event.kind);
      const text = element(event.tid ? "button" : "span", event.message);
      if (event.tid) {
        text.type = "button";
        text.title = "查看这篇帖子";
        text.onclick = () => library.openThread(event.tid);
      }
      line.append(time, tag, text);
      return line;
    }));
  };
}
