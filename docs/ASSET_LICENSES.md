# 素材与许可记录

实验台由 Unity 内置立方体和球体组成，底板标尺、颜色、灯光、屏幕空间着色、求解器和交互均由项目实现。没有外部模型、贴图、预录水面、字体或流体插件。界面使用 Unity 内置 GUI。

场景的 Unity 序列化框架、ProjectSettings、URP 配置以签名 Editor 中的 Universal 3D 模板 com.unity.template.3d-cross-platform-17.0.14 为基础，保留其 Unity Companion License 声明。已改为项目专用的渲染器、脚本和场景引用。依赖包原始许可与第三方声明保存在 [licenses](licenses/)。Unity Editor、内置引擎模块和 Player 运行时按 Unity 相应条款使用和分发。仓库保持 private。

求解器公式基于 Macklin 与 Müller 的 Position Based Fluids。屏幕空间表面以解析球深度、厚度、滤波、法线重建和背景合成为基础。实现由本项目编写，签名约束、逐轮重建网格和验证阈值均为本项目选择。[Position Based Fluids](https://mmacklin.com/pbf_sig_preprint.pdf) · [Fluid Simulation in Alice: Madness Returns](https://developer.download.nvidia.com/tools/docs/Fluid_Rendering_Alice.pdf)
