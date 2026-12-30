# BalanceBall4Kagami · 空中航路

基于 Kagami 的三关多面体平衡球 Demo。玩家通过翻滚、转向和换形越过窄桥、触发继电器、弹射跨沟，最后驶入回收槽。主菜单支持选关和继续上次游戏，关内可暂停、调整画面设置和切换全景镜头。

仓库同时保留原有 Unity 工程。Kagami 版沿用翻滚、换形和检查点等核心概念，使用独立设计的三张关卡和原创材质。

![《空中航路》选关主菜单](docs/screenshots/menu.jpg)

## 开始游戏

已验证 Linux Wayland。需要 CMake 3.30+、Ninja、Git、Python 3、Clang 19+ 或 GCC 14+，以及支持 Vulkan 1.4、硬件光线查询和 mesh shader 的 GPU。Linux 需要 Wayland Client、Wayland Protocols、xkbcommon、libdecor、libudev、PipeWire 和 ALSA 的开发包，以及 `wayland-scanner`。

```sh
git clone https://github.com/cyx-weimijiheheda/BalanceBall4Kagami.git
cd BalanceBall4Kagami
cmake --preset lab -DCMAKE_CXX_COMPILER=clang++
cmake --build --preset lab
cmake --build build/lab --target balanceball_play_campaign
```

首次配置需要联网。CMake 会下载并校验公开的 Kagami 源码快照，应用仓库内的 [兼容补丁](kagami/engine/airways.patch)，再构建 Player、素材烘焙器和测试。已经使用过本地 Kagami checkout 的构建可以通过 `cmake --preset lab -DBALANCEBALL_KAGAMI_SOURCE=` 切回下载方式。

## 关卡

| 关卡 | 主要玩法 | 实机截图 |
| --- | --- | --- |
| 01 赤岩渡口 | 翻滚上坡，启动继电器，越过石桥到达出口 | [渡口](docs/screenshots/level1.jpg) · [石桥](docs/screenshots/level1-crossing.jpg) · [关卡完成](docs/screenshots/level1-clear.jpg) |
| 02 潮汐泵站 | 绕开移动推杆，在两个弹射台跨越水道 | [泵站](docs/screenshots/level2.jpg) · [跨越水道](docs/screenshots/level2-launch.jpg) · [关卡完成](docs/screenshots/level2-clear.jpg) |
| 03 盐场信标 | 穿过窄桥，换形成方体开启铜闸，跨沟登顶并下行回收 | [石坡](docs/screenshots/level3.jpg) · [铜闸](docs/screenshots/level3-press.jpg) · [登顶路段](docs/screenshots/level3-climb.jpg) · [全景](docs/screenshots/level3-overview.jpg) · [通关](docs/screenshots/level3-clear.jpg) |

[暂停菜单](docs/screenshots/pause.jpg) · [画面设置](docs/screenshots/settings.jpg)

## 操作

| 按键 | 操作 |
| --- | --- |
| W / S | 向前／向后翻滚 |
| A / D | 左右转向 |
| F | 在多面体与立方体之间切换 |
| E | 操作继电器，或在前两关完成后进入下一关 |
| Space | 在青色弹射台用多面体形态发射 |
| 左 Shift | 接地刹车 |
| V | 切换跟随和全景镜头 |
| R | 重新开始当前关卡 |
| Esc | 暂停／关闭菜单 |

## 验证与目录

```sh
ctest --test-dir build/lab --output-on-failure
```

测试从烘焙后的场景运行实验场和三关的完整路线，检查逐 tick 回放、换形、墙边转向和通关条件。在 Intel Arc B390 的 Linux Wayland 游戏窗口中用录制输入分别跑完三关，均显示关卡完成、零坠落。截图取自这些运行和实机菜单。

- [Kagami 构建与素材说明](kagami/README.md)
- [Unity 工程](Assets)
- [仓库许可](LICENSE) · [Kagami 补丁的 Apache-2.0 许可](kagami/engine/LICENSE)
