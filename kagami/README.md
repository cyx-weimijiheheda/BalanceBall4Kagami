# BalanceBall 多面体物理实验场

实验场由 Kagami 的通用 Player 加载。它包含原创多面体、平地、练习缓坡、墙角和一条 24°、长 8 米的坡道。操控每个固定 tick 读取 Kagami 的动作输入。

| 键 | 动作 |
| --- | --- |
| W / S | 向前 / 向后翻滚 |
| A / D | 左转 / 右转。接触面附近空间不足时，那一步转向会被拒绝 |
| F | 切换多面体和立方体。空间不足时保留当前形态 |
| R | 回到出生点，保留当前形态 |

从出生点沿中线前进即可到达长坡。左侧是练习缓坡，右侧是墙角。

## Linux 构建和试玩

需要 CMake 3.30 或更新版本、Ninja、C++23 编译器，以及 Kagami 的 Wayland 构建依赖。窗口试玩需要支持 Kagami Vulkan 特性的 GPU 和正在运行的 Wayland 会话。

引擎固定在 `bb8448e70454794832a1e17bff791534657f5bb9`。默认使用同级的 `Kagami-balanceball` checkout。本地引擎分支 `feat/script-dynamic-body-controls` 包含该提交。以下命令从游戏仓库根目录运行。

```sh
cmake --preset lab -DCMAKE_CXX_COMPILER=clang++
cmake --build --preset lab
cmake --build build/lab --target balanceball_play
```

引擎 checkout 在其他位置时，配置命令加上 `-DBALANCEBALL_KAGAMI_SOURCE=/path/to/Kagami`。构建会编译 Player 和 cooker，再将原创素材烘焙到 `build/lab/assets`。

## 无窗口验收

```sh
ctest --test-dir build/lab -V
```

测试从烘焙场景启动，检查翻滚、带速转向、墙边拒绝转向、重置和换形时保持下落动量。每个用例都会将输入写入命令日志，从同一快照回放，并比对逐 tick 状态哈希。

长坡测试在坡脚让选定形态静置，再持续输入前进。多面体须在 12 秒模拟时间内进入坡顶区域。立方体重复同一输入，记录登顶时间和最大回滑距离。
