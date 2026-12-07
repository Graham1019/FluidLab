# 数据流与所有者

| 生命周期 | 所有者 | 读写与约束 |
| --- | --- | --- |
| 场景加载 | FluidLab.unity、LabController | 场景保存单一 Camera、侧光与实验组件。Awake 创建带刻度地板、背板、球、盒、挡板和材质，随场景销毁。预设资产指定实验、观察模式和镜头。 |
| 初始化与 Reset | SimulationDriver、ParticleSystemGpu | 先创建和初始化新一代缓冲与诊断，再释放旧一代。等质量粒子按固定 ID 排列，种子为确定性格点，三个档位各自校准尺度。 |
| 用户输入 | LabController.Update、OnGUI | 将指针划分为面板、左键选中的实际球/盒和右键镜头。拖拽时保留拾取偏移。屏幕拖动只改变目标，子步决定实际移动量。 |
| 模拟 tick | SimulationDriver.Update 或 StepOnce | 实时用双精度余量和追赶上限。暂停和验证使用相同单步入口。场景、调试与游戏相机只消费已发布状态。 |
| 子步、位置迭代 | ParticleSystemGpu、GpuGrid | 缓冲属模拟实例；顺序 dispatch 分隔全粒子写入和下一阶段读取。每轮重新计数、递归 scan、散射，再算密度、lambda、位移和投影。最终更新速度及同状态显示属性。 |
| 逐帧渲染 | FluidSurfaceFeature | 在 Render Graph 导入 GPU 缓冲。相机颜色和真实深度附件由 URP 持有，图内临时纹理随相机描述创建，由图管理生命周期。 |
| 状态检查 | ComputeProbe、SimulationValidation、FluidSurfaceValidation、LabVerification | 读回仅用于特定测试和低频健康计数。夹具在模拟与渲染关键界面观测数据。Player 验证、镜头截图、正式性能采样使用独立进程。 |
| 构建与交付 | LabProject、tools/run.py、tools/package_player.py | 精确版本、共享 OS 锁、构建输入树摘要、完整包与外部路径验证。 |

## 代码入口

- 时间推进、参数、内存所有权、网格和独立读回位于 `Assets/FluidLab/Simulation/`。HLSL 位于 `Assets/Resources/FluidLab/Simulation/`。
- 水面 Render Graph 与图形夹具位于 `Assets/FluidLab/Rendering/`。通道、附件和覆盖语义见 [渲染合同](RENDERING.md)。
- 输入和实验台位于 `Assets/FluidLab/Lab/`，已序列化预设位于 `Assets/Resources/FluidLab/Presets/`。Editor 初始化和构建位于 `Assets/FluidLab/Editor/LabProject.cs`。
- Python double 参考从坐标和质量直接计算全对邻域及密度。独立 Metal 主机另行编译并派发项目的 Compute 文件。二者都不需要 Unity Editor 登录。

## 固定镜头演示

1. **Dam Break** 从 4,096 开始，按 G 抬闸，观察下游障碍物两侧的分流与回流。可暂停后切到速度视图。
2. **Stir** 左键点中球后横向拖动，切换 Box 后从另一方向推水。右键拖动绕场景观察，滚轮缩放。
3. **Inspect** 初始暂停，依次切换粒子、密度、速度、邻域数量、网格颜色、深度、厚度、法线、水面。观察 Tick 保持不变，再按句点单步。

指针离开面板时，方向键绕相机，Home 恢复预设镜头，Space 切换运行，R 重置当前预设与档位，F1 收起面板。面板可展开查看掉时、缓冲预算、异常计数、迭代次数和重力倍率。首版的窗口、输入与水面观感仍待真实 Player 和用户验收。
