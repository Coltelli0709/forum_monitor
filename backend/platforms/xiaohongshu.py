from backend.platforms.registry import register_adapter
from backend.platforms.social_topic import SocialTopicAdapter


@register_adapter
class XiaohongshuAdapter(SocialTopicAdapter):
    name = "xiaohongshu"
    display_name = "小红书"
    browser_platform = "rednote"
    login_url = "https://www.xiaohongshu.com/login"
    login_cookie = "web_session"
