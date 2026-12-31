# BalanceBall4Kagami

BalanceBall 的 Kagami 移植。浮空庭院、高处遗迹和螺旋遗迹直接从仓库里的 Unity 场景导入。第三关采用当前的安菲尔德球场版本，包含原有的环形赛道、塔内迷宫和钢丝位置。

![螺旋遗迹与安菲尔德暮色](docs/screenshots/unity-level3-dusk.jpg)

## 试玩 Unity 原图

已验证 Linux Wayland。需要 CMake 3.30+、Ninja、Git、Clang 19+ 或 GCC 14+、可导入 PyYAML 的 Python 3，以及 PATH 上的 Assimp CLI。运行窗口需要支持 Vulkan 1.4、硬件光线查询和 mesh shader 的 GPU。Linux 构建依赖和 Kagami 源码配置见 [构建说明](kagami/README.md#linux-构建和试玩)。

在游戏仓库根目录运行以下命令。

```sh
cmake --preset lab -DCMAKE_CXX_COMPILER=clang++
cmake --build build/lab --target balanceball_play_unity
```

主菜单可直接选择三关，关内 Esc 暂停、设置或返回选关；也可以绕过菜单单独启动任意关卡。

| Unity 原图 | CMake 启动目标 | Kagami 实机截图 |
| --- | --- | --- |
| 01 浮空庭院 | `balanceball_play_unity_level1` | [暮色全景](docs/screenshots/unity-level1-dusk.jpg) |
| 02 高处遗迹 | `balanceball_play_unity_level2` | [暮色全景](docs/screenshots/unity-level2-dusk.jpg) |
| 03 螺旋遗迹（安菲尔德） | `balanceball_play_unity_level3` | [暮色全景](docs/screenshots/unity-level3-dusk.jpg) · [塔内迷宫](docs/screenshots/unity-level3-maze-lighting.jpg) |

默认使用跟随镜头，按 **V** 切换全景。**W/S** 翻滚，**A/D** 转向，**F** 在转换区换形，**Q** 看左、**E** 看右，**C** 回正。手动转动镜头后，移动和转向以画面方向为基准。进入旗帜旁的原版检查区并落稳会点亮该检查点，并提示「检查点已记录」。足球在发射区时用 **Q/E** 降低或升高仰角，按**空格**发射。完整操作见 [原图操作说明](kagami/README.md#原图操作)。

## 当前验证范围

项目固定使用 [Kagami 官方主线 `64842ce`](https://github.com/carrotciallo/kagami/commit/64842ce1f6434ed97d9a58255254a2f482cf037c)。2026-12-31 在 Fedora / Intel Arc B390 / Mesa ANV 26.3.2 上，三张原图均通过 Wayland 窗口的 Vulkan 同步校验冒烟。当前版本的无窗口测试验证了三关的出生点碰撞、前进、Q/E 环绕、C 回正、V 切镜、R 重开请求以及逐 tick 回放。

当前操控下，浮空庭院零坠落通关，高处遗迹在摆锤处坠落一次后从原旗帜继续通关，两关均请求下一关。螺旋遗迹从原出生点用正常输入跑通四圈、双层迷宫、攀岩、钢丝和塔顶滑道，最终以足球形态进入球门。三关均通过逐 tick 回放。

`balanceball_play_campaign` 启动独立创作的《空中航路》Demo，包含赤岩渡口、潮汐泵站和盐场信标。该 Demo 的完整路线回放由现有 CTest 用例覆盖（最新主线 4/4）。

- [截图索引](docs/screenshots/README.md)
- [构建、导入与验收说明](kagami/README.md)
- [Unity 构建清单](ProjectSettings/EditorBuildSettings.asset) · [Unity 第三关场景规划](docs/第三关.md)
- [仓库许可](LICENSE) · [历史 Kagami 补丁的 Apache-2.0 许可](kagami/engine/LICENSE)
