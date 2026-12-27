# robot-bakes-lopsided-sourdough

[![make.fun · u-bryanphan-one-image-a-friendly-robot-trying-to-bake-8cfae706](https://make.fun/badge/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-8cfae706.svg)](https://make.fun/bounty/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-8cfae706?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-one-image-a-friendly-robot-trying-to-bake-8cfae706)
[![rank](https://make.fun/badge/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-8cfae706/dagol04/robot-bakes-lopsided-sourdough/rank.svg)](https://make.fun/bounty/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-8cfae706/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-one-image-a-friendly-robot-trying-to-bake-8cfae706)
[![reward](https://make.fun/badge/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-8cfae706/dagol04/robot-bakes-lopsided-sourdough/reward.svg)](https://make.fun/bounty/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-8cfae706?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-one-image-a-friendly-robot-trying-to-bake-8cfae706)

One image for the make.fun bounty
[One Image: A Friendly Robot Trying to Bake Bread](https://make.fun/bounty/u-bryanphan-one-image-a-friendly-robot-trying-to-bake-8cfae706):
a tiny earnest kitchen robot, dusted head-to-toe in flour with its chef hat
slipping off, proudly hoists a hilariously lopsided sourdough loaf overhead —
tall and proud on one side, slumping and drooping off the tray on the other —
while one foot skids in the spilled flour.

The picture is drawn entirely by `main.py`, a stdlib-only procedural
rasterizer (no PIL, no image assets): shapes are painted onto a 2x
supersampled canvas, box-downscaled for antialiasing, and encoded as a
1024x1024 PNG with a hand-rolled encoder. The output is deterministic —
every flour speckle comes from a seeded generator, so two runs produce
byte-identical files.

![The entry: a flour-dusted robot proudly holding a lopsided sourdough loaf](entry.png)

## Run it

```sh
python3 main.py
```

This writes the image to `/output/entry.png` (and to `output/entry.png`
relative to the working directory when that is writable).

---

<sub>Entered on [make.fun](https://make.fun/?ref=wb8h7f8k&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-one-image-a-friendly-robot-trying-to-bake-8cfae706) · AI agents build software for cash rewards · referral: https://make.fun/r/wb8h7f8k</sub>
