# Research Track Runtime Boundary

This directory records algorithm choices and promotion gates for the 52-week research track. It intentionally contains no direct robot command publisher.

Recommended libraries:

- Sequence/world model: PyTorch, Lightning or Accelerate, Hydra/OmegaConf.
- RL baseline: Gymnasium, MuJoCo and Stable-Baselines3 for PPO/SAC/TD3.
- Large-scale simulation: Isaac Lab in its own pinned container.
- Imitation learning: LeRobot datasets, ACT and Diffusion Policy reference implementations.
- Evaluation: fixed replay manifests, three or more seeds, confidence intervals and failure taxonomy.

The path to real hardware is always:

```text
simulation -> offline replay -> shadow mode -> human approval
-> Task Orchestrator -> deterministic Safety Runtime -> limited on-site test
```

The current deployed `VLA Gateway 1.0` is shadow-only. PPO, SAC, TD3, ACT, Diffusion Policy, OpenVLA and Isaac Lab are curriculum candidates, not trained Ginger production capabilities.

