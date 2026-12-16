export const platforms = [
  { id: "github", label: "GitHub", mark: "GH", tone: "graphite" },
  { id: "rednote", label: "小红书", mark: "红", tone: "rose" },
  { id: "douyin", label: "抖音", mark: "抖", tone: "violet" },
  { id: "weibo", label: "微博", mark: "微", tone: "amber" },
];

export const exampleQuery = {
  alias: "青岚",
  interests: "开源、摄影",
  organization: "",
  field: "",
  age: "",
  education: "",
  platforms: ["github", "rednote", "douyin", "weibo"],
};

const sampleRows = [
  ["github", "qinglan-lab", "青岚实验室", "用 Python 做小工具，记录开源项目的实现过程。", "青岚", "开源 软件 摄影", "松桥实验室", "软件开发", 18, 126],
  ["rednote", "qinglan-camera", "青岚拍片", "胶片与城市散步，偶尔记录开源修图工具。", "青岚", "摄影 开源 城市", "北岸影社", "摄影", 32, 1480],
  ["douyin", "qinglan-walks", "和青岚散步", "城市漫步的短视频和街头摄影。", "青岚", "摄影 城市", "北岸影社", "影像制作", 24, 862],
  ["weibo", "notes-by-qinglan", "青岚笔记", "分享摄影器材、底片和周末观察。", "青岚", "摄影 写作", "松桥工作室", "内容创作", 53, 594],
  ["github", "qinglan-ui", "青岚界面笔记", "保存界面草稿和设计系统练习。", "青岚", "开源 设计", "松桥实验室", "界面设计", 11, 74],
  ["rednote", "lan-on-film", "阿岚的底片", "周末拍胶片，整理扫街路线。", "岚 青岚", "摄影 旅行", "岸线影社", "影像制作", 45, 960],
  ["github", "lan-tools", "岚途工具箱", "整理自动化脚本与小型命令行应用。", "岚途", "开源 软件", "松桥实验室", "软件开发", 29, 257],
  ["douyin", "camera-at-six", "六点相机", "下班路上的街景和器材记录。", "六点", "摄影 城市", "北岸影社", "摄影", 14, 771],
  ["weibo", "moss-camera", "苔色相机", "记录小公园、旧车站和周末市集。", "苔色", "摄影 城市", "北岸影社", "摄影", 31, 315],
  ["github", "maple-source", "枫树源码", "读开源项目，分享笔记和练习。", "枫树", "开源 软件", "枫树实验室", "软件开发", 9, 112],
  ["rednote", "small-corner", "窗边小角", "关于咖啡和室内布置。", "窗边", "家居 咖啡", "窗边设计", "室内设计", 16, 471],
  ["weibo", "blue-hour", "蓝调时刻", "每周读书和展览随记。", "蓝调", "阅读 写作", "蓝调读书社", "出版", 22, 338],
  ["github", "quiet-lint", "静禾代码", "写前端可访问性和代码检查工具。", "静禾", "开源 设计", "松桥实验室", "软件开发", 17, 88],
  ["douyin", "lan-cafe", "兰舟咖啡", "分享手冲手法与豆单。", "兰舟", "咖啡 美食", "南帆咖啡", "餐饮", 17, 297],
];

export const sampleAccounts = sampleRows.map(([platform, handle, name, bio, aliases, tags, organization, field, count, followers], index) => ({
  id: "sample-" + (index + 1), platform, handle, name, bio, aliases, tags, organization, field,
  age: ["18–24", "25–34", "35–44"][index % 3], education: ["本科", "硕士", "专科"][index % 3],
  stats: [{ label: platform === "github" ? "公开仓库" : "公开作品", value: count }, { label: "关注者", value: followers }],
  source: "示例数据",
}));

// 这些相互关注和讨论记录只来自工作台的虚构数据集。
export const sampleRelations = [
  { id: "peer-1", cluster: "wood", platform: "github", handle: "woodgrain-dev", name: "木纹", note: "示例项目评审", sources: { "sample-1": 18, "sample-5": 8 } },
  { id: "peer-2", cluster: "wood", platform: "weibo", handle: "woodgrain-notes", name: "木纹笔记", note: "示例互相关注和项目讨论", sources: { "sample-1": 9, "sample-4": 7 } },
  { id: "peer-3", cluster: "silver", platform: "rednote", handle: "silver-film", name: "银叶胶卷", note: "示例摄影小组讨论", sources: { "sample-2": 20, "sample-6": 6 } },
  { id: "peer-4", cluster: "silver", platform: "douyin", handle: "silver-walk", name: "银叶扫街", note: "示例合拍与公开评论", sources: { "sample-2": 10, "sample-3": 12 } },
  { id: "peer-5", cluster: "tide", platform: "weibo", handle: "morning-tide", name: "早潮", note: "示例公开话题交流", sources: { "sample-1": 6, "sample-4": 10, "sample-9": 5 } },
];
