# F6.1 独立 Review 修复与验收记录

2026-12-03。受审提交为 `c9dfe5dc9b5ef2432a7d9be5b0449bc9080cbeab`。起始本地分支、远端分支和 PR Head 一致。完整原文取自独立 Review 聊天 `01a23a7b-493c-79e2-9b81-9df28b23b8d8` 的最终答复，其中有六条行内评论和一条 P3。GitHub 该 PR 的 reviews、行内评论及普通讨论接口均为空。[Draft PR #1](https://github.com/Graham1019/FluidLab/pull/1)

## 逐条修复

位置为受审 SHA 的行号。表内「待 Unity」由有效许可恢复后的原样导入、测试或 Player 运行确认。

| 原始意见 | 根因与触发 | 修复提交与自动回归 | 本轮证据 |
| --- | --- | --- | --- |
| P1 · `LabProject.cs:99–103` 恢复流程改写待验场景 | 已提交相机选择默认 renderer（−1）。原 `init` 改为索引 0、重算相机并保存场景，又重写项目设置。 | `0422ff4`、`f5678ef`、`6591d6b`。分出原样导入、普通启动、缺项初始化和强制重建。完整工程走只读校验，包括生效的 URP/renderer 链。EditMode 连续两次初始化比较三棵输入树和活动场景。启动器在成功或失败退出时均核对输入。 | 离线启动夹具覆盖原样导入、脏输入和序列化变化。真 Editor 在运行测试前退出 198，前后输入一致。真实幂等性待 Unity。[导入回执](evidence/f61/unity-import.json) |
| P2 · `tools/run.py:144–149` 旧 Player 可通过验证 | 旧入口只检查 SHA 和摘要长度，平台可错标；九轮基准使用同一旧包也会显得一致。 | `f5678ef`。验证、采样、打包和移动验证统一核对预期提交的 inputDigest、目标、配置、内外凭据、架构及文件清单。回执绑定本次运行 ID、日志、截图字节和原始轮次。 | 负例覆盖错 SHA、摘要、平台、配置、凭据缺失或冲突、修改二进制、替换截图、旧日志和 benchmark。旧入口的模拟成功回执可重现。[修复前](evidence/f61/player-identity-before.txt) · [测试](../tools/test_player_identity.py) |
| P2 · `Motion.compute:60–70` 球和盒漏检穿越 | 两端均在球或盒外时，终点投影漏过线段中间的接触，原 Review 给出的球体擦边路径仅需 9.6 m/s。 | `a49d32e`、`e5a8abc`。球用扩张球体的线段交点，盒用现有粒子半径扩张 AABB 的 slab 区间。预测使用相对运动，PBF 修正固定子步末障碍位置。速度恢复扣除被动解重叠位移。CPU double 与实际 GPU 均覆盖双向穿越、擦边、移动、重叠及静止。 | 同一套 GPU 夹具、相同容差：旧 12/28 失败，新 28/28 通过，原闭闸高速用例继续通过。[旧读回](evidence/f61/native-metal-before-ccd.json) · [新读回](evidence/f61/native-metal-ccd.json) |
| P2 · `tools/run.py:49–53` 移动包仍从源码目录启动 | 原工具解压到外部目录后，以仓库为子进程 cwd，相对路径可误读仓库。 | `f5678ef`。对解压后的可执行文件和完整清单重新认证，以外部 Player 目录作为工作目录。 | Python 子进程从仓库外中文空格路径返回实际 cwd；旧版同类探针返回仓库根。Unity Player 移动运行待构建。[前后测试](evidence/f61/player-identity-after.txt) |
| P2 · `LabVerification.cs:158–170` 缩放截到粒子视图 | 最后一次 Select 使用 Inspect 预设，默认 Particles；截图流程沿用该状态。 | `f5678ef`、`6591d6b`。在同一暂停 tick 显式切 Water，要求捕获帧实际执行 Water composite，尺寸匹配目标；在缩放前后分别读屏并核对 PNG、哈希、运行回执。 | 入口自动拒绝 Particles、错误尺寸与无效 tick；C# 已编译，实窗画面待 Player。[回归测试](../tools/test_player_identity.py) |
| P2 · `tools/native_metal/dam.py:104–105` 闭闸断言漏计板内粒子 | 原指标只数越过远侧面的粒子。离近侧面向内 11 μm 的样本仍给出远侧计数 0。 | `a49d32e`。给闭闸抽查点增加带粒子半径的上游面断言，容差 10 μm。远侧计数继续用来衡量放水。 | 独立夹具证实旧断言误过；新测试区分 9/11 μm。三档真机及 4K 长程在闭闸抽查点违规数均为 0。[旧断言回放](evidence/f61/native-gate-check-before.json) · [定向测试](../tools/tests/test_dam_gate.py) |
| P3 · `tools/check_source.py:49` 缺失报告或空哈希表误过 | 对缺失报告提前返回，空表不会进入校验循环。 | `9802f9f`。对声明的报告、范围、生成提交、SHA-256、Git 索引/工作文件、编译及数值结果实行必需校验。按原审查提交核对历史报告。 | 在独立临时 Git 仓库重现两次错误退出 0。八个测试方法覆盖缺文件/字段、空表、错摘要、遗漏平台、结果被移除、修改了暂存区等。[原始输出](evidence/f61/fingerprints-before.json) · [负向测试](../tools/test_evidence.py) |

## 冻结输入和实测

本机数值及编译报告的生成提交为 `e5a8abc2018f1ac8540332c2e59ec85eb82809ce`。工程输入树摘要为 `4922789f95b857ed7118e636e33ef5ebc43e91bfef38e24d8851016d51051bf7`。后续证据和文档提交可由 `git diff e5a8abc HEAD -- Assets Packages ProjectSettings` 复核。正式 Player 必须单独绑定其构建时的完整 SHA。

| 粒子 / tick | 闭闸近侧违规 | 采样球体穿入 | 末次远侧粒子数 | 末次正压缩均值 / P95 | 累计修正限幅 |
| --- | ---: | ---: | ---: | --- | ---: |
| [4,096 / 120](evidence/f61/native-metal-dam4096.json) | 0 | 0 | 2,106 | 0.752% / 3.223% | 6 |
| [16,384 / 120](evidence/f61/native-metal-dam16384.json) | 0 | 0 | 8,603 | 1.190% / 4.803% | 162 |
| [32,768 / 120](evidence/f61/native-metal-dam32768.json) | 0 | 0 | 16,715 | 1.598% / 6.246% | 2,504 |
| [4,096 / 360](evidence/f61/native-metal-dam4096-long.json) | 0 | 0 | 1,943 | 0.714% / 3.121% | 6 |

三档在第 30 tick 均处于闭闸状态，随后按相同日程抬闸。所有抽查点的非法网格输入、非法位置和 scatter 错误均为 0，末次远侧计数包括开闸后的流出。4K 长程有 25,928 次 dispatch，274 个曾在球后方的 ID 返回上游。32K 的 2,504 次限幅需保留，与 F6 的 1,218 次均是各自运行的累计值。

独立 CPU 共 21 项（原有 15 项及新增 6 项）。M5 Pro 原生 Metal 验证了探针、17,161 项邻域判断、PBF 与 double 的误差、闸门和障碍物。定向碰撞的最大位置误差约 3.16×10⁻⁷ m，两种形状中心静止重叠恢复后的速度均为 0。C# 编译覆盖 macOS Player、Windows Player、macOS Editor 及测试程序集。40 个光栅阶段/平台组合完成离线编译，Windows CI 另用 SDK fxc 生成 Compute SM5 DXBC。[CPU](evidence/f61/reference-mac.json) · [Metal](evidence/f61/native-metal-compute.json) · [C#](evidence/f61/managed.json) · [Shader](evidence/f61/managed-raster.json) · [PR 检查](https://github.com/Graham1019/FluidLab/pull/1/checks)

首次 Windows 实编在盒体动态分量写入处报 FXC X3500。修复版对同一接触坐标使用等价的 x/y/z 固定分量写入，随后重新运行上述全套数值与编译检查。[失败日志摘录](evidence/f61/d3d11-before-fxc-fix.txt)

## Unity 和人工验收

官方许可查询退出 4，返回 `LICENSE_NOT_ACTIVE`。在独立干净副本上持锁执行原样导入，Editor 退出 198，日志给出 `No valid Unity Editor license found`。退出前后三棵输入树的 Git 状态为空，工作文件摘要一致。本轮没有可供提交的 Unity 序列化迁移。[实际导入回执与完整日志指纹](evidence/f61/unity-import.json)

EditMode、PlayMode、实际 Editor/Player 图片、macOS arm64 Release Player、仓库外移动运行及 12 项人工验收均待完成，Windows x64 D3D11 真机运行也待验。有效 Player 性能样本为 0；本轮没有候选 ZIP 路径或 ZIP SHA-256。Graham 完成许可激活后按文档顺序从经核对的候选 SHA 原样导入，在完成自动验证的 ZIP 上执行清单。下一轮独立 Review 和合并决策均待 Graham 跟进。[启动与复现](BUILD.md) · [12 项人工验收](USER_ACCEPTANCE.md)

九份当前数值与编译报告、三份新旧碰撞/闭闸对照和 F6 原始指纹报告在 CI 中必需。各报告记录对应的代码与夹具范围，原生报告另外记录实际 host 和 MSL 指纹。Unity 的测试 XML、PNG、Player ZIP 和 benchmark 原始帧只在对应作业成功产生后作为该候选证据；当前源代码 CI 无需这些尚未生成的文件。
