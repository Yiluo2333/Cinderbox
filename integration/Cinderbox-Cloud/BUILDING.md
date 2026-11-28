# 从公开源码构建

这是 Windows/PowerShell 的原 APK 混合集成构建。工具目前使用固定相对目录；不是通用 Gradle Android App 项目，也不包含原启动器的 C# 源工程。fresh clone 需要先完成以下准备，不能直接假定一条构建命令即可运行。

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

完整构建会执行核心、网络和桥接测试，编译生产源码，生成/合并 DEX，修改固定宿主，对齐、签名并验签。最终验证不要使用 `--skip-network` 或 `--skip-bridge`。输出为 `dist/Cinderbox-Cloud-0.8.1-cloud-test.apk` 及校验信息；这些生成目录被 Git 忽略。

本轮已构建 Android 身份为 `0.8.1-cloud.5` / versionCode `113005`，包名仍是 `com.sync.cinderbox`。最终 APK 为 74,213,821 字节，SHA256 为 `5e3eddfdd81b9f1c0de89e757e2f087f24fa88b6666a9a6d97a577e64fda2539`；第二次完整构建、生产源码绑定、验签、ZIP 对齐和 10 项独立静态检查通过。复现构建仍须读取本次生成 APK 的 Manifest，并绑定自己的哈希与测试记录；不能用 cloud.3、cloud.4 的历史交付审计成功代替本轮验证。登录修复修改了生产网络 JAR，也不能沿用旧候选包的下载成功或“网络 JAR 相同”作为新版真实下载验证的依据。

cloud.5 登录入口为二维码、账号密码 + Approve、账号密码 + Guard；打开页面及选择方式只导航，点击开始后才认证。重新打开并选择相同方式，可接续当前仍有效的验证挑战；打开或选择本身不启动认证。IPC 的账号密码登录显式传递 `loginMethod=approve|guard`；缺省值仅为兼容旧 IPC，使用 approve，其他值在调用认证前报错。Approve 严格使用手机确认并自动轮询批准；Guard 优先设备验证码，其次使用可用的邮箱验证码，不支持的验证方式明确报错。改用验证码必须返回选择 Guard，同方式已有有效挑战可接续，否则重新提交账号密码。内部双参数 API 的 AUTO 兼容回退不属于公开三入口的 Approve 行为。验证请求缓存和提交结果布尔值由云进程准确传递。上述路径完成本机离线回归，仍需用户在手机内完成真实认证验收。

没有本地签名材料时，脚本会生成独立开发密钥，保存在被忽略的 `signing/`，以后需要保留同一密钥。**公开仓库不包含发布私钥或密码；自行生成的密钥不能覆盖安装原发布签名的 App。** 不要通过清除应用数据或卸载来假装无损排障；私有队列、备份与会话会丢失。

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

`run_login_reentry_review.py` 使用上述网络构建所准备的本地 Kotlin／协程依赖，编译当前生产 `NetworkFacade` 并生成模拟 Android、认证与传输夹具；不发起网络请求，不需要 Steam 会话。默认运行当前实现，`--source <NetworkFacade.kt路径>` 可显式选择对照源码。超时用例验证模拟认证产生的短协程超时，没有实际等待生产配置的五分钟。cloud.5 实际认证器 37 个案例／264 条断言、NetworkFacade 显式模式 19 个案例／73 条断言（包含默认重入 15 个案例／61 条，不重复累加）、Runtime/IPC/调度/队列共 685 条，以及生产 UI 方法 75 条断言通过；这些使用模拟依赖，不能替代真实认证。完整统计见 [VALIDATION.md](VALIDATION.md)。

`tools/finalize_login_fix.py` 属于 cloud.4 的历史交付绑定工具；cloud.4 本地发布归档 `evidence/releases/cloud.4-published/` 已冻结（210 个文件），不得随 cloud.5 改写。cloud.5 使用独立工具 `tools/finalize_mobile_approval_fix.py`，必须核对本轮实际生成的最终 APK、测试与设备记录；缺少证据不能生成验收通过，也不能重用历史成功记录补齐。

ADB/设备脚本必须由构建者在自己的测试设备上明确运行；它们不属于默认本机测试命令。不要对真实农场自动执行同步、绑定、收养或恢复。原 MuMu 环境的游戏启动曾在 MonoMod `libc::__errno_location` 解析处受阻；不能断言仅模拟器受影响。手机游戏、实际 SMAPI 保存事件、完整云端往返、设备故障恢复、ARM64 及 16KB 页设备兼容仍应按对应 Release 的验收范围实测。

## 6. 更新公开源码快照

维护者可从另一个本地融合工程按白名单刷新文本源码：

```powershell
python scripts/sync_integration_sources.py --source <本地Cinderbox-Cloud目录>
python scripts/sync_integration_sources.py --source <本地Cinderbox-Cloud目录> --check
```

此脚本不复制 APK、游戏文件、私钥、密码、会话、截图、构建结果或 `evidence`，也不执行提交/推送。它生成不含绝对源路径的 `integration/SOURCE-MANIFEST.json`；公开 README、此构建说明和许可证由维护者单独维护。
