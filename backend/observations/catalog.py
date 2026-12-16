from dataclasses import asdict, dataclass
from hashlib import sha256

from backend.core.io_utils import read_json, write_json
from backend.observations.web import public_url


@dataclass(frozen=True)
class Organization:
    id: str
    name: str
    size: str
    industry: str
    ownership: str
    news_url: str
    leaders_url: str = ""


# Size is a directory label used for filtering, not a live financial metric.
BUILTINS = (
    Organization("icbc", "工商银行", "超大型", "银行", "国有控股",
                 "https://www.icbc-ltd.com/ICBCLtd/",
                 "https://www.icbc-ltd.com/column/1438058326864052297.html"),
    Organization("szse", "深圳证券交易所", "大型", "证券交易", "自律管理机构",
                 "https://www.szse.cn/aboutus/index.html",
                 "https://www.szse.cn/aboutus/sse/manager/"),
    Organization("sse", "上海证券交易所", "大型", "证券交易", "自律管理机构",
                 "https://www.sse.com.cn/aboutus/mediacenter/hotandd/",
                 "https://www.sse.com.cn/aboutus/sseintroduction/manager/"),
    Organization("byd", "比亚迪", "超大型", "汽车制造", "民营控股",
                 "https://www.bydglobal.com/cn/news"),
    Organization("catl", "宁德时代", "超大型", "新能源", "民营控股",
                 "https://www.catl.com/news/", "https://www.catl.com/inverelations/"),
    Organization("huawei", "华为", "超大型", "通信设备", "民营企业",
                 "https://www.huawei.com/cn/news", "https://www.huawei.com/cn/corporate-governance"),
    Organization("pingan-trust", "平安信托", "大型", "信托", "企业控股",
                 "https://trust.pingan.com/",
                 "https://trust.pingan.com/about-us/manag-team"),
)


class OrganizationCatalog:
    def __init__(self, config_dir):
        self.path = config_dir / "organizations.json"

    def entries(self) -> list[Organization]:
        saved = read_json(self.path, default={}) or {}
        entries = {row.id: row for row in BUILTINS}
        entries.update({key: Organization(**value) for key, value in saved.items()})
        return list(entries.values())

    def save(self, fields: dict) -> Organization:
        values = {key: value.strip() for key, value in fields.items()}
        for field in ("name", "size", "industry", "ownership", "news_url"):
            if not values[field]:
                raise ValueError("请填写单位名称、体量、行业、性质和官网栏目地址")
        for field in ("news_url", "leaders_url"):
            if values[field]:
                values[field] = public_url(values[field])
        match = next((row for row in self.entries() if row.name.casefold() == values["name"].casefold()), None)
        identifier = match.id if match else "org-" + sha256(values["name"].casefold().encode()).hexdigest()[:16]
        item = Organization(id=identifier, **values)
        saved = read_json(self.path, default={}) or {}
        saved[identifier] = asdict(item)
        write_json(self.path, saved)
        return item

    def find(self, industry: str, company: str) -> list[Organization]:
        keyword = company.strip().casefold()
        return [row for row in self.entries() if (not industry or industry == row.industry)
                and (not keyword or keyword in row.name.casefold() or row.name.casefold() in keyword)]
