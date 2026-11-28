# Cinderbox 云存档版

在 Cinderbox 0.8.1 启动器中集成 Steam 云存档的单 APK 测试分支。原底栏扩展为“首页｜模组｜更新｜存档”，保留原启动器、游戏环境和模组管理，存档页沿用原主题。包名为 `com.sync.cinderbox`，与原版并存，无需安装 Companion。

这个仓库 fork 自 [Ekyso/Cinderbox](https://github.com/Ekyso/Cinderbox)。上游提供启动器 APK 和许可声明，本分支公开的是新增的集成源码、精确二进制补丁和构建脚本；并非原启动器完整 C# 源工程。Steam 认证与传输部分改编自 [Cinderbox Companion](https://github.com/ObfuscatedVoid/Cinderbox-Companion)，保留 MIT 许可和第三方声明。

原“更新”页中的启动器卡片改为“Cinderbox 云存档版”，版本检查和发行页使用本 fork；SMAPI 来源与模组更新不变。应用包沿用此前云存档测试版的独立签名，可覆盖升级同签名的云存档测试版，与原版签名不同。

当前修复版本为 `0.8.1-cloud.5`（`113005`），修复账号密码登录在 Steam 手机端批准后未继续的问题。登录入口分为“二维码”“账号密码 + Approve”“账号密码 + Guard”，打开和选择方式只导航，点击开始按钮才认证。重新打开并选择相同方式，可接续当前仍有效的验证挑战；打开或选择本身不启动认证。Approve 严格使用手机确认并自动轮询批准结果；Guard 优先设备验证码，再用可用的邮箱验证码，不支持的方式明确报错。改用验证码须返回选择 Guard；同方式已有有效挑战可接续，否则需重新提交账号密码。当前 Guard 请求可在重开页面后恢复，验证提交被拒绝时显示准确错误。最终 APK 已完成完整构建、源码绑定、验签和独立静态检查，具体校验和验收范围见 [验证记录](integration/Cinderbox-Cloud/VALIDATION.md)。

本轮 40 项 Python 测试、认证器与 NetworkFacade 模拟依赖回归及本机运行时回归通过；MuMu 最终覆盖安装确认同签名升级、原版共存、无需 Companion 及四项底栏，三次重开后各浏览三种登录子页的 9 次导航检查通过。这些检查保留已有会话，没有重新登录或发起二维码/验证码认证，真实手机的二维码、密码 + Approve、密码 + Guard、游戏保存事件及云端完整往返均仍待验收。cloud.4 历史结果在验证记录中保留，不作为 cloud.5 通过的证据。

- 安装包和校验信息：[Releases](https://github.com/Yiluo2333/Cinderbox/releases)。安装前阅读对应版本说明；这是手机验收测试版。
- 集成源码：[integration/Cinderbox-Cloud](integration/Cinderbox-Cloud)。
- 构建前提与命令：[BUILDING.md](integration/Cinderbox-Cloud/BUILDING.md)。fresh clone 仍需准备指定工具、原版 APK 和匹配的 SMAPI 编译引用。
- 来源和许可：[ATTRIBUTION.md](integration/ATTRIBUTION.md)、原仓库 [LICENSE](LICENSE) 与 [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt)。

同步使用隔离的 `StardewValley/<desktop|mobile>/SavesCloud`，首次导入复制原 `Saves`；标准范围为农场主文件、`SaveGameInfo` 和存在的对应 `_old`，排除 QuickSave。保存完成后发布不可变快照，由私有云进程处理传输；冲突要求用户选择。不要把本地自动化测试当作手机游戏、SMAPI 保存事件和完整云端往返的验收。

仓库不包含签名私钥、密码、Steam 会话、二维码、用户存档、游戏文件、原 APK、设备截图或本地账号日志。本分支已发布 APK 的签名与开发者自行生成的密钥不同；新生成的开发密钥不能覆盖已安装的发布签名包。

> **免责声明**：这是独立社区项目，与 ConcernedApe、Chucklefish、Steam 或 Cinderbox 上游开发者没有隶属关系或背书。Stardew Valley 由 ConcernedApe 开发和发行；运行需要合法拥有的游戏。本仓库不提供任何游戏资产。
