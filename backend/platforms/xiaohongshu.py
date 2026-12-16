"""小红书话题的本地示例适配器。"""
from backend.platforms.examples import ExampleAdapter, ExampleFeed, ExampleTopic
from backend.platforms.registry import register_adapter


@register_adapter
class XiaohongshuAdapter(ExampleAdapter):
    name = "xiaohongshu"
    display_name = "小红书"
    feed = ExampleFeed(name, (
        ExampleTopic("周末路线实测", "从东门出发，沿河走到旧仓库，大约需要九十分钟。返程可以坐公交。", "午后光线比较柔和，桥下有一段没有树荫。", "video"),
        ExampleTopic("行前清单", "随身带水、充电宝和轻便雨衣。地图提前下载到手机。", "可以加一双备用袜子，下雨时会用得上。", "photo"),
        ExampleTopic("三个停留点", "码头、旧书店和公园观景台都可以短暂停留。每处留十五分钟。", "旧书店周一不开，出门前可以确认时间。", "photo"),
    ))

    def example_query(self) -> tuple[str, str]:
        options = self.settings_store.load().get(self.name, {})
        kind = options.get("content_kind", "all")
        label = {"photo": "图文笔记", "video": "视频笔记"}.get(kind, "全部笔记")
        return f"{options.get('keyword', '城市徒步')} / {label}", "" if kind == "all" else kind
