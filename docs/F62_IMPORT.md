# F6.2 首次 Unity 导入与候选冻结

2026-12-03，Mac 主设备以 Unity Personal 运行 Unity 6000.3.29f1（arm64、Apple M5 Pro、Metal）。首次导入从干净的 `feat/f0-f6-autonomous` 提交 `847f0f396f1116dc218dd338e81233ee9166c69a` 开始，起始 Draft PR #1 指向同一提交。真实 Editor 退出 0，启动器因三棵冻结输入树出现 3 项已跟踪修改和 5 项新文件而判定失败。[首次回执、逐文件 SHA-256 与编译记录](evidence/f62/first-import.json) · [Draft PR #1](https://github.com/Graham1019/FluidLab/pull/1)

## 首次导入的原件

| 项目 | 记录 |
| --- | --- |
| 运行 ID | `ae829be62d004519ac79a130e8f6d16d` |
| Git 输入树摘要 | `4922789f95b857ed7118e636e33ef5ebc43e91bfef38e24d8851016d51051bf7`，前后均来自同一提交 |
| 导入前工作文件摘要 | `495b1efcdf0f7d20f2da1c664b221a5d276d4d20d6a2c65085f98c0b0af00a9b` |
| 导入后工作文件摘要 | `77cc8c418df1a14bc0b51c4f68208a81c3a30b918eb31a6766ef28ff04d4064a` |
| 完整 unity.log | 4,204 行，702,108 字节，SHA-256 `a1f7753378007f36c0b8c538c5f5dd2112468bcac0b4372680d1176a9000789c` |

本机保留首次运行的四份启动器 JSON 和原始日志。另存了 8 份变更后的文件、已跟踪文件的补丁和 18 份 ShaderCompiler worker 日志。Git 中的摘要可供核对原件，完整日志留在本机，以保留授权和主机信息的原始上下文。[首次运行目录](../Artifacts/import/StandaloneOSX/run-1796285944206699000/) · [差异、worker 日志与哈希清单](../Artifacts/f62/first-import/) · [已归档索引](evidence/f62/first-import.json)

## 八项输入差异

| 文件 | 类别 | 审查结果与处置 |
| --- | --- | --- |
| `Assets/FluidLab/Settings/UniversalRenderPipelineGlobalSettings.asset` | A | 全局资源版本从 8 到 10。URP 17.3.0 的 v9 迁移为旧工程关闭反射探针旋转，v10 将地形 Shader 引用迁至专用资源。新增 14 项 managed reference，补齐 XR、后处理、探针烘焙等包资源。原有地形 GUID 可在新字段查到。全局资产 GUID 保持，接受 Unity 序列化。 |
| `ProjectSettings/GraphicsSettings.asset` | A | 重写 3 个内联对象的换行，新增空 `keywordDeclarationOverrides`。默认管线仍指向 `PC_RPAsset`，全局映射仍指向原 URP Global Settings。接受。 |
| `ProjectSettings/URPProjectSettings.asset` | B | 材质升级记录从 9 到 10，增加 URP 包默认的 `URPDefaultResources` 存放路径。导入日志第 4047 行启动 Material Upgrader。接受。 |
| `ProjectSettings/ClusterInputManager.asset` | B | Editor 建立空集群输入列表。接受项目级默认值。 |
| `ProjectSettings/MultiplayerManager.asset` | B | 多人角色、本地和远程部署均关闭，裁剪类型为空。接受项目级默认值。 |
| `ProjectSettings/ShaderGraphSettings.asset` | B | 脚本 GUID 对应已锁定的 Shader Graph。变体上限 2048，覆盖开关为 0，插值器错误/警告阈值为 32/16。接受。 |
| `ProjectSettings/VFXManager.asset` | B | 建立引擎 VFX 默认参数；各 Shader 与运行时资源引用为空，编译/运行版本均为 0。项目未引入 VFX Graph 依赖。接受。 |
| `ProjectSettings/PackageManager.policy` | C | 打开项目时生成的本地 UPM 状态。保留本机原件和摘要，只在根 `.gitignore` 排除这个路径。已有 package manifest 和依赖锁继续跟踪。Unity 官方音频示例也将这个文件列入忽略规则。[Unity 示例](https://github.com/Unity-Technologies/audio-examples/blob/main/.gitignore) |

提交 `5c5c28e` 只接收以上 7 个 A/B 工程文件与精确忽略规则。原有 `Library/`、`Logs/`、`UserSettings/` 和 `Artifacts/` 继续存放在本机。逐文件 SHA-256 对照保留了 C 类原件的哈希。[首次差异清单](evidence/f62/first-import.json)

**D 类审查。** 首次运行的逐文件清单中，场景、相机、三个预设、模拟代码及参数、Renderer Feature、Renderer Data、构建场景、PlayerSettings 和全部项目 `.meta` 均无差异。对全部项目场景和 `.asset`，加上 Graphics、Quality、URP、ShaderGraph 和 EditorBuildSettings，共 13 份 YAML 的非内建 GUID，逐个查找本机 Assets 和已解析包的 `.meta`，均唯一解析。Global Settings 共出现 154 个不同 GUID，场景 7 个，Renderer Data 6 个。此检查覆盖 GUID 级路径，Unity 对具体对象的解析另见 EditMode 结果。

## 真实编译与导入诊断

以下行号属于首次运行的 `unity.log`。第 84 行报告后台 token 刷新失败，第 85–110 行确认 Personal entitlement 和许可更新成功。第 135–147 行记录实际 Metal 设备。第 159–164 行注册了 macOS 和 Windows 的托管平台模块，随后提示未找到 native extension。第 4201 行为退出阶段的 debugger 监听提示，第 4202 行记录 batchmode 成功退出。[完整日志](../Artifacts/import/StandaloneOSX/run-1796285944206699000/unity.log)

- **UPM。** 第 213–237 行记录解析完成并注册 20 个包。URP、Core、Shader Graph 均为 17.3.0，Test Framework 为 1.6.0。首次运行前后 `Packages/manifest.json`、`Packages/packages-lock.json` 均逐字节相同。
- **C#。** 冷启动时没有 Bee DAG，第 262 行请求运行前端，随后前端成功。四个项目程序集 Runtime、Editor、Play.Tests、Editor.Tests 分别有 Csc 输出。第 1644 行记录 549 项已评估、548 项已更新、构建成功，第 1647 行记录脚本编译耗时。第 274–277 行两条 ILPP 警告涉及 Unity 自带程序集的重复候选路径。
- **项目资源。** 第 2404 行有 FluidLab 场景导入，第 3666–3686 行有 Renderer、管线、Global Settings、Volume 和三个实验预设导入。第 3993–3994、4037–4038 行记录 Global Settings 再次序列化。
- **项目 Shader。** 三个光栅 Shader 和四个 Compute 文件均有 importer artifact。18 个 worker 日志中，三个光栅预处理、四个 Compute 预处理以及 20 个真实 Metal 光栅阶段（10 个 pass 的顶点与片元阶段）都返回 `ok=1`。此批 Compute 记录覆盖预处理；实际 kernel dispatch 和 GPU 读回单独列证。[20 项 stage 回执](evidence/f62/first-import.json)
- **包内诊断。** 第 3337–3348、3424–3461、3514–3515、3633–3651、3922–3949、4104–4118 行集中于 URP Terrain、SpeedTree7 Billboard、VR SpatialMapping 及 Terrain Graph 模板。日志包含移除 subshader 和导入期间未解析依赖的提示。Terrain/SpeedTree 目标 Shader 文件存在于已锁包；VR Wireframe 的包源码要求 geometry stage。FluidLab 场景没有使用这些类型的几何。worker 还记录包内 VoxelizeScene、DebugOccluder、FallbackLoading 诊断。保留原始输出与当前依赖版本。

**E 类。** 第 8 号 worker 第 101–102 行指出项目 `Surface.hlsl` 的 `Difference` 在 Normals 片元阶段可能未初始化，该阶段仍产生 12,452 字节。逐分支检查表明三条路径均有返回值。提交 `e63f758` 把邻像素、深度及差分方向显式选定后统一返回，保留邻域选择与容差。新增 EditMode 用例直接通过 ShaderUtil 编译该 pass 的两个阶段，并检查产物、诊断与哈希。在 `e0ce8c9` 的 XML 中，Metal 顶点阶段产物为 1,173 字节，片元为 8,954 字节，该诊断已消失。[原 worker 日志](../Artifacts/f62/first-import/Logs/shadercompiler-UnityShaderCompiler-8.log) · [定向测试 XML](../Artifacts/f62/e0ce8c9/edit-tests/tests.xml) · [离线 40 项阶段/平台组合](evidence/f62/managed-raster.json)

## R2 独立复审

独立聊天「审查 FluidLab PR #1」`01a23ade-a608-7c81-ad53-c30bc32fa4d6` 在 `847f0f3` 上提出下列五项。对 `e0ce8c9` 的独立增量复核关闭五项，放行运行资格验证。

| 原意见 | 修复和定向证据 |
| --- | --- |
| P2 构建前未逐文件确认实际输入属于候选提交 | `e0ce8c9` 直接遍历三棵输入树，比较实际文件类型、字节和 Git blob，核对候选树和链接目标。隐藏在索引标记、忽略规则或换行归一化后的额外/变更文件也会拦截 import、测试、截图或构建。增加隐藏索引修改、符号链接、类型和模式负例。[启动器测试](../tools/test_player_identity.py) |
| P2 32K 验证回执可以对应 4K 场景截图 | `e0ce8c9` 将 Player 的 validate 限定为实际验证的 4096 粒子，并核对 simulation 读回中的 `stabilityParticles`。新增错报 32K 和缺字段回归。16K/32K 仍由对应的数值或 bench 作业独立出证。[验证入口](../tools/run.py) |
| P2 贴底由球切盒时，新盒体会暂时与粒子重叠 | `0a2db3a` 在切形时分别按新尺寸修正当前中心与目标的边界净距，暂停时立即生效。合法中心和拖动目标在正常子步中仍按原限速移动。CPU 双精度复算使用同一地板粒子，先对扩张盒扫掠，再作水槽投影。旧策略的 32K 两子步穿入 21.5 / 14.0 mm，新策略在三档两子步均为 0。此对照来自独立 oracle；另增 32K PlayMode 实际粒子读回用例。[源版本与两个策略的数值](evidence/f62/cpu-floor-shape-switch.json) · [PlayMode 夹具](../Assets/FluidLab/Tests/PlayMode/ComputeTests.cs) |
| P3 仅补建管线资产时也会覆盖项目设置 | `e63f758` 仅在显式 force 路径设置 Linear 色彩空间和帧计时。缺项修复保留用户设置并让最终 CheckSetup 报告不兼容。[初始化代码](../Assets/FluidLab/Editor/LabProject.cs) |
| P3 Metal 设备报告可缺少实际执行产物的指纹 | `e63f758` 对 Compute、CCD 与 Dam 各自要求完整的实际 kernel 名单，并检查 host 二进制 SHA-256、逐 kernel MSL SHA-256、Metal 完成状态与进程退出码。遗漏 kernel、缺 host 或畸形摘要的报告进入负向测试。[证据检查](../tools/check_evidence.py) · [负向测试](../tools/test_evidence.py) |

部分初始化负例在隔离副本 `e63f758` 上运行。人为移除 `PC_RPAsset.asset`，并预设 Gamma 与关闭帧计时。真实 Editor 重建管线，副本内的管线资产与 `.meta` 被再生成；Gamma 和帧计时关闭的改动均保留。第 4074–4081 行的 CheckSetup 异常使进程按预期退出 1。主副本的资源和设置由集成者单独管理。[运行前后清单、退出码与完整日志](../Artifacts/f62/partial-init/)

## 阶段候选的冻结结果

`e0ce8c996a97dee953fb7c81e6c86923e993b5e8` 的 inputDigest 为 `90a91bcd14e301c8f0cfe1470937b8395a8796454f094ce9fc4064563df1e616`。两次连续 import、随后两次完整 init 的四个进程各退出 0。每次前后 Git 状态和 `mismatchedPaths` 均为空，四次的工作摘要均为 `ac847167fbc341db7835938f4ec695ce7e8dd202dbf122f0f8012fd8b0504234`。[四个独立运行目录](../Artifacts/f62/e0ce8c9/) · [冻结回执](evidence/f62/refreeze.json)

同一阶段的首次完整 EditMode 运行产生 4/4 通过的 XML，Unity 退出 0。启动器在进程退出后发现 `PC_RPAsset.asset` 的额外迁移，整次 EditMode 资格检查失败。实际变更为管线资源版本 12→13、新增反射探针图集及默认预过滤字段、移除旧 lightmap 字段。Renderer 列表、默认索引、render scale、MSAA 和 FluidLab feature 引用保持。提交 `8708a1e` 单独接收这次迁移；后续资格结果应取自新 SHA 的完整重跑。[保留的迁移补丁](../Artifacts/f62/e0ce8c9/edit-tests/retained-pipeline.patch) · [输出树的不匹配路径](../Artifacts/f62/e0ce8c9/edit-tests/inputs-after.json)

在 `79bbb26ae3fd59a950b142d9e588dbf5814632b5` 上，首次完整 PlayMode XML 为 3/3 通过，Unity 退出 0。实际 Compute 覆盖 typed buffer 往返、数值夹具与长程运行，以及 32K 贴底球切盒后一个完整 tick 的粒子读回。退出后冻结检查发现两个输入文件变化，整次 PlayMode 资格检查失败，原件保留在该 SHA 名下。[测试 XML](../Artifacts/f62/79bbb26/play-tests/tests.xml) · [前后状态和完整日志](../Artifacts/f62/79bbb26/play-tests/)

- **A 类** `ProjectSettings/ProjectSettings.asset` 由 PlayerSettings 序列化 v24 升至 v28。变化包含图形字段及平台默认值，具体包括新增 macOS 最低版本 12.0、Android 最低 SDK 22→25 和 iOS/tvOS 最低版本 11→15。Linear、帧计时开关、项目标识和既有桌面图形 API 配置保持原值。[逐字段补丁](../Artifacts/f62/79bbb26/play-tests/retained-player-settings.patch)
- **B 类** 新增 `ProjectSettings/SceneTemplateSettings.json`，含 22 种 Unity 内置依赖的默认实例化规则，`userAdded` 均为 false，模板固定列表为空，`newSceneOverride` 为 0。提交 `ffa9f4f` 独立接收这两个文件，新候选的测试及设备资格需按新 SHA 重新出证。[首次生成的模板设置](../Artifacts/f62/79bbb26/play-tests/retained-scene-template-settings.json)

**真实 Compute 编译诊断。** 该轮 PlayMode 日志第 515–611 行有 97 条 Metal Shader warning，其中 Grid 27、Motion 41、Constraints 29；保留 kernel 和源码位置后，完全相同的行去重为 42 条。Grid 的上扫和下扫循环各自在入口初始化局部 `stride`，编译器提示两个独立循环使用同名变量。Constraints 对非负的 0–26 邻格序号用有符号整数除法与取模，日志给出性能提示。其他诊断涉及 `gridCoord`、`nextId`、`gradConstraint`、扫掠碰撞及速度恢复的多路径返回。逐路径检查中，`nextId` 在提前返回前已初始化输出，Motion 的法线与深度在继续计算的分支上均已赋值。源码检查和本轮实际 GPU 数值夹具均未显示可达的未赋值读取；保留告警及对应源码位置。这一判断限于当前源码与已覆盖的输入和后端。[PlayMode 日志](../Artifacts/f62/79bbb26/play-tests/unity.log) · [网格](../Assets/Resources/FluidLab/Simulation/Grid.compute) · [邻域](../Assets/Resources/FluidLab/Simulation/Constraints.compute) · [碰撞](../Assets/Resources/FluidLab/Simulation/Motion.compute)

## 独立 CPU 与原生 Metal

提交 `e0ce8c9` 实测独立 CPU 22 项、macOS/Windows Player API 与 macOS Editor/测试程序集离线编译、40 个光栅编译组合。原生 Dam 在共享 GPU 锁下单独执行，5 次运行均由 M5 Pro 完成命令缓冲并退出 0。各采样时刻的非法网格输入、非法位置、scatter 错误、球体穿入均为 0，闭闸上游面违规为 0。[CPU](evidence/f62/reference-mac.json) · [C#](evidence/f62/managed.json) · [光栅](evidence/f62/managed-raster.json)

| 粒子 / tick | 生成 SHA | 末次远侧粒子数 | 末次正压缩均值 / P95 | 累计修正限幅 |
| --- | --- | ---: | --- | ---: |
| [4,096 / 120](evidence/f62/native-metal-dam4096.json) | `0a2db3a` | 2,092 | 0.824% / 3.753% | 13 |
| [16,384 / 120](evidence/f62/native-metal-dam16384.json) | `0a2db3a` | 8,601 | 1.203% / 4.986% | 186 |
| [32,768 / 120](evidence/f62/native-metal-dam32768.json) | `e0ce8c9` | 16,682 | 1.583% / 6.314% | 1,992 |
| [32,768 / 120 复跑](evidence/f62/native-metal-dam32768-repeat.json) | `e0ce8c9` | 16,665 | 1.583% / 6.197% | 1,930 |
| [4,096 / 360](evidence/f62/native-metal-dam4096-long.json) | `e0ce8c9` | 1,981 | 0.693% / 3.122% | 40 |

| 32K 采样区间 | 首跑新增限幅 | 复跑新增限幅 | 区间末采样最大正压缩，首跑 / 复跑 |
| --- | ---: | ---: | --- |
| 0–30 tick，闭闸 | 217 | 263 | 35.776% / 31.416% |
| 30–60 tick，开始抬闸 | 234 | 259 | 35.759% / 35.764% |
| 60–90 tick | 474 | 406 | 74.546% / 113.333% |
| 90–120 tick | 1,067 | 1,002 | 74.545% / 113.333% |

两轮 32K 共用相同调度、14 个源文件指纹、host 二进制和 11 个 kernel 的 MSL 指纹。每轮均在末 30 tick 新增最多限幅。复跑的采样最大正压缩超过 100%，末次 P95 为 6.197%。报告只保留限幅计数和采样时刻的最大值，没有两者对应的粒子 ID，也没有采样间的瞬时峰值。聚合数据无法确定高压粒子是否反复触发限幅。对照 F6.1，同一 32K 调度与 host/MSL 指纹一致；此次范围内唯一改变的 C# 源文件控制交互拖动，原生固定球体调度运行在独立 host 中。这里报告的是数值正确性抽查，Player 帧时间须由独立性能作业给出。[分段计算及逐份报告哈希](evidence/f62/dam-checkpoint-summary.json) · [F6.1 32K 记录](evidence/f61/native-metal-dam32768.json)

## 首次相机和构建取证

在 `13fc799` 上，两次完整 Editor 截图入口均退出 1。Unity Search 注册的延迟回调在进入 Play Mode 后才执行，无法为新检出创建本地索引，随后访问空列表。提交 `11534a9` 将进入 Play Mode 安排在已注册的启动回调之后。Unity 自行生成 `UserSettings/Search.index`，原有验证协程的错误捕获继续生效。修复后的 Editor 取得 11 张 640×480 的实际 Game Camera PNG。遮挡、厚度、法线、深度写回和缩放探针的 9 个用例全部通过。[两次原始失败](../Artifacts/f62/13fc7996fa42/) · [修复后的 Editor 证据](../Artifacts/f62/11534a92577b/editor-images/)

同一提交的首次严格构建产生 arm64 应用，Unity 退出 0，冻结门禁记录以下 5 项差异。该目录保留原始应用、构建日志、前后摘要及补丁，供比较。启动器在签发构建清单前停止。提交 `85251f6` 单独接收以下设置。[首次构建目录](../Artifacts/f62/11534a92577b/build/)

| 文件 | 归类与处置 |
| --- | --- |
| `DefaultVolumeProfile.asset` | A。URP 的构建预处理为原空 profile 补齐 19 个默认组件和 121 个 override 参数。场景 Camera 的后处理开关为 0。 |
| `PC_RPAsset.asset` | B。17 个预过滤字段由目标 Renderer 和 Release stripping 重新计算。构建器保留了 Water 全部七个 pass 的顶点和片元变体。 |
| `UniversalRenderPipelineGlobalSettings.asset` | B。构建时填充 runtime settings 表，14 个 RID 均引用已有设置。 |
| `ProjectSettings.asset` | B。写出 Standalone 静态合批开、动态合批关。场景对象 static flags 为 0。 |
| `UnityConnectSettings.asset` | A/B。引擎补齐 Dashboard 地址和 Insights 字段，迁移关闭的诊断开关。项目未链接云账号，分析和诊断仍关闭。 |

Burst 在应用旁产生 `FluidLab_BurstDebugInformation_DoNotShip`。启动器将这份符号表保留在构建证据目录，交付清单覆盖实际 Player。十二项人工验收由 Graham 在已认证的 ZIP 上执行。[人工验收清单](USER_ACCEPTANCE.md)

## Retina 窗口与验收图

在 `2f66fb3` 上，完整导入、初始化、测试、相机和构建前后的文件均与提交逐项一致。独立构建清单记录了 167 个 Player 条目。首次用默认 Retina 运行 Player，1280×720 基线有效，Metal 把下一次请求的 961×573 分配为 962×574。启动器保留真实 PNG，运行因精确尺寸断言退出 1。保持同一二进制、同一断言，1× 实窗取得 1280×720 和 961×573 两次 Water 合成及实际屏幕像素，两次均处于暂停的 tick 1。正式 Mac 验证通过子进程的 Foundation 参数域选择 1×，普通双击启动沿用用户的 Retina 设置。[恢复与失败指纹](evidence/f62/recovery.json)

以下三张图取自该候选的 Game Camera，分辨率均为 640×480，图像与运行回执的 SHA-256 已核对。[截图来源](evidence/f62/editor/source.json)

| Dam Break · Water | Stir · Water | Inspect · Particles |
| --- | --- | --- |
| ![Dam Break](evidence/f62/editor/DamBreak-Water.png) | ![Stir](evidence/f62/editor/Stir-Water.png) | ![Inspect](evidence/f62/editor/Inspect-Particles.png) |

## 完整 Mac 验证与验收包

提交 `1025252b266f6bdc55a60d84d65c9e5c7b8f54fb` 首次完成全流程。Unity 工程的 inputDigest 为 `fa2e56608021e9065027152c7596a9581bfff18f488b4ba536d9da3e69d8f35d`。两次连续导入和两次完整工程普通初始化均退出 0，逐文件输入快照前后一致。EditMode 通过 4/4，PlayMode 通过 3/3，其中包含 32K 贴底切盒的真实 GPU 回归。[逐作业回执与指纹](evidence/f62/qualification.json)

Editor 为三个预设取得 11 张 Game Camera 图像。Editor、仓内 Player、解压移动后的 Player 各自通过 9 个 Water 用例。前景遮挡处厚度为 0 m，单层为 2 m，重叠为 4 m，截断为 1.00000024 m。关闭遮挡的对照被断言拒绝。两个 Player 各取得 14 张证据图，均在暂停 tick 1 由 1280×720 精确变为 961×573。两次正式启动前后，FluidLab 的持久 Retina 偏好读数一致。较早的诊断探针曾写入该应用的显式偏好，清理后恢复原先观察到的 2× 效果。探针前该键是否显式存在未留档。[运行目录](../Artifacts/f62/1025252b266f/) · [诊断恢复记录](../Artifacts/f62/2f66fb3c3b7b/validate-1x-experiment/restore.json)

该提交的 arm64 Metal Release ZIP 为 `FluidLab-StandaloneOSX-1025252b266f-577f8201d94e.zip`，28,206,565 字节，SHA-256 为 `577f8201d94e1e80b279d5a1bb553f7e9f122bf0612be01d9984792991b27394`。核验了 192 个交付条目；从仓库外的“移动 验证”目录运行退出 0。R2 独立复核确认原有三项 P2 和两项 P3 已处理，并重算了两次 Player 回执所覆盖的 40 份文件。每个后续候选均以自身 SHA 标识构建和收据。交付的最终 SHA 与 ZIP 摘要见 Draft PR 顶部，十二项人工验收由 Graham 执行。[验收指南](USER_ACCEPTANCE.md) · [Draft PR #1](https://github.com/Graham1019/FluidLab/pull/1)
