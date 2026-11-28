# 单 APK 云存档集成源码

这里是以固定 Cinderbox 0.8.1 APK 为宿主的二进制混合集成工程，不是可从零编译原 Cinderbox 的 C# 工程。它包含新增 Android/Java 页面与云进程、纯 Java 同步核心、Kotlin Steam 网络闭包、SMAPI 桥接模组及精确宿主补丁。

构建需要先按 [BUILDING.md](BUILDING.md) 准备外部工具、固定原 APK 和匹配的 SMAPI 引用。构建脚本会拒绝未知的宿主输入。公开仓库不含本地验收截图、账号记录或私钥，因此 `tools/finalize_delivery.py` 等历史交付审计工具不能在 fresh clone 中凭空重建原设备证据。

当前修复版本为 `0.8.1-cloud.5` / versionCode `113005`。登录页分为“二维码”“账号密码 + Approve”“账号密码 + Guard”三个入口；打开页面和选择方式只导航，点击相应开始按钮才认证，不默认生成二维码。重新打开并选择相同方式，可接续当前仍有效的验证挑战；打开或选择本身不启动认证。Approve 严格使用手机确认，在账号密码提交后自动轮询 Steam 手机端批准；Guard 优先请求设备验证码，其次为可用的邮箱验证码，不支持的方式明确错误。改用验证码须返回选择“账号密码 + Guard”；同方式已有有效挑战时可接续，否则需重新提交账号密码开始。重开页面恢复当前 Guard，离开验证状态清空旧提示；验证码或确认方式提交被拒绝时不再误报成功。已有保存会话与传输中的账号保护继续保留。最终 APK 完整构建、源码绑定、验签和独立静态检查已通过，见 [VALIDATION.md](VALIDATION.md)。

cloud.4 历史版本处理了自动恢复会话与手动登录竞争、重复扫码请求及 Guard 等待时重开页面；默认重开回放当前状态，明确刷新或新凭据先等待旧认证清理。该版完整构建和 15 个案例／61 条断言的实际 NetworkFacade 重入回归通过，MuMu 覆盖安装保留已有会话。回归使用真实协程及模拟认证依赖，未为测试退出真实账号。cloud.4 交付绑定由 `tools/finalize_login_fix.py` 负责，本地 APK、源码和证据已冻结于 `evidence/releases/cloud.4-published/`（210 个文件，不随本轮开发改写）；该历史成功结果不证明 cloud.5 通过。

cloud.5 使用独立工具 `tools/finalize_mobile_approval_fix.py` 绑定最终 APK、源码和本轮证据，不重用旧版 finalizer 成功记录。最终 APK 为 74,213,821 字节，SHA256 为 `5e3eddfdd81b9f1c0de89e757e2f087f24fa88b6666a9a6d97a577e64fda2539`；本轮 40 项 Python 测试及认证、运行时离线回归通过，MuMu 覆盖安装和三方式导航的具体范围另见验证记录。真实手机二维码、密码 + Approve、密码 + Guard、完整游戏与 SMAPI 保存事件、存档隔离、真实云端往返、故障恢复、ARM64 和 16KB 页兼容继续待验收。

模块：

- `cloud-android/src`：原 LauncherActivity 内的第四个 AndroidX Fragment 页面、IPC、独立 `:cloud` 进程、队列、锁与 JobScheduler。
- `cloud-core`：内容哈希/基线比较、冲突策略、不可变快照、备份和目录事务恢复。
- `cloud-network`：Companion 提取的认证与云协议调用，固定依赖闭包和原始字节校验。
- `bridge`：仅在新包启用的 SMAPI 保存事件桥接，生成一致快照和 ready 标记后通知云进程。
- `tools`：原宿主身份、DEX hook、托管路径/更新来源及 assembly-store 补丁；本机测试和显式设备测试工具。

更新卡片使用 `Yiluo2333/Cinderbox` 的最新 Release；标签去掉前导 `v` 后须等于 Android versionName，本轮标签为 `v0.8.1-cloud.5`，本地构建通过不等于已经发布。每次发行只附一个 APK，其他资产可为文本校验或说明。原版本比较器按点分段整数处理，不能视为完整 SemVer；同一 cloud 版本线继续用 `.6`、`.7` 递增，跨主/补丁版本前需另行处理比较规则。GitHub latest 可见性不表示测试版已通过全部手机与云端验收。

发布版包名为 `com.sync.cinderbox`，原版包名为 `com.game.cinderbox`。新版标准存档目录为 `SavesCloud`，不要直接用暂存文件覆盖 live 存档。首次真实测试须先备份，使用可以用于测试的本地与云端农场，并保留原版。
