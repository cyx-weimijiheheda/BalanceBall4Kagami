# BalanceBall · 空中航路

## 三关 Demo

在游戏仓库根目录启动主菜单。

```sh
cmake --preset lab -DCMAKE_CXX_COMPILER=clang++
cmake --build --preset lab
cmake --build build/lab --target balanceball_play_campaign
```

- **赤岩渡口** · 开启继电器、越过石桥，再沿坡道到达出口。
- **潮汐泵站** · 绕过推杆，在两处青色台发射过沟，再爬上泵站出口。
- **盐场信标** · 穿越窄桥、换成立方体开启铜闸、弹射过沟并从高台返回回收槽。

菜单可直接选关。通关前两关后按 E 可进入下一关。游戏中按 Esc 打开暂停菜单，可继续、调整画质、渲染比例和垂直同步，或返回选关。

### 场景贴图

关卡资产使用原创石材、铜锈、钢面、盐水和球体涂层贴图。贴图源位于 `kagami/textures`，分为颜色、法线和粗糙度/金属度。构建借助 Python 3 在构建目录生成 glTF 渲染网格，再由 Kagami cooker 烘焙。静态面的 UV 按表面实际尺寸平铺；舞台装饰、实体碰撞和机关变换由场景数据提供。

同一朝向和位置的轴对齐共面矩形会在生成网格时切掉重复面积，构建再检查剩余面片的交集。贴图重复使用整个周期，保留不同几何面的常规 UV 平铺。

运行 `ctest --test-dir build/lab --output-on-failure` 可验证实验场及三关的完整通关输入、回放和后续关卡请求。

## 多面体物理实验场

实验场由 Kagami 的通用 Player 加载。它包含原创多面体、平地、练习缓坡、墙角和一条 24°、长 8 米的坡道。操控每个固定 tick 读取 Kagami 的动作输入。

| 键 | 动作 |
| --- | --- |
| W / S | 向前 / 向后翻滚 |
| A / D | 左转 / 右转。接触面附近空间不足时，那一步转向会被拒绝 |
| F | 切换多面体和立方体。空间不足时保留当前形态 |
| R | 回到出生点，保留当前形态 |

从出生点沿中线前进即可到达长坡。左侧是练习缓坡，右侧是墙角。

## Linux 构建和试玩

需要 CMake 3.30 或更新版本、Ninja、Python 3、C++23 编译器，以及 Kagami 的 Wayland 构建依赖。窗口试玩需要支持 Kagami Vulkan 特性的 GPU 和正在运行的 Wayland 会话。

默认下载 Kagami 上游提交 `2b7b06e4` 对应的公开源码快照，校验 SHA-256 后应用 [仓库内补丁](engine/airways.patch)。以下命令从游戏仓库根目录运行。

```sh
cmake --preset lab -DCMAKE_CXX_COMPILER=clang++
cmake --build --preset lab
cmake --build build/lab --target balanceball_play
```

已有包含相同补丁的本地 Kagami checkout 时，可以用 `-DBALANCEBALL_KAGAMI_SOURCE=/path/to/Kagami` 指向提交 `64ae253b586b34c1869b4ed6ac2605c5d0dc7a07`。构建会编译 Player 和 cooker，再将原创素材烘焙到 `build/lab/assets`。

## 无窗口验收

```sh
ctest --test-dir build/lab -V
```

测试从烘焙场景启动，检查翻滚、带速转向、墙边拒绝转向、重置和换形时保持下落动量。每个用例都会将输入写入命令日志，从同一快照回放，并比对逐 tick 状态哈希。

长坡测试在坡脚让选定形态静置，再持续输入前进。多面体须在 12 秒模拟时间内进入坡顶区域。立方体重复同一输入，记录登顶时间和最大回滑距离。

## 第三关 · 盐场信标

```sh
cmake --build build/lab --target balanceball_play_level3
```

这是一张从盐场平台通到回收槽的独立关卡。沿主线爬上进水廊，在橙色继电器旁按 E 开门，走过两段窄桥，再在压机台换成立方体，按 E 解锁下一段。穿过移动推杆后，在青色台换回多面体，朝对岸按 Space 发射。登上信标台后按 E 开启下行槽，滚过回收区即可通关。

| 键 | 第三关操作 |
| --- | --- |
| W / S、A / D | 翻滚、转向 |
| F | 切换形态。压机台和弹射台可以停下并抬升以留出换形空间 |
| E | 操作当前航段的继电器 |
| Space | 在青色弹射台用多面体形态发射 |
| 左 Shift | 接地刹车 |
| V | 全景 / 跟随镜头 |
| R | 从头重开，清除本轮进度 |

坠落回到最近的检查点，并保留已完成的继电器进度。中文 HUD 使用 Kagami 随附的 Noto Sans SC 字体，许可见 Kagami 的 `assets/fonts/OFL.txt`。

```sh
ctest --test-dir build/lab -R balanceball.level3 -V
```

这项测试从出生点按正常动作输入走完整关，逐 tick 比对回放状态哈希，并检查终点防跳关、落回发射台重试、检查点和重开请求。
