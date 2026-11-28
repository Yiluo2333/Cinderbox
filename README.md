# Cinderbox 云存档版

在 Cinderbox 0.8.1 启动器中集成 Steam 云存档的单 APK 测试分支。原底栏扩展为“首页｜模组｜更新｜存档”，保留原启动器、游戏环境和模组管理，存档页沿用原主题。包名为 `com.sync.cinderbox`，与原版并存，无需安装 Companion。

这个仓库 fork 自 [Ekyso/Cinderbox](https://github.com/Ekyso/Cinderbox)。上游提供启动器 APK 和许可声明，本分支公开的是新增的集成源码、精确二进制补丁和构建脚本；并非原启动器完整 C# 源工程。Steam 认证与传输部分改编自 [Cinderbox Companion](https://github.com/ObfuscatedVoid/Cinderbox-Companion)，保留 MIT 许可和第三方声明。

原“更新”页中的启动器卡片改为“Cinderbox 云存档版”，版本检查和发行页使用本 fork；SMAPI 来源与模组更新不变。应用包沿用此前云存档测试版的独立签名，可覆盖升级同签名的云存档测试版，与原版签名不同。

当前修复版本为 `0.8.1-cloud.4`（`113004`），针对 Steam 登录页的重复认证提示：自动恢复会话与重复进入登录页复用当前认证；明确刷新二维码时，先等待旧认证清理，再启动新请求；重开页面保留密码登录中的 Steam Guard 等待状态。已有会话和账号保护继续保留，具体构建与验收范围见 [验证记录](integration/Cinderbox-Cloud/VALIDATION.md)。

该版本已完成完整构建、认证重入离线回归和保留会话的 MuMu 覆盖安装复核。真实手机重新扫码、密码与 Guard 登录、游戏保存事件及云端完整往返仍待验收。

- 安装包和校验信息：[Releases](https://github.com/Yiluo2333/Cinderbox/releases)。安装前阅读对应版本说明；这是手机验收测试版。
- 集成源码：[integration/Cinderbox-Cloud](integration/Cinderbox-Cloud)。
- 构建前提与命令：[BUILDING.md](integration/Cinderbox-Cloud/BUILDING.md)。fresh clone 仍需准备指定工具、原版 APK 和匹配的 SMAPI 编译引用。
- 来源和许可：[ATTRIBUTION.md](integration/ATTRIBUTION.md)、原仓库 [LICENSE](LICENSE) 与 [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt)。

同步使用隔离的 `StardewValley/<desktop|mobile>/SavesCloud`，首次导入复制原 `Saves`；标准范围为农场主文件、`SaveGameInfo` 和存在的对应 `_old`，排除 QuickSave。保存完成后发布不可变快照，由私有云进程处理传输；冲突要求用户选择。不要把本地自动化测试当作手机游戏、SMAPI 保存事件和完整云端往返的验收。

仓库不包含签名私钥、密码、Steam 会话、二维码、用户存档、游戏文件、原 APK、设备截图或本地账号日志。本分支已发布 APK 的签名与开发者自行生成的密钥不同；新生成的开发密钥不能覆盖已安装的发布签名包。

> **免责声明**：这是独立社区项目，与 ConcernedApe、Chucklefish、Steam 或 Cinderbox 上游开发者没有隶属关系或背书。Stardew Valley 由 ConcernedApe 开发和发行；运行需要合法拥有的游戏。本仓库不提供任何游戏资产。
