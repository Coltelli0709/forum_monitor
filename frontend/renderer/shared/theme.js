export const defaultAppearance = Object.freeze({
  background: "#f4f6f2",
  primary: "#21694e",
  secondary: "#132a21",
  font_size_px: 14,
});

const palette = { background: "--bg", primary: "--primary", secondary: "--secondary" };
const colorPattern = /^#[\da-f]{6}$/i;

export function isFontSize(value) {
  return Number.isInteger(value) && value >= 12 && value <= 24;
}

function normalizeAppearance(values) {
  const normalized = { ...defaultAppearance };
  for (const key of Object.keys(palette)) {
    if (typeof values?.[key] === "string" && colorPattern.test(values[key])) {
      normalized[key] = values[key].toLowerCase();
    }
  }
  if (isFontSize(values?.font_size_px)) normalized.font_size_px = values.font_size_px;
  return normalized;
}

function luminance(hex) {
  const [red, green, blue] = hex.slice(1).match(/../g).map((part) => {
    const channel = Number.parseInt(part, 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

function foreground(background) {
  const light = luminance(background);
  return (light + 0.05) / 0.05 > 1.05 / (light + 0.05) ? "#000000" : "#ffffff";
}

export function applyAppearance(values) {
  const appearance = normalizeAppearance(values);
  const root = document.documentElement;
  for (const [key, property] of Object.entries(palette)) root.style.setProperty(property, appearance[key]);
  const onBackground = foreground(appearance.background);
  root.dataset.tone = onBackground === "#ffffff" ? "dark" : "light";
  root.style.setProperty("--page-ink", onBackground);
  root.style.setProperty("--primary-ink", foreground(appearance.primary));
  root.style.setProperty("--secondary-ink", foreground(appearance.secondary));
  root.style.setProperty("--font-size", appearance.font_size_px + "px");
  return appearance;
}
