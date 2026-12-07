# 启动、验证与打包

## 冻结工程与首次导入

使用 Unity 6000.3.29f1、URP 17.3.0 和 Python 3.9 或更新版本。macOS 默认 Editor 位于 `/Applications/Unity/Hub/Editor/6000.3.29f1/Unity.app/Contents/MacOS/Unity`，其他位置用 `--editor` 或 `UNITY_EDITOR` 指定。本机 Unity Personal 已激活。首次原样导入和后续测试触发的迁移见 [F6.2 导入审查](F62_IMPORT.md)。从干净的功能分支检出开始。

```sh
git rev-parse HEAD
git status --short
python3 tools/run.py import
git status --short -- Assets Packages ProjectSettings
```

| 命令 | 对工程的操作 |
| --- | --- |
| `import` | 原样批处理导入后退出。Unity 直接读取已提交的场景、预设、URP 配置和 Renderer Feature。 |
| `editor` | 打开普通 Editor。打开 `Assets/FluidLab/Scenes/FluidLab.unity`，按 Play。退出窗口后继续其他图形作业。 |
| `init` | 按需初始化。完整工程只调用检查；有资产缺失时创建缺项。已存在但读不出的资产会报错。 |
| `force-rebuild` | 显式重写实验室场景、预设、渲染与项目默认值；用于单独的重建试验。Editor 菜单中有对应的确认对话框。 |

启动器把每次作业的命令身份、退出码、日志和输入快照写入 `Artifacts/<job>/<target>/run-…/`。输入快照覆盖 Assets、Packages、ProjectSettings 的 Git 状态、提交树摘要和工作文件实际摘要。原样导入、测试和构建需要干净输入。首次导入若改写序列化或包锁，启动器会报告差异并保留现场。检查 `git diff -- Assets Packages ProjectSettings` 和新增文件，核实 Unity 版本与改写原因，单独提交必要迁移，再从新候选重复原样导入。

图形作业从启动到本次进程退出持有 `~/Library/Caches/GrahamGraphicsLab/gpu-validation.lock` 的 OS 独占锁，包含交互 Editor、测试、构建和 Player 采样。同一项目一次只开一个 Editor。用 `--wait` 等待现有持有者正常退出。

## 校验与取证

```sh
python3 tools/check_source.py
python3 tools/check_scene.py
python3 -m unittest discover -s tools -p 'test_*.py' -v
python3 -m unittest tools.tests.test_dam_gate -v
python3 -m reference.check
python3 tools/check_managed.py --editor /Applications/Unity/Hub/Editor/6000.3.29f1/Unity.app
python3 tools/run.py edit-tests
python3 tools/run.py play-tests
python3 tools/run.py editor-images
```

源码指纹校验需要包含原始 Review 和生成提交的 Git 历史。EditMode 检查场景、管线、两次初始化的输入一致性以及 Water Normals 着色器的两个编译阶段。PlayMode 使用真实计算设备读取 typed buffer、数值夹具、长程样本和 32K 贴底切盒结果。Editor 图片取自实际 Game Camera。离线光栅检查命令为 `python3 tools/shader_check/raster.py --editor <Unity.app> --dxc-headers <v1.8.2505.1头文件目录>`；Windows SDK 的 Compute 编译使用 `python tools/shader_check/d3d11.py --report d3d11-compute.json`。独立 M5 Pro 夹具、三档溃坝及长程命令见 [Metal 验证](../tools/native_metal/README.md)。

## Release Player

以下命令在 macOS 项目根目录执行。首行把预期提交固定为当前候选，每个入口也独立核对其输入摘要。

```sh
candidate=$(git rev-parse HEAD)
player=Artifacts/build/StandaloneOSX/Player/FluidLab.app/Contents/MacOS/FluidLab
python3 tools/run.py build --target StandaloneOSX --expected-sha "$candidate"
python3 tools/run.py validate --target StandaloneOSX --expected-sha "$candidate" --player "$player"
python3 tools/package_player.py package --target StandaloneOSX --expected-sha "$candidate" --validate-moved
python3 tools/benchmark.py --target StandaloneOSX --expected-sha "$candidate" --player "$player"
```

构建使用 Release、Mono、CleanBuildCache 和 StrictMode。默认构建目录需为空。保留旧构建时先完整移动其目录，或用 `--out` 选择新目录并将它传给打包器的 `--build-dir`。构建完成后记录整个 Player 清单、内外 build-info.json、架构、Unity 与 URP 版本。验证和采样会核对提交、输入摘要、目标、配置、完整负载和新运行 ID。日志、截图哈希、基准原始轮次均需属于本次运行。macOS 自动验证用进程局部的 1× 窗口，在同一暂停 tick 捕获 1280×720 和 961×573 的真实 Water 合成。普通启动和 benchmark 继续使用默认显示配置。

`package --validate-moved` 在仓库外的中文空格目录解压并核对完整清单，以解压目录中的 Player 为工作目录实际启动。发布到本机 `Artifacts/packages/` 的内容含 ZIP、SHA-256、回执和移动验证证据。人工验收时另行解压完整 ZIP，Finder 双击其中的 `Player/FluidLab.app`。Windows 使用 `--target StandaloneWindows64`、`Player/FluidLab.exe` 和开发机上记录的同一完整 SHA，在 Windows x64 上运行验证与移动包测试。

验收顺序为两次原样导入、EditMode、PlayMode、Editor 截图、构建、Player 验证、移动包验证。三个预设的图形验收使用 4K；性能实验另行测量三个档位。性能结果单独记录，人工验收由 Graham 在已验证的 ZIP 上逐项填写。[人工验收清单](USER_ACCEPTANCE.md)
