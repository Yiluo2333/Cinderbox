# 来源与许可

- **Cinderbox 0.8.1 宿主**：Ekyso，https://github.com/Ekyso/Cinderbox。上游 `LICENSE`（MIT）及 `THIRD-PARTY-NOTICES.txt` 原样保留在仓库根目录。构建输入使用上游 0.8.1 APK，校验值见构建说明；仓库不附带 APK 或反编译的宿主源码。
- **Cinderbox Companion 的提取部分**：ObfuscatedVoid，https://github.com/ObfuscatedVoid/Cinderbox-Companion，MIT。涉及 Steam 客户端管理、认证、稳定 WebSocket 连接、云协议调用顺序，以及 cloud.6 的只读存档内容解析与查看分类参考；云存档页以平台 View 实现，视觉样式复用 Cinderbox 宿主主题。许可全文保留于 `Cinderbox-Cloud/cloud-network/LICENSE.Companion`，并打包进 APK 的第三方声明。其 Compose 运行时、安装器、游戏下载、模组浏览等未作为第二套 App 引入。
- **本分支新增集成代码**：见 `Cinderbox-Cloud/LICENSE`（MIT）。这是新模块和定点补丁的源代码，不声称包含原 Cinderbox 的完整源码。
- **网络依赖**：版本坐标由 `Cinderbox-Cloud/tools/build_cloud_network.py` 固定。匹配版本的上游许可文本、来源 URL 和 SHA256 位于 `Cinderbox-Cloud/cloud-network/licenses/`；构建会核验后形成 APK 内的第三方 notices。依赖二进制不提交到 Git。
- **原宿主的 MonoGame、SMAPI、Harmony 和 .NET Runtime**：沿用上游根目录 `THIRD-PARTY-NOTICES.txt`。SMAPI 的 LGPL v3 声明及其他原始许可不因本分支的 MIT 代码而改变。
- **ZXing 3.5.3**：Apache-2.0，用于二维码生成。构建从指定 Maven 版本读取 JAR 内许可/NOTICE 与 POM，并保留到 APK 的 `assets/cloud-licenses/`。

`integration/SOURCE-MANIFEST.json` 记录从本地融合工程按白名单复制的文本源码 SHA256。它不记录任何私人目录、会话或运行数据；也不是已发布 APK 的验签报告。安装包身份与验收范围以对应 Release 的校验文件和说明为准。
