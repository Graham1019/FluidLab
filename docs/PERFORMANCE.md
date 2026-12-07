# 普通 Player 性能实验

当前 E 层为 **Not run**。三个档位均完成了 Mac 功能验收，标准化的普通 Player 帧时间实验仍待执行。[F6.2 验收回执](USER_ACCEPTANCE.md)三档的有效性能样本数均为零，暂无帧率、GPU 毫秒或优化收益。初始选择 4,096 便于先做低档正确性验收。Mac CPU 参考、独立 Metal 验证和 Windows CPU CI 的适用范围见 [VALIDATION](VALIDATION.md)。

## 运行协议

在目标机器使用非 Development 构建并关闭本任务及 PBR 线启动的持续渲染窗口。两个项目的图形验证、重型导入和构建应通过约定启动器串行执行。对未纳入共享锁的重型负载，待其结束再测。以独立进程运行下列命令，macOS 示例中的文件名以 Info.plist 的 CFBundleExecutable 为准。

```sh
python3 tools/benchmark.py --expected-sha "$(git rev-parse HEAD)" --target StandaloneOSX --player "Artifacts/build/StandaloneOSX/Player/FluidLab.app/Contents/MacOS/FluidLab"
```

Windows x64 使用 `--target StandaloneWindows64 --player Artifacts/build/StandaloneWindows64/Player/FluidLab.exe`。启动器实际取得 OS 锁后创建子进程，并等待退出；普通 Player 的功能验证和截图在独立的 4,096 粒子前置验证进程执行。失败会阻止性能采样。所有采样轮使用单个固定透视镜头、开闸的 Dam Break、水面视图、固定 1/60 s tick、两个子步、三次位置迭代、全分辨率 Forward HDR、MSAA 1。启动参数请求 1280×720 窗口，报告记录实际相机像素尺寸。锁定每个显示帧只推进一个固定 tick；诊断读回、界面、用户输入和截图关闭。采样设置 vSyncCount=0、targetFrameRate=−1，操作系统呈现和显示器仍可能限制帧率。

采样开始前，脚本将预期提交解析为完整 SHA，核对内嵌与外部构建凭据、目标平台、Release 配置、输入摘要和完整 Player 文件清单。前置验证和九轮采样须使用相同的二进制清单摘要。每次新进程产生独立的运行 ID，写入日志、完成记录和采样文件。evidence-receipt.json 保存实际工作目录及原始文件的 SHA-256。每个进程均从该构建的 Player 目录启动。

每档每轮从相同预设重置，至少 5 秒预热、10 秒测量，共三轮。默认 tick 1–360 预热、361–1260 采样。任一轮的秒数不足时，批处理延长固定 tick 区间，从第一档重做以保持九轮条件一致。保留尝试目录，只将同一组时长、分辨率、镜头、版本的完整九轮写入 `Artifacts/benchmark/run-*/summary.json`。每档每轮 `round-1.json` 等文件保存所有原始样本。单独调用 `tools/run.py bench` 只产生单档原始记录，批处理才核准完整实验。

## 指标

| 字段 | 口径 |
| --- | --- |
| wallMs | 两个连续采样点间的实时时钟差，含呈现、排队与等待 |
| cpuSubmitMs | 主线程发起一个完整 SimulationDriver.StepOnce 的耗时，包含 API 调用可能造成的等待 |
| cpuFrameMs、mainThreadMs、renderThreadMs | Unity FrameTimingManager 完成帧的 CPU 总帧、主线程、渲染线程时间 |
| gpuFrameMs | FrameTimingManager 报告的整帧 GPU 时间，取决于后端及设备支持 |
| allocatedBufferBytes | 此模拟实例创建的 GraphicsBuffer 字节总数 |

FrameTimingManager 可能延迟返回。表中硬件时间以实际 frameStartTimestamp 去重，原始记录的 tick 表示**读取时刻**；前 16 个测量帧不接收缓存结果。零、缺少或重复的记录不会进入 GPU/CPU 统计。每个指标、每一轮分别保存有效样本数、算术平均、中位数与最近秩 P95。空序列标为 unavailable。每轮还记录 IsFeatureEnabled、supportsGpuRecorder、设备/API、构建标识。未取得 GPU 时间仍可报告其余独立指标。邻域与约束分别标记 FluidLab.Neighborhood、FluidLab.Constraints，每个 Render Graph 阶段有 FluidLab.Rendering 名称。Unity GPU Profiler、Xcode Metal Capture / Windows GPU 工具如需 Development 或插桩运行，须另存专项实验。此基准逐 pass GPU 毫秒为 unavailable。[Unity FrameTiming 字段](https://docs.unity.com/en-us/engine/6000.3/script-reference/unityengine/frametiming) · [GetLatestTimings](https://docs.unity.com/en-us/engine/6000.3/script-reference/unityengine/frametimingmanager/getlatesttimings)

## 静态内存预算

以下为当前 C# 分配公式，使用 float32 的格子尺寸向上取整。每个粒子六个 float4 状态流和一个 uint 稳定 ID 索引，共 100 字节。其它分配包括 counts、offsets、cursors、四个诊断计数器与各级 scan 暂存。重建档位时先分配下一实例，再释放上一实例；切换过程中两代可短暂共存。

| 粒子数 | 格数 x × y × z | 模拟缓冲预计字节 | Player 内存峰值 |
| ---: | --- | ---: | --- |
| 4,096 | 27 × 15 × 14 | 478,024 | 未实测 |
| 16,384 | 43 × 24 × 22 | 1,912,312 | 未实测 |
| 32,768 | 54 × 30 × 27 | 3,804,464 | 未实测 |

九张全分辨率中间纹理格式合计按 48 B/像素估算，1280×720 时约 42.2 MiB；Render Graph 可按存活区间复用，实际峰值依后端、对齐和分配器变化。URP 相机目标、系统内存、回读测试及其他驱动开销另计。性能瓶颈和可展示规模待完整实验后确定。

三档另有原生 Metal 120 tick 数值结果和 4K 360 tick 长程结果，见 [验证记录](VALIDATION.md)。该实验没有摄像机、URP 合成或窗体呈现，未纳入帧时间采样。
