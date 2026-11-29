# 星露云盒：从公开源码构建

这是 Windows/PowerShell 的原 APK 混合集成构建。工具目前使用固定相对目录；不是通用 Gradle Android App 项目，也不包含原启动器的 C# 源工程。fresh clone 需要先完成以下准备，不能直接假定一条构建命令即可运行。

## 1.0.0 构建身份与验证边界

星露云盒由 **Yiluo2333** 在 `Yiluo2333/StardewCloudBox` 独立维护，仓库已脱离 GitHub fork 关系。1.0.0 的发布身份固定为 `com.sync.cinderbox` / `1.0.0` / versionCode `1000000`，应用名称为“星露云盒”，输出文件名为 `StardewCloudBox-1.0.0.apk`。发布时沿用既有云存档版签名，以便覆盖升级同签名 cloud.8 及此前版本；不卸载、不清除数据。

1.0.0 已在桥接品牌迁移后使用 `build-cloud.ps1` 完整构建，未跳过网络或桥接；构建内的签名与 ZIP 对齐检查通过，完整构建后 71 项 Python 离线测试通过（84.750 秒）；独立 APK 静态复核和视觉审计以绑定本包的本轮报告为准。产物为 74,262,973 字节，SHA256 为 `6286e3acaf5f3e7c8e88ff76ae9f06b96f073095182ed34a23475d37316adcb0`；发布证书 SHA256 保持为 `f23edc788c8677458ded1dbe93b1dd17c3743097d90c6153d698741132036611`。本页下列 cloud.8／cloud.7 及更早记录均为历史证据，不是 1.0.0 的通过统计。用户已更正 cloud.8 为能正常登录，该反馈也不能直接作为 1.0.0 或所有登录方式的验收证明。设备升级与更新链路分别记录；正式版本标识不改变 [VALIDATION.md](VALIDATION.md) 中仍待完成的真实云端、游戏／SMAPI、故障恢复与设备兼容检查。

已加入旧桥接 manifest 的品牌迁移：仅识别已知旧文件哈希，在锁保护下原子替换为内置品牌信息；自定义文件或不存在的目录直接跳过，不修改桥接 DLL、存档或账号数据。

更新检查失败的可见前缀已通过精确托管字面量补丁改为“检查星露云盒更新失败：”，保留原异常后缀和网络逻辑。

本轮 MuMu 实际覆盖升级链为“冻结 cloud.8 → 74ef 候选 → f7b 候选 → 最终 6286 包（1.0.0）”，不是重新执行 cloud.8 到最终包的单步升级。首页品牌与版本、Discord 移除、四项底栏、可滚动制作团队及署名、更新卡片与模组页品牌已核对；保留已有 Steam 会话、应用 UID、原安装时间与通知权限，Saves／SavesCloud 文件内容哈希、大小和修改时间与 cloud.8 基线一致。升级链中 desktop 与 mobile 既存桥接 manifest 均由应用迁移，最终包已复核两平台品牌信息、桥接 DLL 内容、大小和修改时间不变，未留临时文件。此轮未重新认证、操作云端传输或进入游戏，未读取私有账号数据库；主题、平台选择、账号绑定、队列及备份不能仅凭身份兼容或页面可见性全部标为通过。

本页记录本轮构建和验收；公开发布状态及下载以 [v1.0.0 Release](https://github.com/Yiluo2333/StardewCloudBox/releases/tag/v1.0.0) 为准。

## cloud.8 已发布版本历史：后台登录恢复

以下保留 cloud.8 当时的构建说明和验收边界；“本版”“本轮”“待真机验收”只指该次交付时状态。用户后续确认“第八版能正常登录了”，不能继续把该用户的 cloud.8 登录复测归为失败。该反馈不扩大为后台全部故障场景或其他验收通过；该版 APK、源码、文档与证据已冻结于本地 `evidence/releases/cloud.8-published/`。

用户确认 Redmi K70、HyperOS 3 使用最新版 cloud.7 后，切到 Steam 仍会断开，保持小窗才可登录；将省电策略设为“无限制”后也仍然断开。因此不能把通知授权或修改省电设置表述为已证实的修复，也不能据此判定系统、网络或服务中的某一项是唯一原因。用户另观察到：在 Steam 中批准时通知仍在，回到 Cinderbox 后通知消失并报断线；此先后关系尚不能确定断线或服务结束的原因。

本版为 0.8.1-cloud.8 / 113008，包名保持 com.sync.cinderbox。已加入原 AuthSession 在原认证时限内的有界连接恢复、回到页面时重发有效内存挑战、最多 32 条白名单匿名后台登录事件，以及通俗后台帮助和明确点击的应用设置／复制诊断入口。恢复不重新提交账号密码、不自动生成新二维码、不重放 Guard 验证码；显式取消、过期与拒绝仍终止。未完成挑战不持久化。打开帮助、复制诊断或返回设置都不自动登录。如已允许后台运行（例如已设为“无限制”）仍中断，帮助页提示无需反复修改同一设置，可直接复制登录诊断。

诊断不包含账号、SteamID、密码、验证码、令牌、二维码地址或存档内容，采用有界、异步的私有保存。突然被系统终止时最后几条不保证落盘，不能把缺少事件直接当作系统杀进程的证据。诊断只辅助定位，事件的记录先后也不能单独证明网络中断的原因。通知全部开启后，原登录通知卡继续隐藏，“更多”保留通知设置入口。

cloud.8 已完成未跳过网络或桥接的完整构建，验签、ZIP 对齐与独立 APK 10 项静态检查通过；APK 为 74,250,685 字节，SHA256 为 d4e330bbfad040faf8b3a65449f9a5524296a111a50c491b55fdc354c361060b，含 5 个 DEX、24,715 个类，稳定签名保持不变。本轮 Python 46 项离线测试通过；实际认证器 59 个案例／361 条断言、Facade 35 个案例／120 条、原移动批准回归 43 个案例／290 条及后台帮助 UI 35 条断言通过。这些使用合成网络、会话及 Android 夹具，不代表真实 Steam 重新登录通过。

本轮 MuMu 覆盖安装与页面观测通过：四项底栏、三种手动登录页、后台帮助、设置回返与诊断控件可用，保留已有 Steam 会话，未见进程 FATAL；Saves 与 SavesCloud 的文件内容哈希、大小和修改时间前后一致。本轮未主动发起新的真实认证或云端写入，也未进入游戏或清除数据。这只验证了所述页面流程和数据保留，不能证明 HyperOS 后台批准能够成功。

cloud.7 已发布 APK、精确提交与实际证据冻结于本地 evidence/releases/cloud.7-published/，共 462 项；cloud.6 的 455 项及 cloud.5 的 326 项归档保留。tools/finalize_cloud8.py 独立核对本轮 APK、源码、文档、新证据及旧归档；缺失或失败的报告不能以旧版结果补齐。

测试时覆盖升级同签名云存档版，保留账号、队列和存档，不卸载、不清数据。Redmi K70／HyperOS 3 实际后台批准、返回、取消与超时仍待用户真机复测；匿名诊断和模拟器结果不证明真机修好，也不代替真实云端完整往返、游戏／SMAPI／SavesCloud 隔离、物理 ARM64／16KB 页设备验收。原 MuMu MonoMod __errno_location 阻断继续保留，未证明仅由模拟器导致。

完整构建继续使用下文 build-cloud.ps1，不以 skip-network／skip-bridge 结果交付。每个认证 attempt 的恢复最多 24 次，自首次恢复起最多 180 秒，退避为 2／4／8 秒，并受原五分钟登录期限约束；父任务取消和超时不会转为重试，存在歧义的 Guard 发送需要用户重新输入。后台帮助仅在明确点击后打开本应用设置，不申请静默白名单，也不承诺绕过 HyperOS 策略。

网络产物额外完成 11 项后验源码、依赖与恢复字节码观察。原 network 构建 manifest 不保存全部 Kotlin 编译输入源哈希，不能把后验观察表述成构建时已生成的编译输入哈希清单。公开源码不包含私人设备结果、账号或签名材料；交付审计工具（含 tools/finalize_cloud8.py）依赖本地实际报告，fresh clone 不能替代或伪造设备验收。

## 1. 目录与工具

从仓库根目录看，脚本预期：

```text
integration/
  Cinderbox-Cloud/                    # 此目录
  Cinderbox-v0.8.1.apk                # 外部输入，不提交 Git
  .tools/                            # 外部工具，不提交 Git
    jdk-17.0.21.1+2/bin/
    android-sdk/
      platforms/android-35/android.jar
      build-tools/35.0.0/
      cmdline-tools/latest/lib/
      platform-tools/adb.exe          # 仅显式设备测试需要
    dotnet/dotnet.exe
    gradle-cache/caches/modules-2/files-2.1/
```

准备 Python 3.11 或更高版本（原工作环境为 3.12）、JDK 17、Android SDK Platform 35/build-tools 35.0.0，以及 .NET SDK 10（原工作环境为 10.0.404）。Android cmdline-tools 的 `latest/lib` 需包含 smali-dexlib2、Guava、failureaccess 和 jsr305，供精确 DEX 补丁编译使用。.NET 不需要 Android workload。将合法安装的工具放入这些相对目录，或自行调整脚本；仓库不附带工具运行库。

网络模块构建器会从 Maven Central 下载缺少的固定版本依赖并核验 Maven 校验文件；UI 编译器会从 Google Maven 下载固定 AndroidX/Material 编译接口，不将这套接口再次打入 APK。完整构建需要网络或预先填充的缓存。

ZXing 3.5.3 需位于上述 Gradle 缓存；可以显式运行：

```powershell
python scripts/prepare_build_inputs.py --download-zxing
```

该命令只下载固定版本 JAR/POM，核对 Maven 校验，不安装软件或接触 Steam。

## 2. 固定原 APK

官方来源：<https://github.com/Ekyso/Cinderbox/releases/download/0.8.1/Cinderbox-v0.8.1.apk>。必须是原 Cinderbox 0.8.1，SHA256：

```text
3acedfd08735c922b19ca517309161201385c9c76ea53a00e10ce9b0d4c9959b
```

在仓库根目录，选择一种方式准备：

```powershell
python scripts/prepare_build_inputs.py --apk <本地原APK路径> --extract-test-assembly
# 或明确允许从上述官方地址下载：
python scripts/prepare_build_inputs.py --download-host --extract-test-assembly
```

脚本先验证原 APK SHA256，再将输入写入被 Git 忽略的路径。`--extract-test-assembly` 只提取该宿主的 `Cinderbox.dll`、`Cinderbox.Core.dll` 供存档路径和更新来源的定点补丁测试；不提取或提供游戏文件，不上传任何二进制。已有目标内容不同则报错，保留原文件。

## 3. SMAPI 编译引用

桥接模组使用实际部署的 **SMAPI 4.5.2.5 / net10** API，不能用猜测的桌面版本替代。本仓库不附带 SMAPI 或游戏二进制。按原启动器流程合法准备运行环境后，将该实际部署目录作为显式输入：

```powershell
python scripts/prepare_build_inputs.py --smapi-directory <实际smapi-internal目录>
```

它只复制 `StardewModdingAPI.dll` 与 `SMAPI.Toolkit.CoreInterfaces.dll` 两个编译引用至忽略目录 `Cinderbox-Cloud/evidence/deployed-runtime/smapi-internal/`，打印其 SHA256，不复制游戏文件。该辅助命令不自动证明版本或 ABI 匹配；构建者仍须核对部署版本。也可以在直接构建桥接项目时指定 MSBuild 的 `SmapiDirectory`。

## 4. 构建与签名

```powershell
cd integration/Cinderbox-Cloud
.\build-cloud.ps1
```

完整构建会执行核心、网络和桥接测试，编译生产源码，生成/合并 DEX，修改固定宿主，对齐、签名并验签。最终验证不要使用 `--skip-network` 或 `--skip-bridge`。1.0.0 输出为 `dist/StardewCloudBox-1.0.0.apk` 及校验信息；这些生成目录被 Git 忽略。必须读取最终 APK 的 Manifest 核对 `com.sync.cinderbox` / `1.0.0` / `1000000`，并核对稳定发布证书，不能只凭文件名认定构建身份正确。

Manifest 补丁必须保留根级且无 maxSdkVersion 的 `android.permission.POST_NOTIFICATIONS`、既有通知频道 `cinderbox_steam_auth` 和临时登录前台服务；品牌变更不应改变认证或存档逻辑。发布安装包继续使用既有发布签名，覆盖升级保留用户数据。

通知权限相关本机回归可单独运行 python tools/test_cloud_notifications.py 和 python tools/test_cloud_manifest.py，但它们不能代替最终完整构建与已签名 APK 检查，也不能证明小米真机权限或后台登录已通过。Android 13 及以上的运行时申请应由选择登录方式页顶部或“存档 → 更多”的明确点击触发；设备复核需覆盖拒绝、允许、设置页返回及原通知频道状态；选择登录方式页的通知提示只在未开启时出现，完全开启后整卡隐藏，更多页仍保留状态与设置入口。

### cloud.7 历史构建与设备记录

以下“本轮”“当前”及统计只指 cloud.7，不作为 1.0.0 构建或设备验收证明。cloud.7 构建身份为 `com.sync.cinderbox` / `0.8.1-cloud.7` / `113007`。

cloud.7 已完成未跳过网络或桥接的完整构建，签名、ZIP 对齐及最终 APK 的 10 项独立静态检查通过。安装包为 74,234,301 字节，SHA256 为 c33e7fcaff803f735864ef4277b56489c0ae9e1ef15f2bfaf92d960e6c253128，含 5 个 DEX、24,691 个类；发布证书保持不变。这些是本地构建与静态结果，不等同于手机或真实云端验收。

cloud.7 当前生产源码的通知 helper 61 条、Fragment 50 条断言（8 个实际方法）通过；完整 cloud/core 源码对 Android 35 编译通过，共 62 个类。完整构建后 Python 44 项测试全部通过（54.525 秒）。这些是本机离线检查，不代表小米通知授权或后台 Steam 登录已通过。

cloud.7 在 MuMu 保留已有 Steam 会话覆盖安装，真实系统通知授权弹窗与允许结果已核对；登录方式页不会自动请求权限或开始认证，允许后通知提示整卡隐藏，更多页可进入系统通知设置并在返回后刷新状态。应用通知总开关已开启；原“Steam 登录”频道可关闭并重新开启，返回后状态准确刷新，生产按钮可直接进入该原频道页。Saves 与 SavesCloud 各文件内容哈希、大小及修改时间不变，未发现 FATAL。此检查未重新登录或操作云存档，不代表小米真机或实际后台 Steam 批准验收。

本轮交付由 tools/finalize_cloud7.py 独立绑定最终 APK、源码和实际新证据，并核对 cloud.6 的 455 项冻结归档；不能用历史 finalizer 输出替代。

### cloud.6 历史构建与设备记录

以下数字只属于 cloud.6；该已发布版本的 455 个 APK、源码与证据文件已冻结于本地 evidence/releases/cloud.6-published/，不随 cloud.7 开发改写。不能将其结果作为 cloud.7 的构建或设备证明。

2026-11-29 宿主风格新 APK 已完成未跳过网络或桥接的完整构建，Android 身份为 `com.sync.cinderbox` / `0.8.1-cloud.6` / `113006`；APK 为 74,234,301 字节，SHA256 为 `71170648b89808e2452a4beccdf777717dee37afabdd4072911e0c7a031df5e6`，发布证书 SHA256 保持 `f23edc788c8677458ded1dbe93b1dd17c3743097d90c6153d698741132036611`。验签、ZIP 对齐及 10 项独立 APK 静态检查通过。存档页使用 CloudTheme 的真实宿主主题并统一卡片、按钮及排版，新包主设备 UI、宿主风格、窄屏、前台准备窗口与 Python 41 项均已通过本轮对应检查；独立工具用于核对交付，公开发布与下载校验单独记录于本机发布证据。

b5b7 历史候选的 Android 身份同为 `com.sync.cinderbox` / `0.8.1-cloud.6` / `113006`，当时发布证书为 `f23edc788c8677458ded1dbe93b1dd17c3743097d90c6153d698741132036611`。此前 b5b7 未发布候选为 74,234,301 字节、SHA256 `b5b7f8f143a968320cf7647a7a378859039fa4eb86880070d05c411c333415aa`，含 5 个 DEX、24,689 个类；该候选完整构建、验签、ZIP 对齐、10 项独立静态检查及 Python 41 项通过，但用户提出进一步与宿主统一 UI 后，已因新设计要求被替换，尚未提交、推送或发布。该候选 APK、源码及证据 415 个文件冻结于 `evidence/cloud6-superseded-companion-theme/ARCHIVE.json`。以上 b5b7 数字只属于该历史候选，不属于宿主风格新包。静态审计使用本地 aapt、apksigner、DEX 与元数据，REA 额外检查此前因未配置 JADX MCP JAR 而未运行。新最终交付须独立核对，不能沿用该候选或更早版本的成功。

cloud.5 历史最终 APK 为 74,213,821 字节，SHA256 为 `5e3eddfdd81b9f1c0de89e757e2f087f24fa88b6666a9a6d97a577e64fda2539`，第二次完整构建、源码绑定、验签、ZIP 对齐和 10 项独立静态检查通过；其 APK、源码和证据已冻结于本地 `evidence/releases/cloud.5-published/`（326 个文件）。这些数据不属于 cloud.6。

cloud.6 新增认证期间的临时 dataSync 前台服务与有界唤醒锁。登录保护先等待前台准备成功，PREPARE_TIMEOUT_MS 为 10,000 毫秒；认证 AUTH_TIMEOUT_MS 为 330,000 毫秒，CHECK_INTERVAL_MS 为 500 毫秒。每次新认证续领 331,000 毫秒的唤醒锁；完成、失败、取消或超时后结束保护。非认证操作不启动前台服务。约五分半是资源使用上限，不是等待这么久就能登录成功的承诺，也不保证抵御强制停止或所有厂商后台限制。构建及静态检查核对相应 Manifest 权限与服务声明；真实手机生命周期仍待验收。三登录入口保留通俗中文并已按宿主主题统一，设备效果已在当前 MuMu 主题对照，首次同步分步确认且完成后不重复按钮，高级操作标记“日常无需使用”。

71170648 新包的 MuMu 主设备 UI 检查通过：保留已有 Steam 会话覆盖安装，原版共存、无需 Companion、四项底栏、三个显式登录子页、“日常无需使用”高级提示、首次复制与备份提示、六类只读查看，以及独立 :cloud 进程均已核对。Saves 与 SavesCloud 文件的 SHA、大小和修改时间前后相同，未发现 FATAL。没有重新登录或认证、上传或下载存档、导入、恢复，也未进入游戏；这些结果不代表真实手机认证或云端完整往返通过。

71170648 新包的前台服务准备窗口设备 smoke 通过：HOME 后可观察到真实前台服务与 WakeLock，至 10,908 毫秒观察点均已释放，独立 testOnly 测试 APK 卸载返回 Success。测试没有发起认证或存档 IPC，范围仅为 10 秒 prepare 窗口；不证明 330 秒认证时限、真实手机 Steam 批准、强制停止或所有厂商后台策略通过。

71170648 新包的 720×720 临时窄视口只读查看补测通过：右侧“制作”初始未完整可见，横滑选中并重建后边界为 [564,384,696,456]，在 720 像素宽度内完整显示，已目视确认并恢复原 wm size。该测试属于 MuMu 临时视口，不是物理手机验收。

71170648 新包在 MuMu 当前主题的宿主一致性检查通过：首页、模组、更新、存档四页背景均为 #1a1e25、卡面均为 #2a303a；首页“开始游戏”与存档账号按钮使用相同 #ffd369 强调色。原主标题边界为 [24,65,604,127]，存档主标题为 [24,65,1124,127]，左边、顶边和高度一致。存档、登录卡、只读详情和窄视口已目视核对；这仅覆盖当前 MuMu 主题，不等于所有主题或真机验收。

b5b7 未发布候选 APK 的 MuMu 覆盖安装与主 UI 历史复核通过：原版共存、无需 Companion、四项底栏、三种描边登录入口和子页、账号归属与高级操作标记，以及只读六类内容均已检查。保留已有 Steam 会话，logcat 无 FATAL；本机只读查看前后，Saves 与 SavesCloud 每个文件的 SHA、大小和修改时间均不变。附加 720×720 临时窄视口补测通过：原先未完整可见的右侧“制作”标签经横滑选择和页面重建后完整可见，已目视复核并恢复设备原有显示配置；这不是物理手机验收。没有为这些检查退出账号、重新认证或执行云存档写入；页面正常与已有会话保留不能代表真实手机重新登录通过。

前台服务准备窗口设备 smoke 历史检查通过，绑定 b5b7f8f1 开头 SHA256 的未发布候选 APK；不作为宿主主题调整后新包的设备验收。独立 testOnly 探针在 HOME 后观察到真实前台服务与 WakeLock 活跃，至 10,909 毫秒观察点已经退出并释放，测试包卸载返回 Success。探针没有发起认证、云或存档 IPC；仅证明该设备上准备窗口的启动与释放，不证明生产 330 秒完整时限、真实手机 Steam 批准、强制停止或所有厂商后台策略通过。

本轮只读详情解析新增六个标签：农场主（含技能）、关系、动物、社区中心、博物馆、制作（含烹饪），支持本地与云端来源。云端读取只下载并解析，不写 live、不调用同步；最终验证应同时检查内容准确性、畸形输入处理和只读边界，不能以能打开页面代替存档安全检查。

继承的登录方式为二维码、账号密码 + Approve、账号密码 + Guard；打开页面及选择方式只导航，点击开始后才认证。重新打开并选择相同方式，可接续当前仍有效的验证挑战；打开或选择本身不启动认证。IPC 的账号密码登录显式传递 `loginMethod=approve|guard`；缺省值仅为兼容旧 IPC，使用 approve，其他值在调用认证前报错。Approve 严格使用手机确认并自动轮询批准；Guard 优先设备验证码，其次使用可用的邮箱验证码，不支持的验证方式明确报错。改用验证码必须返回选择 Guard，同方式已有有效挑战可接续，否则重新提交账号密码。内部双参数 API 的 AUTO 兼容回退不属于公开三入口的 Approve 行为。验证请求缓存和提交结果布尔值由云进程准确传递。上述路径完成本机离线回归，仍需用户在手机内完成真实认证验收。

正式构建 `build-cloud.ps1`／`build_cloud.py` 必须使用原发布密钥：构建前从维护者的安全备份恢复被 Git 忽略的 `signing/` 签名材料与所需本地配置。正式构建不会自动生成新密钥，缺少密钥或证书与固定发布证书不符都会失败。**公开仓库不包含发布私钥或密码。** 独立开发者如需自行签名，须明确修改开发配置；该开发包不能覆盖已安装的原发布签名 App。identity-only `build_host` 的开发门槛保留原行为，不作为正式构建或签名的替代。请保留现有应用和数据，不通过卸载或清除数据处理签名不匹配；这些操作会丢失私有队列、备份与会话。

## 5. 本机测试与历史证据的区别

准备固定工具和第 2 节输入后，可显式运行这些本机测试，它们使用临时文件或替身网络，不要求 Steam 登录：

```powershell
python -m unittest discover -s tools -p "test_*.py" -v
.\cloud-core\build.ps1
python tools/build_cloud_network.py --test
python tools/review-harnesses/run_login_reentry_review.py
.\bridge\build.ps1
python tools/test_cloud_theme.py
python tools/test_cloud_navigation.py
python tools/test_cloud_fragment_text_buttons.py
python tools/test_cloud_theme_ordinal.py
```

托管补丁测试在缺少第 2 节提取的 DLL 时会跳过相应用例；跳过不等于通过。部分 `tools/review-harnesses/`、`tools/finalize_delivery.py` 和设备复核工具还引用本地历史回归快照、APK 审计脚本或设备记录；这些私人运行证据没有发布，fresh clone 不能重现原交付清单或将旧结果当作本次运行结果。不得为通过审计而伪造证据文件。

`run_login_reentry_review.py` 使用上述网络构建所准备的本地 Kotlin／协程依赖，编译当前生产 `NetworkFacade` 并生成模拟 Android、认证与传输夹具；不发起网络请求，不需要 Steam 会话。默认运行当前实现，`--source <NetworkFacade.kt路径>` 可显式选择对照源码。超时用例验证模拟认证产生的短协程超时，没有实际等待生产配置的完整认证时限。cloud.5 历史检查为实际认证器 37 个案例／264 条断言、NetworkFacade 显式模式 19 个案例／73 条断言（包含默认重入 15 个案例／61 条，不重复累加）、Runtime/IPC/调度/队列共 685 条，以及生产 UI 方法 75 条断言通过；这些使用模拟依赖，不能替代真实认证。完整统计见 [VALIDATION.md](VALIDATION.md)。

`tools/finalize_login_fix.py`、`tools/finalize_mobile_approval_fix.py` 分别属于 cloud.4、cloud.5 的历史交付绑定工具；本地归档 `evidence/releases/cloud.4-published/`（210 个文件）及 `evidence/releases/cloud.5-published/`（326 个文件）已冻结，不随 cloud.6 改写。cloud.6 使用 `tools/finalize_cloud6.py` 独立核对该轮 71170648 APK、源码、新测试与设备记录；cloud.7、cloud.8 也分别绑定了各自安装包与证据。缺少证据不能生成验收通过，1.0.0 不能复用这些历史工具的成功输出补齐本轮结果。

cloud.6 历史的 71170648 宿主风格新包已完成未跳过网络或桥接的完整构建，验签、ZIP 对齐及 10 项独立 APK 静态检查通过。该次构建核心 458、网络 3,531、桥接 16 条断言通过；实际生产源码 UI 夹具中，登录 21 个方法／93 条断言、详情/设置 38 个方法／69 条断言，以及 15 个原宿主主题的 501 条主题断言通过，完整 Fragment 对 Android 35 编译通过。该包完整构建后 Python 41 项通过（97.899 秒）。这些历史本地构建和离线检查不代表 1.0.0 或真实 Steam 认证、云端完整往返通过；主设备 UI、当时 MuMu 主题的 host 一致性、窄屏与前台准备窗口检查属于该轮交付。

以下为 b5b7 未发布候选的历史离线结果，不作为宿主主题调整后新包的通过证明：实际生产认证器回归 43 个案例／290 条断言、NetworkFacade 25 个案例／92 条、Service 29 个案例／185 条、Runtime 前台准备门槛 7 个案例／57 条均通过；Android 35 编译通过。Runtime 45、IPC 600、后台调度 11 个案例／25 条、队列 18、只读详情 IPC 171 条断言通过；核心 458 条（原 369 加只读详情 89）、网络 3,531 条、桥接 16 条通过。详情/设置 UI 夹具提取 38 个实际生产方法，69 条断言通过；登录夹具 92、文本/主题 205 条断言通过，完整 Fragment 对 Android 35 编译通过。该候选完整构建后 Python 41 项全部通过（95.618 秒，证据已冻结）。这些离线检查使用模拟 Android/网络与临时目录，不代表真实 Steam 认证、游戏或完整云端往返通过。

首轮 Python 运行与完整构建重叠，曾读到旧 unsigned Manifest 而出现 1 项失败，该次结果保留；完整构建结束后重新运行的 41 项全部通过。不能将并发读取旧中间产物的结果直接定性为生产故障。

ADB/设备脚本必须由构建者在自己的测试设备上明确运行；它们不属于默认本机测试命令。不要对真实农场自动执行同步、绑定、收养或恢复。原 MuMu 环境的游戏启动曾在 MonoMod `libc::__errno_location` 解析处受阻；不能断言仅模拟器受影响。手机游戏、实际 SMAPI 保存事件、完整云端往返、设备故障恢复、ARM64 及 16KB 页设备兼容仍应按对应 Release 的验收范围实测。

## 6. 更新公开源码快照

维护者可从另一个本地融合工程按白名单刷新文本源码：

```powershell
python scripts/sync_integration_sources.py --source <本地Cinderbox-Cloud目录>
python scripts/sync_integration_sources.py --source <本地Cinderbox-Cloud目录> --check
```

此脚本不复制 APK、游戏文件、私钥、密码、会话、截图、构建结果或 `evidence`，也不执行提交/推送。它生成不含绝对源路径的 `integration/SOURCE-MANIFEST.json`；公开 README、此构建说明和许可证由维护者单独维护。
