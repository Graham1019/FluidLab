# FluidLab

一个可开闸、拖动球或盒并查看水体内部数据的三维 GPU 流体实验室。C# 调度有界均匀网格与 HLSL Position Based Fluids，URP Render Graph 合成屏幕空间水面。主目标为 macOS arm64 Metal，副目标为 Windows x64 D3D11。

**当前交付**　F6.2 已在 Apple M5 Pro 上完成首次 Unity 导入审查和 R2 修复。完整的导入、真实运行资格和候选包状态见 [本轮记录](docs/F62_IMPORT.md)。默认人工验收使用 4,096 粒子。

## 启动与操作

在已激活 Unity Personal 的 Mac 上，从干净的功能分支检出运行以下命令，打开 `Assets/FluidLab/Scenes/FluidLab.unity` 并按 Play。

```sh
python3 tools/run.py import
python3 tools/run.py editor
```

| 实验 | 操作 |
| --- | --- |
| Dam Break | 按 G 抬闸。在水面、速度和网格视图观察水流通过障碍后的回流。 |
| Stir | 左键拖动球或盒。右键或方向键绕镜头，滚轮缩放，Home 恢复镜头。 |
| Inspect | 暂停同一状态，查看粒子、密度、速度、邻域、网格、深度、厚度、法线和水面。句点单步，Space 运行/暂停，R 重置，F1 收起面板。 |

## 从证据开始

- [F6.1 修复矩阵与实测数值](docs/F61_REVIEW.md) · [F0–F6 验证](docs/VALIDATION.md) · [环境与后续恢复](docs/AUTONOMOUS_PROGRESS.md)
- [启动、构建与外部路径打包](docs/BUILD.md) · [性能条件和内存预算](docs/PERFORMANCE.md)
- [运行架构与固定镜头演示](docs/ARCHITECTURE.md) · [数值合同](docs/SIMULATION_MODEL.md) · [水面管线](docs/RENDERING.md)
- [路线图](docs/ROADMAP.md) · [依赖](docs/DEPENDENCIES.md) · [素材许可](docs/ASSET_LICENSES.md) · [人工验收](docs/USER_ACCEPTANCE.md)
