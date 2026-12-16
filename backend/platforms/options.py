"""校验新增平台保存到配置文件的来源字段。"""

_TEXT_OPTIONS = {"tieba": "forum", "xiaohongshu": "keyword", "qzone": "topic"}
_CHOICES = {
    "tieba": {"source_mode": {"public", "example"}},
    "xiaohongshu": {"content_kind": {"all", "photo", "video"}},
    "qzone": {"content_kind": {"moment", "journal", "album"}},
}


def validate_source_options(patch: dict) -> None:
    for platform in ("nga", "tieba", "xiaohongshu", "qzone"):
        options = patch.get(platform, {})
        if not isinstance(options, dict):
            raise ValueError(f"{platform} 必须是对象")
        if "follow_replies" in options and not isinstance(options["follow_replies"], bool):
            raise ValueError("追更回复必须是布尔值")
        if "guest_mode" in options and not isinstance(options["guest_mode"], bool):
            raise ValueError("免登录选项必须是布尔值")
        if "title_keyword" in options and (not isinstance(options["title_keyword"], str) or len(options["title_keyword"]) > 80):
            raise ValueError("标题关键词最多 80 字")
    for platform, text_key in _TEXT_OPTIONS.items():
        if platform not in patch:
            continue
        options = patch[platform]
        if not isinstance(options, dict):
            raise ValueError(f"{platform} 必须是对象")
        if text_key in options and not (platform == "xiaohongshu" and options.get("entry_url") and options[text_key] == ""):
            value = options[text_key]
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= 80:
                raise ValueError(f"{platform}.{text_key} 需为 1–80 个字符")
        for key, allowed in _CHOICES[platform].items():
            if key in options and (not isinstance(options[key], str) or options[key] not in allowed):
                raise ValueError(f"{platform}.{key} 的选项无效")
        link_key = {"xiaohongshu": "entry_url", "qzone": "space"}.get(platform)
        if link_key in options and (not isinstance(options[link_key], str) or len(options[link_key]) > 1000):
            raise ValueError(f"{platform}.{link_key} 需为最多 1000 字符的文本")
        if platform == "tieba" and "max_reply_pages" in options:
            pages = options["max_reply_pages"]
            if type(pages) is not int or not 1 <= pages <= 10:
                raise ValueError("贴吧回复页数需为 1–10 的整数")
