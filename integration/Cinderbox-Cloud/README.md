# 单 APK 云存档集成源码

这里是以固定 Cinderbox 0.8.1 APK 为宿主的二进制混合集成工程，不是可从零编译原 Cinderbox 的 C# 工程。它包含新增 Android/Java 页面与云进程、纯 Java 同步核心、Kotlin Steam 网络闭包、SMAPI 桥接模组及精确宿主补丁。

构建需要先按 [BUILDING.md](BUILDING.md) 准备外部工具、固定原 APK 和匹配的 SMAPI 引用。构建脚本会拒绝未知的宿主输入。公开仓库不含本地验收截图、账号记录或私钥，因此 `tools/finalize_delivery.py` 等历史交付审计工具不能在 fresh clone 中凭空重建原设备证据。

模块：

- `cloud-android/src`：原 LauncherActivity 内的第四个 AndroidX Fragment 页面、IPC、独立 `:cloud` 进程、队列、锁与 JobScheduler。
- `cloud-core`：内容哈希/基线比较、冲突策略、不可变快照、备份和目录事务恢复。
- `cloud-network`：Companion 提取的认证与云协议调用，固定依赖闭包和原始字节校验。
- `bridge`：仅在新包启用的 SMAPI 保存事件桥接，生成一致快照和 ready 标记后通知云进程。
- `tools`：原宿主身份、DEX hook、托管路径/更新来源及 assembly-store 补丁；本机测试和显式设备测试工具。

更新卡片使用 `Yiluo2333/Cinderbox` 的最新 Release；标签去掉前导 `v` 后须等于 Android versionName，例如 `v0.8.1-cloud.3`。每次发行只附一个 APK，其他资产可为文本校验或说明。原版本比较器按点分段整数处理，不能视为完整 SemVer；同一 cloud 版本线用 `.4`、`.5` 递增，跨主/补丁版本前需另行处理比较规则。GitHub latest 可见性不表示测试版已通过全部手机与云端验收。

发布版包名为 `com.sync.cinderbox`，原版包名为 `com.game.cinderbox`。新版标准存档目录为 `SavesCloud`，不要直接用暂存文件覆盖 live 存档。首次真实测试须先备份，使用可以用于测试的本地与云端农场，并保留原版。
