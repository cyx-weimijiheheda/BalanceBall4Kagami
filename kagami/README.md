# BalanceBall4Kagami 构建与验收

## Unity 原图导入

按 Unity [构建清单](../ProjectSettings/EditorBuildSettings.asset) 读取三张正式场景，展开预制体和父子变换，将原网格、材质、贴图和 BoxCollider、MeshCollider 数据转换为 Kagami 资产。第三关读取当前的安菲尔德版场景。场馆和赛道来自场景引用的原资产。

| 关卡 | Unity 场景 | 启动目标 |
| --- | --- | --- |
| 浮空庭院 | [L001_FloatingCourtyard.unity](../Assets/Scenes/L001_FloatingCourtyard.unity) | `balanceball_play_unity_level1` |
| 高处遗迹 | [L002_HighRuins.unity](../Assets/Scenes/L002_HighRuins.unity) | `balanceball_play_unity_level2` |
| 螺旋遗迹 | [L003_SpiralRuins.unity](../Assets/Scenes/L003_SpiralRuins.unity) | `balanceball_play_unity_level3` |

在仓库根目录配置 `lab` 后，运行 `cmake --build build/lab --target balanceball_play_unity` 打开原版三关选关菜单，或使用上表目标直接进入指定关卡。三个场景均列为游戏根资源，打包时不会遗漏后续关卡。原图导入需要 CMake 选中的 Python 能加载 PyYAML，并需要 PATH 上的 Assimp CLI 读取 FBX。系统 Python 已安装 PyYAML 而构建使用其他解释器时，可在配置时指定 `-DPython3_EXECUTABLE=/usr/bin/python3`。

导入资产写入 `build/lab/unity/assets`，不入库。同目录上一级的 `unity-import-report.json` 记录了场景来源、坐标范围、出生点和机关对象。第三关的原始路线见 [场景规划](../docs/第三关.md)，实机画面见 [截图索引](../docs/screenshots/README.md)。

### 原图操作

| 按键 | 操作 |
| --- | --- |
| W / S、A / D | 向前或向后翻滚、左右转向。立方体和其他多面体原地转向为每秒 45°，边滚边转为每秒 35°。足球分别为每秒 60° 和 45° |
| F | 在原场景的转换区换形 |
| Q / E | 镜头分别向左、向右环绕。足球在发射区瞄准时分别降低、升高仰角 |
| Space | 以足球形态在发射区接地时发射 |
| C | 清除环绕角，镜头回到球的朝向 |
| 左 Shift | 接地刹车 |
| V | 切换跟随和全景镜头 |
| R | 重新加载当前关卡 |

用 Q/E 转动跟随镜头后，W/S 以画面前后为基准，A/D 以画面左右为基准。按 C 恢复随物体朝向的跟随镜头。

旗帜旁标有检查区的铺面可保存本轮重生点。落稳后会点亮该检查点的 Unity 原有标记，熄灭上一个，并在 HUD 显示「检查点已记录」。三关分别导入了 2、3、21 处检查点亮灯。第三关下落到检查点下方 5 米会重生，正常滑梯下行除外。跌入下方界线时也会重生。R 会重新加载整关。

### 原图验收

已在 Kagami `64842ce` 上实机加载三张原图，B390 / Mesa ANV 26.3.2 的 Vulkan Sync 冒烟三关均正常退出且无校验诊断。下列无窗口命令分别检查三关的原出生点碰撞、前进输入、Q/E 环绕、C 回正、V 切镜、R 请求重开本关和逐 tick 回放。

```sh
cmake --build build/lab --target balanceball_unity_assets balanceball_lab_test
for map in unity-0 unity-1 unity-2; do
    build/lab/balanceball_lab_test build/lab/unity/assets "$map" || exit
done
```

原场景的检查点、换形区、草皮、钥匙门、遗物、摆锤和部分踏板已接入运行时。第三关保留了安菲尔德升降井的原版盖板，外观与碰撞同步开合。六种形态使用原 Unity 碰撞网格、尺寸和质量。部分渲染材质仍用临时默认材质。

三关导入共 30 盏原场景灯，包含各关主光、安菲尔德的四盏球场聚光灯及二十三盏迷宫点光源。位置、方向和聚光锥角取自 Unity 场景，强度按浮空庭院主光 90 klx 统一标定。原版球场灯具的 HDR 自发光倍率也随材质导入。

导入工具从原来的 Ember Dusk 和 Anfield Dusk 天空着色计算生成 HDR 环境图，保留日落方向、云层和安菲尔德地平线。前两关的多面体太阳固定在 Unity 场景的起始姿态。雾使用包围关卡的有限体积，第三关沿用原指数雾密度，前两关在原线性雾的中点匹配透射率。天空和雾已在 Intel Arc B390 上离屏渲染，Vulkan 同步校验无诊断。[三关当前截图](../docs/screenshots/README.md#unity-原图导入)

完整输入回归从原出生点开始，按正常输入通关并核对逐 tick 回放。前两关同时核对下一关请求。

```sh
for map in unity-0-full unity-1-full unity-2-full; do
    build/lab/balanceball_lab_test build/lab/unity/assets "$map" || exit
done
```

当前版本第一关在第 3631 tick 零坠落到达终点。第二关用时 4505 tick，在摆锤处坠落一次，回到坡顶旗帜后继续通关。

第三关的当前输入记录位于 `kagami/tests/unity-2-replay.txt`。经四圈环道、双层迷宫钥匙、锁门、升层、八处草皮、攀岩、钢丝、塔顶和滑道到达足球终点，耗时 47245 tick、12 次检查点重试，升层、攀岩和滑道三个必要进度均触发。验收范围尚未覆盖所有可选路线、实体 Windows GPU、HDR 和 GPU-assisted validation。

可选机关专门使用原场景中的真实碰撞体及传感器定位测试，不代替从出生点完整探索可选支路。验收四把钥匙与四扇锁门（单钥匙槽、缺钥匙拒绝开门、开门消耗）、五件遗物（只收一次、坠落保留、新关卡重开复位）、第二关尖刺伸缩及触碰重生、第三关循环与一次性落板掉落和复位，均核对逐 tick 回放。落板碎裂阶段与碎片动画仍未完整复刻。

```sh
for map in unity-0-inventory unity-2-inventory unity-1-traps unity-2-traps; do
    build/lab/balanceball_lab_test build/lab/unity/assets "$map" || exit
done
cmake --build build/lab --target balanceball_unity_menu_test
build/lab/balanceball_unity_menu_test build/lab/unity/unity-campaign.game.json build/lab/unity/assets
```

菜单测试使用 Kagami 实际 Player 菜单和打包依赖解析，核对三枚按钮定位到正确的原版根场景。选关菜单也已在 B390 / Mesa 26.3.2 的隔离 Wayland 窗口执行 Vulkan Sync 加载、绘制及正常退出。

## 《空中航路》原创 Demo

在仓库根目录配置 `lab` 后，运行 `cmake --build build/lab --target balanceball_play_campaign`。主菜单可选择赤岩渡口、潮汐泵站和盐场信标。前两关通关后按 E 进入下一关，关内按 Esc 打开暂停和画面设置。[原创 Demo 截图](../docs/screenshots/README.md#空中航路原创-demo)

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

需要 CMake 3.30+、Ninja、Git、Python 3、Clang 19+ 或 GCC 14+。Linux 需要 Wayland Client、Wayland Protocols、xkbcommon、libdecor、libudev、PipeWire 和 ALSA 的开发包，以及 `wayland-scanner`。窗口试玩需要支持 Vulkan 1.4、硬件光线查询和 mesh shader 的 GPU，以及正在运行的 Wayland 会话。

首次配置需要联网。默认下载 Kagami 官方主线提交 `64842ce1f6434ed97d9a58255254a2f482cf037c` 的公开源码快照并校验 SHA-256，不再应用 [历史兼容补丁](engine/airways.patch)。命名关卡启动和 Luau 刚体控制已由上游 #549、#550 提供。旧构建可保留；切换时建议使用新的构建目录。以下命令从游戏仓库根目录运行。

```sh
cmake --preset lab -DCMAKE_CXX_COMPILER=clang++
cmake --build --preset lab
cmake --build build/lab --target balanceball_play
```

已有官方 Kagami checkout 时，可以用 `-DBALANCEBALL_KAGAMI_SOURCE=/path/to/Kagami` 指向同一固定提交 `64842ce1f6434ed97d9a58255254a2f482cf037c`。两种配置使用同一源码；构建会编译 Player 和 cooker，再将原创素材烘焙到 `build/lab/assets`。

## 实验场与原创 Demo 验收

```sh
ctest --test-dir build/lab -V
```

最新固定主线上的四项 CTest 均通过。测试从烘焙场景启动，检查翻滚、带速转向、墙边拒绝转向、重置和换形时保持下落动量。每个用例都会将输入写入命令日志，从同一快照回放，并比对逐 tick 状态哈希。

长坡测试在坡脚让选定形态静置，再持续输入前进。多面体须在 12 秒模拟时间内进入坡顶区域。立方体重复同一输入，记录登顶时间和最大回滑距离。

## 原创 Demo 第三关 · 盐场信标

```sh
cmake --build build/lab --target balanceball_play_level3
```

盐场信标的可玩场地横向约 80 米，东侧迷宫 52 × 42 米，最高档案台离出生平台约 44 米。

1. 开启进水闸，走过双钢丝、停靠台和单钢丝。钢丝本身提供支撑，停靠台有重试点。开压机闸后从草皮飞过水道。
2. 在东侧地面的青色标记处进入过滤迷宫。入口分成南侧过滤室和北侧炉房两线。南线沿小房间的侧门穿行，北线经过会来回移动的炉房推杆，两线在东侧并回。侧巷里有遗物岔路，也有隔着墙能望见钥匙房的死路。拿到钥匙后，南侧两道回程门和登顶后的高抛井解锁。
3. 换足球，以约 78° 发射到高层接球台。向东可走三段折返坡到档案台。主线从接球台向前落回盐场，越过末段盐渠，进回收门前换回足球。

五件青色遗物分别布置在入口支路、钢丝停靠台、东侧迷宫的两处侧廊和高处档案台。接触就会收集，HUD 显示本轮数量。检查点重生保留遗物，按 R 重开时清空。遗物计数独立于钥匙和通关。

| 键 | 第三关操作 |
| --- | --- |
| W / S、A / D | 翻滚、转向 |
| F | 在转换站换成门架标示的形态 |
| E | 操作当前航段的继电器 |
| Q / E | 足球在青色草皮上时，Q 降低仰角，E 升高仰角。其他形态用 Q/E 环绕镜头 |
| C | 清除环绕角，镜头回到球的朝向 |
| Space | 足球接地并处于青色草皮内时发射 |
| 左 Shift | 接地刹车 |
| V | 全景 / 跟随镜头 |
| R | 从头重开，清除本轮进度 |

坠落回到最近的检查点，并保留已完成的继电器进度。中文 HUD 使用 Kagami 随附的 Noto Sans SC 字体，许可见 Kagami 的 `assets/fonts/OFL.txt`。

```sh
ctest --test-dir build/lab -R balanceball.level3 -V
```

这项测试从出生点按正常动作输入走完整关，逐 tick 比对回放状态哈希，并检查指定换形、井道升层、草皮起跳、终点防跳关和重开请求。
