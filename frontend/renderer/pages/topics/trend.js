const series = [
  { color: "--warn", value: (point) => point[2], width: 2, dash: [4, 4] },
  { color: "--primary", value: (point) => point[1], width: 2, dash: [] },
  { color: "--ink", value: (point) => point[1] + point[2], width: 2.5, dash: [] },
];
const amount = new Intl.NumberFormat("zh-CN");
const clock = new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
const minute = new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false });
const day = new Intl.DateTimeFormat("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });

function displayTime(timestamp, format = clock) {
  return format.format(timestamp * 1000);
}

function visibleSamples(points, minimum, end) {
  const first = points.findIndex(([at]) => at >= minimum);
  const before = first === -1 ? points.at(-1) : points[Math.max(0, first - 1)];
  const result = first === -1 ? [] : points.slice(first);
  if (result[0]?.[0] !== minimum) result.unshift([minimum, before[1], before[2]]);
  const last = result.at(-1);
  if (last[0] < end) result.push([end, last[1], last[2]]);
  return result;
}

function coordinates(width, height, size, minimum, end, peak) {
  const top = Math.ceil(size * 0.8);
  const bottom = height - Math.ceil(size * 1.9);
  const left = Math.ceil(size * 2.75 + String(peak).length * size * 0.36);
  const right = width - Math.ceil(size * 1.4);
  const duration = Math.max(end - minimum, 0.01);
  const step = Math.max(1, Math.ceil(peak / 4));
  const maxCount = Math.max(step, Math.ceil(peak / step) * step);
  return {
    top, bottom, left, right, maxCount, step,
    x: (time) => left + (time - minimum) * (right - left) / duration,
    y: (count) => bottom - count * (bottom - top) / maxCount,
  };
}

function plotGrid(context, scale, minimum, end, style, size) {
  const color = (key) => style.getPropertyValue(key).trim();
  const { top, bottom, left, right, maxCount, step, y } = scale;
  context.lineWidth = 1;
  context.strokeStyle = color("--line");
  context.fillStyle = color("--muted");
  context.textAlign = "right";
  for (let count = 0; count <= maxCount; count += step) {
    const row = y(count);
    context.beginPath();
    context.moveTo(left, row);
    context.lineTo(right, row);
    context.stroke();
    context.fillText(amount.format(count), left - 8, row + size * 0.24);
  }
  const duration = end - minimum;
  const format = duration > 3600 * 16 ? day : duration > 900 ? minute : clock;
  const divisions = Math.max(1, Math.min(4, Math.floor((right - left) / (size * 9))));
  const firstLabel = displayTime(minimum, format);
  const lastLabel = displayTime(end, format);
  const ticks = [{ x: left, label: firstLabel, alignment: "left" }];
  for (let index = 1; index < divisions; index += 1) {
    const label = displayTime(minimum + duration * index / divisions, format);
    if (label === ticks.at(-1).label || label === lastLabel) continue;
    ticks.push({ x: left + (right - left) * index / divisions, label, alignment: "center" });
  }
  if (lastLabel !== firstLabel) ticks.push({ x: right, label: lastLabel, alignment: "right" });
  for (const { x, label, alignment } of ticks) {
    context.beginPath();
    context.moveTo(x, top);
    context.lineTo(x, bottom);
    context.stroke();
    context.textAlign = alignment;
    context.fillText(label, x, bottom + size * 1.34);
  }
}

function drawSeries(context, scale, points, active, style) {
  const { x, y, top, bottom } = scale;
  const color = (key) => style.getPropertyValue(key).trim();
  if (active) {
    const at = x(active[0]);
    context.strokeStyle = color("--muted");
    context.lineWidth = 1;
    context.setLineDash([3, 4]);
    context.beginPath();
    context.moveTo(at, top);
    context.lineTo(at, bottom);
    context.stroke();
  }
  for (const line of series) {
    const tint = color(line.color);
    context.strokeStyle = tint;
    context.lineWidth = line.width;
    context.setLineDash(line.dash);
    context.beginPath();
    let priorY = y(line.value(points[0]));
    context.moveTo(x(points[0][0]), priorY);
    for (const point of points.slice(1)) {
      const at = x(point[0]);
      const countY = y(line.value(point));
      context.lineTo(at, priorY);
      context.lineTo(at, countY);
      priorY = countY;
    }
    context.stroke();
    const marker = active || points.at(-1);
    context.fillStyle = tint;
    context.beginPath();
    context.arc(x(marker[0]), y(line.value(marker)), active ? 4 : 3, 0, 2 * Math.PI);
    context.fill();
  }
  context.setLineDash([]);
}

export function mountTrend(root) {
  const body = root.querySelector("[data-trend-body]");
  const empty = root.querySelector("[data-trend-empty]");
  const period = root.querySelector("[data-trend-period]");
  const readout = root.querySelector("#crawl-trend-point");
  const ranges = [...root.querySelectorAll("[data-trend-window]")];
  const labels = Object.fromEntries([...root.querySelectorAll("[data-trend-stat]")]
    .map((label) => [label.dataset.trendStat, label]));
  const canvas = root.querySelector("canvas");
  const context = canvas.getContext("2d");
  let startedAt;
  let minimum;
  let end;
  let points = [];
  let scale;
  let windowSeconds = 0;
  let selectedTime = null;
  let crawl;

  function activePoint() {
    if (selectedTime === null) return null;
    return points.findLast(([at]) => at <= selectedTime) || points[0];
  }

  function draw() {
    const { width, height } = canvas.getBoundingClientRect();
    if (!points.length || width < 50 || height < 50 || !context) return;
    const style = getComputedStyle(root);
    const size = Number.parseFloat(style.fontSize) * 0.79;
    const dpi = window.devicePixelRatio || 1;
    const pixelWidth = Math.round(width * dpi);
    const pixelHeight = Math.round(height * dpi);
    if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
      canvas.width = pixelWidth;
      canvas.height = pixelHeight;
    }
    context.setTransform(dpi, 0, 0, dpi, 0, 0);
    context.clearRect(0, 0, width, height);
    context.font = `${size}px ${style.fontFamily}`;
    const [, kept, pruned] = points.at(-1);
    scale = coordinates(width, height, size, minimum, end, kept + pruned);
    plotGrid(context, scale, minimum, end, style, size);
    const active = activePoint();
    drawSeries(context, scale, points, active, style);
    const [time, saved, skipped] = active || points.at(-1);
    readout.textContent = `${active ? "查看" : "最新"} ${displayTime(time)} · 累计 ${amount.format(saved + skipped)} 条 · 已采集 ${amount.format(saved)} 条 · 已剪枝 ${amount.format(skipped)} 条`;
  }

  function update(status) {
    const timeline = status?.timeline?.points;
    crawl = status;
    if (startedAt !== status?.started_at) selectedTime = null;
    startedAt = status?.started_at;
    empty.hidden = !!timeline?.length;
    body.hidden = !timeline?.length;
    if (!timeline?.length) {
      period.textContent = "当前平台的本次任务";
      points = [];
      return;
    }
    const [latestAt, kept, pruned] = timeline.at(-1);
    end = Math.max(latestAt, status.finished_at ?? Date.now() / 1000);
    minimum = windowSeconds ? Math.max(startedAt, end - windowSeconds) : startedAt;
    points = visibleSamples(timeline, minimum, end);
    for (const [key, count] of Object.entries({ total: kept + pruned, kept, pruned,
      new: kept + pruned - points[0][1] - points[0][2] })) {
      labels[key].textContent = amount.format(count);
    }
    const format = new Date(startedAt * 1000).toDateString() === new Date(end * 1000).toDateString() ? clock : day;
    period.textContent = `开始 ${displayTime(startedAt, format)} · ${status.running ? "当前" : "结束"} ${displayTime(end, format)}`;
    draw();
  }

  for (const button of ranges) button.addEventListener("click", () => {
    windowSeconds = Number(button.dataset.trendWindow);
    selectedTime = null;
    for (const choice of ranges) choice.setAttribute("aria-pressed", String(choice === button));
    update(crawl);
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!scale || !points.length) return;
    const fraction = (event.offsetX - scale.left) / (scale.right - scale.left);
    selectedTime = minimum + Math.max(0, Math.min(1, fraction)) * (end - minimum);
    draw();
  });
  function clearPoint() { selectedTime = null; draw(); }
  canvas.addEventListener("pointerleave", clearPoint);
  canvas.addEventListener("blur", clearPoint);
  canvas.addEventListener("keydown", (event) => {
    if (!points.length || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const current = selectedTime === null ? points.length - 1 : points.indexOf(activePoint());
    const index = { Home: 0, End: points.length - 1, ArrowLeft: Math.max(0, current - 1),
      ArrowRight: Math.min(points.length - 1, current + 1) }[event.key];
    selectedTime = points[index][0];
    draw();
  });
  new ResizeObserver(draw).observe(canvas);
  return update;
}
