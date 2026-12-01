# FluidLab development

F0–F6 run continuously on feat/f0-f6-autonomous, with meaningful ordinary commits, evidence and recovery notes in docs/AUTONOMOUS_PROGRESS.md. Keep one cumulative draft into main. Human acceptance stays Pending until Graham performs it. Graham decides whether to merge. The one main bootstrap is reserved for repository metadata.

One integrator owns Editor imports, scene/settings and .meta files. Only one Unity process may open this project. Hold the shared OS file lock at ~/Library/Caches/GrahamGraphicsLab/gpu-validation.lock throughout graphics tests, window automation and performance runs, including shutting down our own drawing processes. Coordinate heavy imports during sampling. Never reclaim a lock by unlinking it or terminating another workflow.

Record CPU references, Unity import, real Compute, standalone Player, performance and human acceptance separately. Keep evidence tied to source and binary provenance. No force push, auto-merge, release or direct feature work on main.
