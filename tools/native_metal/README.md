# macOS Metal 数值验证

运行环境为 Apple GPU、macOS Command Line Tools、Python 3、glslang 和 SPIRV-Cross。两个开源工具仅在本机将项目原始 Compute HLSL 转为 SPIR-V、MSL；生成文件留在临时目录。编译时从 SPIR-V 反射取得存储绑定、常量偏移和线程组宽度。Objective-C 测试进程用 MTLDevice 创建真实管线，在图形设备上按顺序提交并读回缓冲。主机使用系统 flock 获得与 Unity/PBR 共用的 gpu-validation.lock，Metal 子进程继承同一打开文件描述，诊断检查结束后释放。超时只终止本次启动的子进程。

```sh
python3 tools/native_metal/check.py --prepare-only
python3 tools/native_metal/check.py --out Artifacts/native-metal/fixtures.json
python3 tools/native_metal/dam.py --count 4096 --ticks 120 --out Artifacts/native-metal/dam4096.json
```

同一条溃坝命令可更换粒子数为 16384 或 32768，也可选择 90 至 360 个 tick。脚本加载的 HLSL 输入会随报告记录 SHA-256。关闭状态推进 30 tick，随后依照展示场景相同的子步限速升闸。验证最终的粒子 ID 置换、各采样的有界性、有限性、闸门和球体约束，以及出流。正压缩误差取所有粒子 max(rho/rho0−1,0)，P95 使用 nearest-rank。每个粒子和每轮修正可能触发一次修正限幅，报告给出累计次数。球后方与回流计数用有序采样时刻及稳定 ID 计算，未采样时段的穿越不会计入。参数采用同一米制模型，主机分别执行原生调度和 Unity C# 调度，浮点舍入和桶内顺序允许产生数值差异。

`check.py` 的 67-ID 案例检查 16 字节布局、GPU 尾线程与哨兵；三层 scan、跨格及恰在半径边界的暴力邻域测试逐项比对。PBF 的密度、lambda 与人工压力开关两组位移均与独立 Python double 夹具比对。Motion 用例覆盖重力、两种障碍中心、可穿越整块挡板的高速粒子和已开启的闸底空隙。完整项目的 URP、场景、输入、Unity 导入和 Player 验证仍需持有效许可的 Editor。此路径不产生画面和性能结论。

工具项目和许可见 [glslang](https://github.com/KhronosGroup/glslang) 和 [SPIRV-Cross](https://github.com/KhronosGroup/SPIRV-Cross)。

## F6.1 碰撞与来源验证

在功能分支的冻结提交上运行，当前报告记录源码提交、输入文件 SHA-256、测试主机二进制和每个内核实际使用的 MSL 摘要。审查版本对照从 Git 读取该提交的 Motion.compute，用同一版夹具和 double 参考测试；报告分别列出 Shader 与夹具所属的提交。以下第一条命令预期退出 1。

```sh
python3 tools/native_metal/ccd.py --reviewed-baseline --out Artifacts/native-metal/before-ccd.json
python3 tools/native_metal/ccd.py --out Artifacts/native-metal/ccd.json
python3 -m unittest tools.tests.test_dam_gate
```

定向测试读回 Predict、ApplyCorrection 与 CommitVelocity，在球和盒的双向高速穿越、粒子半径内外擦边、切线、移动障碍物、初始重叠及静止接触时与 double 参考对照。PBF 位置迭代使用障碍物的子步末位置。三档 Dam Break 报告保留各采样点球体穿入数、闭闸上游平面违规数、下游粒子数、正压缩以及累计限幅次数；闭闸上游面的容差为 1e-5 m。
