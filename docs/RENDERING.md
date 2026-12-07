# 全分辨率屏幕空间水面

`Assets/FluidLab/Rendering/FluidSurfaceFeature.cs` 为单个透视 Base Game Camera 在 `AfterRenderingSkybox` 录制 Render Graph。场景固定使用 Linear、HDR、Forward、MSAA 1、render scale 1。相机位于水外，使用完整视口。验证目标是 macOS Metal 和 Windows D3D11。透明物体排序、XR、相机堆叠、水下视角和动态分辨率超出首版范围。

每帧只读取 SimulationDriver 已发布的稳定 ID、位置、速度和诊断缓冲。插帧或切换视图时不推进求解。三个 GraphicsBuffer 分别由 Render Graph 导入，在光栅 pass 上声明读取。所有 DrawProcedural 命令在图形队列执行。每粒子的六个顶点组成保守包围四边形，实际轮廓由逐像素透视射线和球的交点决定。可视球半径为 0.78 倍粒距，这是渲染尺度，碰撞半径单独定义。

## 各附件与依赖

下表中的纹理都是相机当前分辨率的单采样 2D 纹理。每帧由 Render Graph 按存活区间创建或复用。滤波、合成都使用显式的整数像素坐标。颜色和线性深度临时附件清零，独立 D32 深度附件清到远平面。

| Graph pass | 读取 | 写入 | 单位和覆盖 |
| --- | --- | --- | --- |
| Opaque snapshot | activeColorTexture、activeDepthTexture 的真实深度子资源 | RGBA16F 场景副本、R32F 不透明眼空间深度 | 包含天空，眼空间深度为正值、单位米 |
| Nearest surface | 已发布粒子缓冲、不透明眼深 | R32F 最近水深、RGBA16F 属性、D32F 最近表面深度测试 | 正交于视线的四边形仅限定光栅区域，SV_Depth 来自球面交点 |
| Visible chords | 位置、不透明眼深 | R32F 厚度，One One 加法 | 眼射线与可见球段相交的长度总和，单位米 |
| Bilateral X、Y | 前一阶段眼深、不透明眼深 | 两张 R32F | 各轴半径三像素，中心无水则保持空；深度差超过 0.7 倍球半径的邻点不参与 |
| Normals | 滤波眼深 | RGBA16F 法线 | 线性眼深反投影到视空间，每轴优先采用深度更接近中心的一侧，孤立边使用同深度切线；xyz 单位法线朝相机、w 为覆盖 |
| Composite | 独立场景颜色、不透明眼深、最近/滤后水深、属性、厚度、法线 | activeColorTexture **及 activeDepthTexture**，两者保留原有像素 | 无水片元丢弃。粒子调试视图写原始球面深度，最终水面及其调试视图写滤波水面深度 |
| Camera attachments（仅验证） | 合成后的两个实际相机附件、场景副本、水面中间纹理 | 两个独立 RGBA32F 结果 | 普通运行和性能路径不包含这次读取或任何纹理读回 |

URP GPU 投影矩阵、逆投影矩阵、ComputeClipSpacePosition 及 LinearEyeDepth 处理纹理方向与 reversed-Z。支持的两种 API 使用 [0,1] 设备深度，合成显式从 GPU 投影后得到 SV_Depth。后续深度测试使用已写入的相机附件。URP 提前生成的 _CameraDepthTexture 可保留不透明深度；依赖该深度副本包含水面的后处理（例如景深）不在当前配置启用。

## 光学口径

每条单位眼射线分别裁剪到近平面、球的入口和出口，再裁到可见不透明表面。即使不透明面穿过球心，前半段仍贡献厚度。重叠球段的长度相加，因此厚度是吸收的近似量。双边平滑保持原始有效性和深度不连续面。水面写回时若滤波把前表面推入挡板，则回退到该像素的未越界输入。

背景取样沿投影后的法线偏移，偏移上限为归一化屏幕宽高的 0.025。候选像素越界或不透明眼深小于水面时，回退到当前位置；采用单个已验证像素以避免插值引入前景。线性空间使用 Beer–Lambert 透射率 exp(−σt)，σ 的 RGB 值为 (1.50, 0.49, 0.24) m⁻¹。视角反射采用水的 F0=0.02037 和 Schlick 近似；反射颜色取实验台解析天空与侧向光。最终显示转换交给 URP。

## 可复核的验证

`FluidSurfaceValidation.Run(camera, record)` 在性能采样之外临时停用展示相机，启用一台使用相同 Renderer 的透视 Game Camera。它创建独立粒子缓冲、均匀灰色不透明板和三张测试 RT。每个用例在逐帧渲染后读取两张测量附件，结束时释放所有临时资源、恢复相机与视图。其记录由 Player 验证启动器收集。用例及预期如下。

- 半径 1 m、球心眼深 3 m 的单球中心最近表面为 2 m，完整中心弦长 2 m。眼深 4 m 的重叠球加入后最近深度仍为 2 m，累加厚度为 4 m。
- 挡板的前表面眼深为 1.5、3、5 m 时，单球可见厚度分别为 0、1、2 m。比较相同灰板背景下最终颜色的红通道，长光程应更暗。
- 关闭球段遮挡裁剪后，同一条穿水挡板断言必须拒绝 2 m 的错误结果。捕获独立负例，随后恢复正常分支。
- 空水体与轮廓外所有像素保留原有 HDR 颜色和相机深度。合成后从实际深度附件读得水面眼深。轮廓内滤波值必须落在有效原始邻域的范围内；前后两层的夹具另按层检查。
- 同一单球状态切至粒子模式后依旧命中解析表面，粒子模式深度写回原始球面。193×145 改为 257×193，再将眼点平移 0.35 m，重新对照离轴射线的解析根。该测试覆盖 RT 重建；普通窗口 resize 另由 Player 验证。
- 真实 Editor / Player 截图、人工视觉验收与上述数值读回各自记在 VALIDATION 和 USER_ACCEPTANCE 中。

算法背景见 [NVIDIA 屏幕空间流体渲染](https://developer.download.nvidia.com/tools/docs/Fluid_Rendering_Alice.pdf)。接口参照 [Unity 6.3 Render Graph 手册](https://docs.unity.com/en-us/engine/6000.3/manual/render-pipelines/universal-render-pipeline/customizing-urp/render-graph) 和 [Unity Graphics 源码](https://github.com/Unity-Technologies/Graphics/tree/6000.3/staging/Packages/com.unity.render-pipelines.core/Runtime/RenderGraph)。仓库中的 C# 和 HLSL 为本项目实现。

本机已在 6000.3.29f1 安装包内的 URP/Core 17.3.0 源码逐项核对 RecordRenderGraph、requiresIntermediateTexture、相机激活附件、UseTexture/UseBuffer、SetRenderAttachmentDepth、DrawProcedural、RTHandles.Alloc 及 GPU 投影辅助函数的签名。此项检查仅覆盖接口，实际导入和着色器执行的结果见 VALIDATION。
