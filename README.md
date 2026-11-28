# Cinderbox 云存档版

在 Cinderbox 0.8.1 启动器中集成 Steam 云存档的单 APK 测试分支。原底栏扩展为“首页｜模组｜更新｜存档”，保留原启动器、游戏环境和模组管理，存档页使用真实宿主主题与统一排版，当前 MuMu 主题一致性已检查，真机仍待验收。包名为 `com.sync.cinderbox`，与原版并存，无需安装 Companion。

这个仓库 fork 自 [Ekyso/Cinderbox](https://github.com/Ekyso/Cinderbox)。上游提供启动器 APK 和许可声明，本分支公开的是新增的集成源码、精确二进制补丁和构建脚本；并非原启动器完整 C# 源工程。Steam 认证与传输部分改编自 [Cinderbox Companion](https://github.com/ObfuscatedVoid/Cinderbox-Companion)，保留 MIT 许可和第三方声明。

原“更新”页中的启动器卡片改为“Cinderbox 云存档版”，版本检查和发行页使用本 fork；SMAPI 来源与模组更新不变。应用包沿用此前云存档测试版的独立签名，可覆盖升级同签名的云存档测试版，与原版签名不同。

本轮交付的宿主风格测试 APK 为 `0.8.1-cloud.6`（`113006`）。存档页已改用真实宿主主题，统一圆角卡片、胶囊按钮与排版，保留登录、同步及六类只读内容功能。2026-11-29 新包完整构建、签名、ZIP 对齐及 10 项独立 APK 静态检查通过；74,234,301 字节，SHA256：`71170648b89808e2452a4beccdf777717dee37afabdd4072911e0c7a031df5e6`。新包主设备 UI、宿主风格、窄屏、前台准备窗口与 Python 41 项均已通过本轮对应检查，公开发布与下载校验单独记录于本机发布证据；旧 b5b7 候选已替换并冻结 415 个文件，其历史结果不作为新包证明，详见 [验证记录](integration/Cinderbox-Cloud/VALIDATION.md)。

新包构建的核心 458、网络 3,531、桥接 16 条断言通过；实际生产 UI 登录夹具 21 个方法／93 条、详情/设置 38 个方法／69 条、15 个原宿主主题共 501 条断言及完整 Fragment 的 Android 35 编译通过。新包后 Python 41 项通过（97.899 秒），主设备 UI、当前 MuMu 主题的视觉一致性、窄屏与前台准备窗口检查均通过；独立工具用于核对交付，公开发布与下载校验单独记录于本机发布证据，不视为真实登录验收通过。

本轮为切后台打开 Steam 时的认证增加临时 dataSync 前台服务和有时限的唤醒锁，认证结束即释放，非认证操作不启动；约五分半是资源上限，不是保证届时登录成功，也不保证抵御强制停止或所有厂商限制。三登录方式和通俗中文说明继续保留，入口样式已按宿主主题统一，设备效果已在当前 MuMu 主题对照，首次同步账号与归属分步确认，完成后不重复按钮，高级操作标记“日常无需使用”。

新增的只读内容查看包含六个标签：农场主（含技能）、关系、动物、社区中心、博物馆、制作（含烹饪），支持本地或云端来源。云端读取只下载供解析，不写入 live 存档、不执行同步；内容与实际游戏的对应准确性仍需最终包验收。

71170648 新包的 MuMu 主设备 UI 检查通过：保留已有 Steam 会话覆盖安装，原版共存、无需 Companion、四项底栏、三个显式登录子页、“日常无需使用”高级提示、首次复制与备份提示、六类只读查看，以及独立 :cloud 进程均已核对。Saves 与 SavesCloud 文件的 SHA、大小和修改时间前后相同，未发现 FATAL。没有重新登录或认证、上传或下载存档、导入、恢复，也未进入游戏；这些结果不代表真实手机认证或云端完整往返通过。

71170648 新包在当前 MuMu 主题与首页、模组、更新逐页对照通过，背景、卡面、强调色及标题位置一致；临时 720×720 查看标签可见性通过并恢复显示配置。prepare-only smoke 在 HOME 后观察到前台服务和 WakeLock，在 10,908 毫秒观察点已释放且测试包卸载成功；只覆盖 10 秒准备窗口，不证明 330 秒认证或真实手机批准。

已替换 b5b7 候选的 MuMu 历史检查保留已有会话，只读查看前后 Saves/SavesCloud 每个文件的 SHA、大小和修改时间不变；没有重新认证或云存档写入。准备窗口 smoke 仅验证前台服务与 WakeLock 的启动，在约 10.9 秒观察点已退出并释放，不证明新包、330 秒完整时限或真实手机批准通过。

上一已发布的 cloud.5 已冻结为本地历史归档（326 个文件）。用户反馈该版可以登录，但切后台打开 Steam 时会断链，没有说明方式和设备；这不等于三种方式或真机均已通过。真实手机后台认证、游戏保存事件、云端完整往返及设备兼容继续待验收。

- 安装包和校验信息：[Releases](https://github.com/Yiluo2333/Cinderbox/releases)。安装前阅读对应版本说明；这是手机验收测试版。
- 集成源码：[integration/Cinderbox-Cloud](integration/Cinderbox-Cloud)。
- 构建前提与命令：[BUILDING.md](integration/Cinderbox-Cloud/BUILDING.md)。fresh clone 仍需准备指定工具、原版 APK 和匹配的 SMAPI 编译引用。
- 来源和许可：[ATTRIBUTION.md](integration/ATTRIBUTION.md)、原仓库 [LICENSE](LICENSE) 与 [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt)。

同步使用隔离的 `StardewValley/<desktop|mobile>/SavesCloud`，首次导入复制原 `Saves`；标准范围为农场主文件、`SaveGameInfo` 和存在的对应 `_old`，排除 QuickSave。保存完成后发布不可变快照，由私有云进程处理传输；冲突要求用户选择。不要把本地自动化测试当作手机游戏、SMAPI 保存事件和完整云端往返的验收。

仓库不包含签名私钥、密码、Steam 会话、二维码、用户存档、游戏文件、原 APK、设备截图或本地账号日志。本分支已发布 APK 的签名与开发者自行生成的密钥不同；新生成的开发密钥不能覆盖已安装的发布签名包。

> **免责声明**：这是独立社区项目，与 ConcernedApe、Chucklefish、Steam 或 Cinderbox 上游开发者没有隶属关系或背书。Stardew Valley 由 ConcernedApe 开发和发行；运行需要合法拥有的游戏。本仓库不提供任何游戏资产。
