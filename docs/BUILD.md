# 启动、验证与打包

## 本机启动

Unity Hub 4.0.2、Apple Silicon Editor 6000.3.29f1、Mac Mono 与 Windows Mono 已安装。2026-12-01，Hub 报告本机未登录且没有激活许可，Editor 初始化退出 198。请在 Unity Hub 登录自己的账号，并按实际资格激活已有或适用的 Unity 许可。恢复时先运行以下命令（仓库根目录，Python 3.9 或更新）。

```sh
python3 tools/run.py init
git status --short
python3 tools/run.py editor
```

启动窗口后打开 `Assets/FluidLab/Scenes/FluidLab.unity` 并按 Play。菜单 **FluidLab → Initialize lab** 可重建缺少的场景、三个预设、管线和 Renderer Feature，并保存单一构建场景。工程已经提交可导入的序列化场景和引用。首次真实导入可能升级模板序列化格式和 UPM 文件，核对差异并提交后再构建。默认使用安装目录 `/Applications/Unity/Hub/Editor/6000.3.29f1/Unity.app/Contents/MacOS/Unity`。其他位置用 `--editor` 或环境变量 `UNITY_EDITOR`。

## 资源互斥

图形作业从启动到进程退出均持有 `~/Library/Caches/GrahamGraphicsLab/gpu-validation.lock` 的 OS 独占锁。编辑器交互会一直占用此锁，关闭自己的 Editor 窗口后再启动 PlayMode、Player 或 PBR 测试。同一工程一次只开一个 Editor。构建和导入也通过同一启动器，避免与正式采样重叠。锁超时可通过 `--wait` 延长。项目锁如有冲突，先核实当前打开的项目和进程，并由其所有者正常关闭。

## 分层复现

```sh
python3 tools/check_source.py
python3 tools/check_scene.py
python3 -m reference.check
python3 tools/check_managed.py --editor /Applications/Unity/Hub/Editor/6000.3.29f1/Unity.app
python3 tools/run.py edit-tests
python3 tools/run.py play-tests
python3 tools/run.py editor-images
```

离线 Roslyn 检查只验证类型。EditMode 使用测试运行器，PlayMode 需要真实 Compute、同步读回和非 Null 设备。Editor 图像作业在 Play Mode 运行 fixture、读取实际相机目标并保存 PNG。Editor 的 PNG 取自实际相机 RT。普通 Player 读取呈现后的窗体，包含单独的 Inspect-controls 面板图。每次查看生成的三个预设 PNG、水面遮挡和 resize，记录审阅者与源码 SHA。截图及测试的默认输出按每次运行新建目录。自行传入 --out 时使用空目录。数值通过与人工看图是两个步骤。非 Unity 的 Metal 补充验证位于 `tools/native_metal/`，需要 macOS Command Line Tools、glslang 与 SPIRV-Cross。

## 独立 Player

```sh
python3 tools/run.py build --target StandaloneOSX
python3 tools/run.py validate --target StandaloneOSX --player Artifacts/build/StandaloneOSX/Player/FluidLab.app/Contents/MacOS/FluidLab
python3 tools/package_player.py package --target StandaloneOSX --validate-moved
python3 tools/benchmark.py --target StandaloneOSX --player Artifacts/build/StandaloneOSX/Player/FluidLab.app/Contents/MacOS/FluidLab
python3 tools/run.py build --target StandaloneWindows64
python3 tools/package_player.py package --target StandaloneWindows64
```

每个 build 使用单独的 Editor 进程和显式目标。使用干净且已提交的工作树。先将同目标上一次的 `Artifacts/build/<target>/` 整体移至独立归档目录，再生成下一版。构建前后核对工作树，使用 Release/Mono、CleanBuildCache 和 StrictMode。构建信息通过 StreamingAssets 注入，记录 Git SHA、Assets/Packages/ProjectSettings 树摘要、Unity、URP 和目标。打包核对内外凭据、全文件清单与架构，macOS 只接受 arm64 可执行文件。ZIP 在仓库外含中文与空格的目录中解压核对，匹配系统加 `--validate-moved` 运行验证。Windows 真机使用对应 EXE 路径和相同命令，可用 `--expected-sha` 明确指定构建提交。ZIP、SHA-256、清单和验证输出在 `Artifacts/`。仓库内不含二进制成品。

所有 F6 运行包、真实 Editor 和 Player PNG 尚待合法 Editor 运行。本机或 CI 的普通 Player 启动方式待生成包后分别是双击完整 FluidLab.app 或在完整 Windows 目录中运行 FluidLab.exe。
