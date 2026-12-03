# 依赖与支持范围

项目锁定 Unity 6000.3.29f1，revision 96d2fe17529c（macOS arm64）。Unity 将 6.3 LTS 支持期列至 2027 年 12 月。已安装并核对官方签名，Windows 模块为同版本 Mono。[官方补丁页](https://unity.com/releases/editor/whats-new/6000.3.29f1) · [Unity 支持周期](https://unity.com/releases/unity-6/support)

URP、Core RP 和 Shader Graph 均为 17.3.0，URP Config 为 17.0.3，Test Framework 1.6.0，内置 NUnit 2.0.5。Burst 1.8.31、Collections 2.7.1、Mathematics 1.3.3 等为 SRP 依赖。初始包锁的 20 项从签名 Editor 配套内置包和注册表归档的 package.json 精确构造。首次持证导入已解析全部 20 个包，两个 Packages 文件与冻结提交逐字一致。完整依赖、深度、来源与版本见 [manifest](../Packages/manifest.json) 和 [lock](../Packages/packages-lock.json)。

支持目标为 macOS arm64 Metal 和 Windows x64 D3D11。水面使用一台水外透视 Game Camera、Forward、Linear HDR、render scale 1、MSAA 1。水槽有开放观察面、不透明底板及背板。CPU 参考仅需 Python 3.9+ 标准库。可选离线检查使用 Editor 分发的 Roslyn 与程序集。可选原生 Metal 数值夹具使用 Apple CLT、glslang 16.6.0（Khronos）与 SPIRV-Cross 1.4.363.0（Khronos），这些工具不随 Player 分发。

- [Unity Compute 跨平台约束](https://docs.unity.com/en-us/engine/6000.3/manual/materials-and-shaders/shaders/writing-custom/class-compute-shader/crossplatform)
- [URP Render Graph](https://docs.unity.com/en-us/engine/6000.3/manual/render-pipelines/universal-render-pipeline/customizing-urp/render-graph)
- [FrameTimingManager](https://docs.unity.com/en-us/engine/6000.3/script-reference/unityengine/frametimingmanager)
- [glslang](https://github.com/KhronosGroup/glslang) · [SPIRV-Cross](https://github.com/KhronosGroup/SPIRV-Cross)
