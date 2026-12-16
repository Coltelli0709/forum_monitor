"""Shared browser selection for packaged and source builds."""
from pathlib import Path


def launch(pw, *, headless, args=None):
    from playwright.sync_api import Error

    channels = ["msedge", "chrome"]
    if Path(pw.chromium.executable_path).is_file():
        channels.insert(0, None)
    for channel in channels:
        try:
            return pw.chromium.launch(channel=channel, headless=headless, args=args or [], timeout=12000)
        except Error:
            continue
    raise RuntimeError("无法启动浏览器，请确认本机已安装 Microsoft Edge 或 Chrome 且允许其运行。")
