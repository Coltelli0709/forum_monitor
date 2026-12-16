from backend.platforms.registry import register_adapter
from backend.platforms.social_topic import SocialTopicAdapter


@register_adapter
class QzoneAdapter(SocialTopicAdapter):
    name = "qzone"
    display_name = "QQ 空间"
    browser_platform = "qzone"
