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

## Reviewed handoff

| Stage | Pushed checkpoint | Evidence and remaining gate |
| --- | --- | --- |
| Bootstrap | 32baf96 | Sole main commit, default branch confirmed |
| F0 | b3b8f2c | Original Compute source passed native Metal fixture. Unity dispatch and display pending license |
| F1 | 3339afb | Reference clock, native motion and obstacle fixtures passed |
| F2 | 35db8ed | Native scan, ID permutation and 17,161 neighbor decisions passed |
| F3 | 9248699 | Double fixtures, native three-tier dam and separate long run passed on final corrected kernels |
| F4 | d588268 | Graph integrated, CPU optics and offline stages passed. Camera attachments and images pending |
| F5 | c5871ef | Scene and assets wired, offline managed and serialized contracts passed. Player input pending |
| F6 | bf418fd | Numerical fix, three-tier evidence and build/benchmark/package tools. Actual build, relocation, performance and owner review pending |

Post-F6 review hardened Player stripping references, verification provenance, interactive Editor lifetime, named-test accounting and recovery after a license failure leaves an unowned UnityLockfile. The launcher checks active open handles on macOS and leaves Unity's own admission mechanism in place. A fresh evidence directory prevents stale screenshots or results from being reused. The cumulative draft is https://github.com/Graham1019/FluidLab/pull/1.

Verified checkpoint bf418fd CI on Ubuntu and Windows. Downloaded Windows AMD64/Python 3.12.10 report (15 passing cases) from run 46675551640. The lock recovery retry launched the real Editor and again exited 198 at license validation; no Unity import took place. Isolated launcher fixtures reject unrelated passing tests, accept the named EditMode and PlayMode rows, and confirm an unlimited interactive session timeout.

## F6.1 review remediation · 2026-12-03

Local, remote and Draft PR #1 started at c9dfe5dc9b5ef2432a7d9be5b0449bc9080cbeab. The independent review chat contained all six inline findings and the additional P3. The PR review and issue-comment APIs contained zero published comments. F6.1a splits read-only validation of complete assets from missing-asset initialization and explicit forced regeneration. An EditMode regression snapshots Assets, Packages and ProjectSettings across two calls. Its Unity execution depends on the Editor license.

F6.1 implementation checkpoints on feat/f0-f6-autonomous: 0422ff4 for initialization, a49d32e for swept collision and the upstream gate plane, f5678ef for authenticated and relocated Player runs and Water resize, 945f508 for managed provenance, 6591d6b for the pre-FXC validation source, and 9802f9f for fail-closed evidence and actual readbacks. The full matrix records every original location and operational gate. Source inputs were frozen after validating the active URP renderer and checking the evidence inputs before and after collection.

On the measured source, the CPU reference passed 21 cases, native Metal CCD passed 28/28 compared with 12/28 failures on the reviewed shader, and the native dam passed all three tiers plus 4K/360 ticks. The fresh Editor import exited 198 in license validation with identical clean input snapshots. No tests ran within Unity. Player ZIP, moved execution, images, timings and all 12 owner acceptance items remain open. Use the current BUILD.md import-first sequence on license recovery. See [review matrix and readbacks](F61_REVIEW.md).

Windows SDK 10.0.26100.0 caught FXC X3500 while compiling Predict at the original F6.1 handoff. Commit e5a8abc changed the two dynamically indexed vector writes to fixed components. The frozen import and all local numerical and compiler reports were rerun on that source. The original failed [Windows job](https://github.com/Graham1019/FluidLab/actions/runs/47050939559/job/144062406017) remains available. The latest validation table in F61_REVIEW.md supersedes the earlier F6.1 measurements.

## F6.2 licensed import and R2 reconciliation · 2026-12-03

The licensed Mac import of 847f0f3 exited 0 and changed eight project inputs. The original log and four receipts remain in Artifacts/import/StandaloneOSX/run-1796285944206699000. Artifacts/f62/first-import retains the original files, patch and compiler workers. Commit 5c5c28e accepts seven engine/URP settings and excludes only the generated local UPM policy. Subsequent commits repair the Metal Normals diagnostic, ordinary partial initialization, source/payload provenance, the 4K validation request, and floor clearance on shape changes.

The independent reviewer cleared e0ce8c9 after the original three P2 and two P3 findings. Two imports and two ordinary initializations exited 0 with identical inputs. The first EditMode XML passed all four cases but serialized the pipeline to version 13. Commit 8708a1e preserves that migration. PlayMode at 79bbb26 passed three tests including the 32K GPU floor case, then saved PlayerSettings v28 and the default scene-template settings. Commit ffa9f4f freezes those changes. Each retained run includes the original XML, before/after snapshots and process status. The F6.2 report records the subsequent qualification and links the generated evidence. The twelve owner checks remain Pending.

Commit 11534a9 delayed the first Editor capture until the Search initialization callback ran. The first strict build then materialized five URP and Player defaults, accepted in 85251f6. Commit 2f66fb3 kept the Burst debug sidecar with build evidence and out of the payload. The first Retina Player rounded the requested odd size to 962×574. Commit 1025252 selected a process-local 1× window for validation. Both real Player launches passed the original 961×573 check at paused tick 1. The normal Player preference read the same before and after the two formal validations.

The independently checked 1025252 package completed stable import and initialization twice each, EditMode 4/4, PlayMode 3/3, three-preset Editor capture, nine Water readbacks in each environment and authenticated execution from a Chinese path with spaces. Its ZIP SHA-256 is 577f8201d94e1e80b279d5a1bb553f7e9f122bf0612be01d9984792991b27394. The [qualification receipts](evidence/f62/qualification.json) identify the tested source. The current delivery SHA and its exact archive are listed on [Draft PR #1](https://github.com/Graham1019/FluidLab/pull/1). Formal Player timing and Windows GPU runs remain unmeasured.

## F6.2 R3 and owner acceptance · 2026-12-07

Graham accepted F01–F12 on the frozen Apple M5 Pro / Metal ZIP. Its SHA-256 is `7fc31288779d5cbb2635e1adecbd597cba0922aee6915fb89d1ea4ee047592d2`. The [signed-off checklist](USER_ACCEPTANCE.md), [exact build qualification](evidence/f62/qualification-3425e486.json) and [R3 review](F62_R3.md) distinguish the accepted build from the earlier 1025252 rehearsal. This checkpoint adds documentation and verification records only. The owner authorized a merge commit and a private macOS arm64 release after the exact-head checks and post-merge verification. Source, tag and distributed attachment identities can be followed from [PR #1](https://github.com/Graham1019/FluidLab/pull/1).
