"""平台适配层。

新增平台时：
1. 在 backend/platforms/<platform>/ 下实现 base.PlatformAdapter 的子类；
2. 用 registry.register_adapter 装饰该子类；
3. 在 registry._ensure_builtins() 中 import 它即可。
爬取引擎、清洗、OCR、输出均不感知具体平台。
"""
