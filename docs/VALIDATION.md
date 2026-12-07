# F0–F6 首轮验证记录

F6.2 冻结候选已完成 Mac 端到端验证和人工验收。[最终源码复审与实测](F62_R3.md) · [验收回执](USER_ACCEPTANCE.md)

以下保留 12 月 1 日的首轮数据，后续 F6.1 修复见 [F6.1 验证](F61_REVIEW.md)。

2026-12-01。硬件 Apple M5 Pro，macOS 26.7.3。Editor 6000.3.29f1，URP 17.3.0。源文件指纹随主要数值与编译结果保存。提交映射和最终 Draft 见 [推进记录](AUTONOMOUS_PROGRESS.md)。

| 层级 | 已执行与结果 | 尚欠证据 |
| --- | --- | --- |
| A 源码与独立参考 | Mac Python 15/15，七组负例被相应断言拒绝；源文件、GUID、序列化场景和包锁检查。CI 在 Linux/Windows 执行源码与相同 CPU 实验并上传 JSON | 详见 PR 当前 head 的实际 checks |
| B Unity 导入与 EditMode | 对精确版本程序集离线 Roslyn 类型检查。12 个运行时脚本在三种条件编译集合通过，Editor 初始化与两个测试程序集通过。三种 Shader 的 40 个 stage/backend 组合通过独立 DXC 编译与相应 SPIR-V 检查/转 MSL | 官方 Editor 进程退出 198，未执行项目导入、Unity Shader 编译或 EditMode 测试 |
| C PlayMode 与 Compute | 独立 Metal 主机在真 GPU 上运行项目 Compute HLSL，数值见下。Unity GPU PlayMode 测试及其读回入口已提交 | Unity PlayMode、C# 调度与图形设备的端到端读回 |
| D 普通 Player | 已提交普通 Player 交互、九个图形数值夹具、遮挡负例、固定状态视图切换、读屏、resize 与退出断言 | macOS、Windows Player、真实窗口输入、相机深度读回、Editor/Player PNG 和视觉审阅均未运行 |
| E 性能与包 | 打包工具的完整性检查在合成目录验证过；三个档位完成独立 Metal 数值试验。正式基准将固定条件做三轮，单独统计有效 CPU/GPU 样本 | 普通 Release Player 有效帧样本 0，GPU/CPU 帧毫秒、逐 pass GPU 毫秒、FPS 均 unavailable。当前无 Player ZIP 或其 SHA-256 |
| F 用户验收 | 12 项在 [人工清单](USER_ACCEPTANCE.md) | 全部 Pending，合并由 Graham 决定 |

[环境记录](evidence/environment.json) · [离线 C#](evidence/managed.json) · [离线光栅着色器](evidence/managed-raster.json)

## 独立 double 数值

- 4K 档 s=0.06 m，h=0.12 m，校准质量 0.2139090038 kg。单粒子 40 个 1/120 s 子步后 y=1.041375 m，vy=−3.27 m/s。
- 257 个 ID 放入 512 格，507 个空格、最大桶 252、终项 257。邻居按 ID 集合比对。
- 5³ 压缩格点关闭人工压力后，27 个内部粒子一次迭代正压缩误差均值从 52.5967% 降到 3.2331%，P95 从 52.9134% 降到 10.9116%。边界层另计。7 粒子夹具中开启/关闭人工压力的最大修正差为 5.83508×10⁻⁵ m。
- 小型 64 粒子 CPU 夹具 240 tick 有限且在域内，末态 y=0.027 m。该夹具用于数值回归。
- 定向错误涵盖漏查邻格、中心梯度遗漏、方向反转、压力关闭、使用旧网格、关闭水面遮挡，以及挡板只做端点投影。跨格夹具的 96 个粒子改变 cell，沿用旧 grid 导致 11 组邻居集合错误。解析挡板设在 1.5/3/5 m 时，可见弦长 0/1/2 m；关闭遮挡后中间情况错误地回到 2 m。

[独立参考原始结果](evidence/reference-mac.json)

## 真机 Metal Compute

使用项目的 HLSL 原文件，经 glslang、SPIRV-Cross 生成 MSL，在真实 MTLDevice 下创建计算管线。启动器持有 PBR/FluidLab 共用 flock，等待 GPU 完成和子进程退出。设备 Apple M5 Pro，Metal，命令缓冲完成，正常版本各运行进程退出 0。独立宿主显式构造缓冲和 dispatch 顺序。

- 67 个 uint4，线程组宽 64，首末 x 为 7 和 205，索引 67 的哨兵 x 保持 67。16 字节布局与尾组均命中。
- 131 粒子、17,085 格、三级扫描，末偏移 131。17,161 项邻居判断与暴力参考一致。
- 7 粒子夹具与独立 double 对照，密度最大绝对误差 0.000106503 kg/m³，lambda 误差 2.55×10⁻⁸ m²，开启人工压力的位移最大绝对误差 2.79×10⁻⁸ m。
- 32K 初测中闭闸第 30 tick 有 2 个粒子越闸。旧端点投影的验证退出 1。现有实现对预测和位置迭代修正都检查挡板的首次穿入，40 m/s 定向用例在闭闸被截于 x=−0.182 m，相同路径在抬闸后到达 x=+0.03333 m。该次受审版本的球与盒使用有界子步和端点投影。

| 粒子数 | 闭闸 tick 30 越闸 | 开闸后 tick 120 越闸 | tick 120 正压缩均值 / P95 | 累计修正限幅 |
| ---: | ---: | ---: | ---: | ---: |
| 4,096 | 0 | 2,107 | 0.692% / 2.892% | 16 |
| 16,384 | 0 | 8,607 | 1.221% / 5.172% | 50 |
| 32,768 | 0 | 16,605 | 1.609% / 6.440% | 1,218 |

表内逐粒子统计量为全体正压缩 max(ρ/ρ₀−1,0)，各档在同一固定调度、开闸时间、几何和 120 tick 范围运行。每个抽查点都核对边界、有限值、完整 ID 排列和网格 offset；三类异常计数均为 0。4K 单独延长至 360 tick、25,928 次 dispatch、8 个检查点。该次末态正压缩 P95 为 3.596%，修正限幅累计 17 次，255 个曾到球体下游的稳定 ID 返回上游。桶内整数原子顺序会影响浮点轨迹，独立运行的中间观测可有差异。

[原生夹具](evidence/native-metal-compute.json) · [旧版 32K 失败记录](evidence/native-metal-before-gate-fix.json) · [4K](evidence/native-metal-dam4096.json) · [16K](evidence/native-metal-dam16384.json) · [32K](evidence/native-metal-dam32768.json) · [4K 长程](evidence/native-metal-dam4096-long.json)

## 平台与恢复

Windows AMD64 CI 使用 Python 3.12.10，15/15 项通过。F6 检查点同时通过 Ubuntu 与 Windows，并上传两份独立报告。[Windows 原始数值](evidence/reference-windows.json) · [F6 CI](https://github.com/Graham1019/FluidLab/actions/runs/46675551640)

Windows Player 条件编译在 Mac 对官方参考程序集执行过。Windows x64 构建模块已安装，Windows 实际构建、运行和 GPU 分别待验。Editor 导入阻塞后没有启动 Player 测试或伪造图片。许可恢复后依次执行原样导入、EditMode、PlayMode、Editor 图片、macOS 构建和普通 Player 图形测试，检视图片后再做性能实验，随后尝试 Windows 构建与真机验证。[具体命令](BUILD.md)

Player 自动化将已知屏幕坐标送进正式指针路由，测量捕获与相机位置。物理鼠标与键盘、IMGUI 点击和键盘绕相机由真实窗口操作与用户清单核对。完成记录包含构建或 Editor 源码 SHA 和输入树摘要。
