export function publicLink(value, text) {
  try {
    const url = new URL(value);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || url.port) return null;
    const link = document.createElement("a");
    link.textContent = text;
    link.href = url.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    if (typeof window.desktop?.openPublicLink === "function") {
      link.addEventListener("click", (event) => {
        event.preventDefault();
        window.desktop.openPublicLink(url.href).catch(console.error);
      });
    }
    return link;
  } catch {
    return null;
  }
}
