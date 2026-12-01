# Autonomous progress

## Repository and preflight

2026-12-01 Shanghai. The local main branch had no commits or remote. Authenticated GitHub API returned Graham1019 and found no Graham1019/FluidLab repository. Created the private repository, pushed the one metadata commit 32baf96, verified private visibility and default main, then created feat/f0-f6-autonomous. All stages use one cumulative draft. Human review Pending.

Mac arm64, macOS 26.7.3 (25G342), Apple M5 Pro 20-core GPU, system profiler reports Metal support. Python 3.9.6, Git 2.50.1 and gh 2.101.0. No preinstalled Hub, Editor or license found in standard locations. Official Unity release API selected 6000.3.29f1 (96d2fe17529c). Downloading Apple Silicon Editor and Windows Mono module. Device capabilities inside Unity and numerical GPU results require licensed execution.

## F1 checkpoint

F0 source b3b8f2c pushed. F1 introduces the bounded fixed-tick clock, seeded metric lattice, prediction and projection kernels. CPU and actual-device comparisons will be recorded at integration. GPU evidence is pending Editor activation and execution.

## F2 checkpoint

F1 source 3339afb pushed. F2 adds the count/recursive exclusive scan/scatter path and guarded coordinate conversion. The planned CPU checks cover boundary cells, tails and multiple scan blocks, and compare ID sets. Draft PR #1 targets main.

## F3 checkpoint

F2 source 35db8ed pushed. The complete tick driver, GPU PBF system, differential runner and independent Python reference are connected. Each Jacobi iteration rebuilds its grid and reads immutable positions for lambda and correction. Python checked 14 cases, including six directed faults. The GPU test entry includes one 360-tick dam run and explicit readbacks. It awaits Unity execution. Hub 4.0.2 CLI returned LICENSE_NOT_ACTIVE, signedIn=false and licenses=[] (exit 4). No Unity credentials were supplied. Continue with API checks against the exact Editor distribution, native Metal evidence and source-level integration.

## F4 checkpoint

F3 source 9248699 pushed. The custom URP Render Graph feature now records nearest analytic sphere depth, visible chords, edge-aware filtering, normals and a composite writing camera depth. A fixture camera can read both attachments after compositing. The CPU ray oracle passes. Real Editor/Player images remain pending. Official Editor package.json confirms URP 17.3.0. F4 source is being checked against those package interfaces.

## F5 checkpoint

F4 source d588268 pushed. Committed a saved scene with its tagged Game Camera, driver, bench interaction and runtime verification components. Project settings select a single Forward renderer, HDR Linear, MSAA 1, scale 1 and the enabled water feature. The architecture and preset logic are shared by Editor and Player. Serialized URP defaults derive from the official template in the signed Editor package. Versions and dependency edges come from that distribution. An idempotent Editor initializer and EditMode tests are present. These files have not been reserialized by a licensed Editor.

Hub installed 6000.3.29f1 arm64 and Windows Mono. Hub verification returned ok. The lock-held batch initializer exited 198 before project import. Its final diagnostic was "No valid Unity Editor license found. Please activate your license." Source work continued. The supplemental native Metal fixture passed with an actual M5 Pro dispatch and readback (67 lanes, first 7, last 205, guard 67). The first native 32K closed-gate run exposed leakage. Investigating with directed replay and retaining checkpoint distinction.

## F6 checkpoint

F5 source c5871ef pushed. Added three serialized preset cards, ordinary Player and Editor capture routes, relocation/receipt/hash tooling, three-tier benchmarking, CI artifact upload, packaging notices and a 12-item human checklist. Fixed the 32K closed-gate leak in Predict and ApplyCorrection and fixed the bench shader's invalid reserved identifier found by DXC. CPU reference now passes 15/15 with seven directed negative controls. Current numerical Metal results include all three 120-tick tiers and a separate 4K/360-tick run. Current Editor and Windows module installation verified. Source/CPU/Metal values and material limitations are in VALIDATION.md. Release Player benchmarks and packages require a licensed Editor.

The feature scope is frozen. Recovery begins with the owner signing into Hub and activating the applicable license, then running tools/run.py init with the shared lock, reviewing the first Editor migration, and following BUILD.md from EditMode through both platform targets. All human acceptance rows remain Pending. Draft #1 remains for owner review.
