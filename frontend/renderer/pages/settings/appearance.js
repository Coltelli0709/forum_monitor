import { api } from "../../shared/api.js";
import { applyAppearance, defaultAppearance, isFontSize } from "../../shared/theme.js";

export function mountAppearance(form) {
  const colorInputs = [...form.querySelectorAll('input[type="color"]')];
  const slider = form.querySelector("#appearance-font-slider");
  const number = form.querySelector("#appearance-font-size");
  const controls = form.querySelector("#appearance-controls");
  const status = form.querySelector("#appearance-status");
  const cornerInputs = [...form.querySelectorAll('[name="corner_style"]')];
  const height = form.querySelector("#appearance-height");
  const heightValue = form.querySelector("#appearance-height-value");
  let draft = { ...defaultAppearance };
  const ratioFormat = new Intl.NumberFormat("zh-CN", { minimumFractionDigits: 1, maximumFractionDigits: 3 });

  function message(text, error = false) {
    status.textContent = text;
    status.classList.toggle("appearance-error", error);
  }

  function preview(values) {
    draft = applyAppearance(values);
    for (const input of colorInputs) {
      input.value = draft[input.name];
      form.querySelector(`[data-hex="${input.name}"]`).textContent = input.value.toUpperCase();
    }
    number.value = draft.font_size_px;
    slider.value = draft.font_size_px;
    slider.setAttribute("aria-valuetext", draft.font_size_px + " px");
    for (const input of cornerInputs) input.checked = input.value === draft.corner_style;
    height.value = draft.control_height_ratio;
    heightValue.value = ratioFormat.format(draft.control_height_ratio) + " 倍";
    height.setAttribute("aria-valuetext", heightValue.value);
  }

  function update(patch, preserveFont = false) {
    const typed = number.value;
    preview({ ...draft, ...patch });
    if (preserveFont && !isFontSize(Number(typed))) {
      number.value = typed;
      message("请输入 12–24 之间的整数像素", true);
      return;
    }
    message("预览已更新");
  }

  for (const input of [...colorInputs, ...cornerInputs]) {
    input.addEventListener("input", () => update({ [input.name]: input.value }, true));
  }
  height.addEventListener("input", () => update({ control_height_ratio: height.valueAsNumber }, true));
  slider.addEventListener("input", () => update({ font_size_px: slider.valueAsNumber }));
  number.addEventListener("input", () => {
    if (!isFontSize(number.valueAsNumber)) {
      message("请输入 12–24 之间的整数像素", true);
      return;
    }
    update({ font_size_px: number.valueAsNumber });
  });
  form.querySelector("#appearance-reset").addEventListener("click", () => {
    preview(defaultAppearance);
    message("已预览默认外观");
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!isFontSize(number.valueAsNumber)) return;
    controls.disabled = true;
    message("正在保存…");
    try {
      const result = await api("/api/settings", { method: "PUT", body: { appearance: draft } });
      preview(result.settings.appearance);
      message("外观已保存");
    } catch (error) {
      message("保存失败，" + error.message, true);
    } finally {
      controls.disabled = false;
    }
  });

  api("/api/settings")
    .then((result) => {
      preview(result.settings.appearance);
      controls.disabled = false;
    })
    .catch((error) => message("读取外观失败，" + error.message, true));
}
