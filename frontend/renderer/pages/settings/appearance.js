import { api } from "../../shared/api.js";
import { applyAppearance, defaultAppearance, isFontSize } from "../../shared/theme.js";

export function mountAppearance(form) {
  const colorInputs = [...form.querySelectorAll('input[type="color"]')];
  const slider = form.querySelector("#appearance-font-slider");
  const number = form.querySelector("#appearance-font-size");
  const controls = form.querySelector("#appearance-controls");
  const status = form.querySelector("#appearance-status");
  let draft = { ...defaultAppearance };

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
  }

  for (const input of colorInputs) {
    input.addEventListener("input", () => {
      const typed = number.value;
      preview({ ...draft, [input.name]: input.value });
      if (!isFontSize(Number(typed))) {
        number.value = typed;
        message("请输入 12–24 之间的整数像素", true);
      } else {
        message("预览已更新");
      }
    });
  }

  slider.addEventListener("input", () => {
    preview({ ...draft, font_size_px: slider.valueAsNumber });
    message("预览已更新");
  });
  number.addEventListener("input", () => {
    if (!isFontSize(number.valueAsNumber)) {
      message("请输入 12–24 之间的整数像素", true);
      return;
    }
    preview({ ...draft, font_size_px: number.valueAsNumber });
    message("预览已更新");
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
