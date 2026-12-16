"""QQ 空间话题的本地示例适配器。"""
from backend.platforms.examples import ExampleAdapter, ExampleFeed, ExampleTopic
from backend.platforms.registry import register_adapter


@register_adapter
class QzoneAdapter(ExampleAdapter):
    name = "qzone"
    display_name = "QQ 空间"
    feed = ExampleFeed(name, (
        ExampleTopic("活动筹备记录", "周六下午到社区活动室搬桌椅，物料和签到表放在入口的蓝色盒子里。", "签字笔和胶带已经补齐。", "journal"),
        ExampleTopic("活动拾遗", "整理了现场的照片和短视频，选图时优先保留布置过程和合照。", "可以在相册简介里补上拍摄日期。", "album"),
        ExampleTopic("下次安排", "下次想试试用分组接力的形式。结束后留半个小时给大家自由交流。", "分组名单可以和签到表一起准备。", "moment"),
    ))

    def example_query(self) -> tuple[str, str]:
        options = self.settings_store.load().get(self.name, {})
        kind = options.get("content_kind", "moment")
        label = {"journal": "日志", "album": "相册说明"}.get(kind, "动态")
        return f"{options.get('topic', '周末活动')} / {label}", kind
