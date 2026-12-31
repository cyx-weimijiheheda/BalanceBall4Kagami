# BalanceBall4Kagami

BalanceBall 的 Kagami 移植。浮空庭院、高处遗迹和螺旋遗迹直接从仓库里的 Unity 场景导入。第三关采用当前的安菲尔德球场版本，包含原有的环形赛道、塔内迷宫和钢丝位置。

![螺旋遗迹原图在 Kagami 中的实机全景](docs/screenshots/unity-level3-overview.jpg)

## 试玩 Unity 原图

已验证 Linux Wayland。需要 CMake 3.30+、Ninja、Git、Clang 19+ 或 GCC 14+、可导入 PyYAML 的 Python 3，以及 PATH 上的 Assimp CLI。运行窗口需要支持 Vulkan 1.4、硬件光线查询和 mesh shader 的 GPU。Linux 构建依赖和 Kagami 源码配置见 [构建说明](kagami/README.md#linux-构建和试玩)。

在游戏仓库根目录运行以下命令。

```sh
cmake --preset lab -DCMAKE_CXX_COMPILER=clang++
cmake --build build/lab --target balanceball_play_unity_level3
```

| Unity 原图 | CMake 启动目标 | Kagami 实机截图 |
| --- | --- | --- |
| 01 浮空庭院 | `balanceball_play_unity_level1` | [全景](docs/screenshots/unity-level1-overview.jpg) |
| 02 高处遗迹 | `balanceball_play_unity_level2` | [全景](docs/screenshots/unity-level2-overview.jpg) |
| 03 螺旋遗迹（安菲尔德） | `balanceball_play_unity_level3` | [全景](docs/screenshots/unity-level3-overview.jpg) |

默认使用跟随镜头，按 **V** 切换全景。**W/S** 翻滚，**A/D** 转向，**F** 在转换区换形，**C** 回正。足球在发射区时用 **Q/E** 降低或升高仰角，按**空格**发射。完整操作见 [原图操作说明](kagami/README.md#原图操作)。

## 当前验证范围

当前固定 Kagami 官方主线 [`64842ce`](https://github.com/carrotciallo/kagami/commit/64842ce1f6434ed97d9a58255254a2f482cf037c)，不再应用旧兼容补丁。2026-12-31 在 Fedora / Intel Arc B390 / Mesa ANV 26.3.2 上，三张原图均重新烘焙并在隔离 Wayland 窗口中通过同步校验，正常退出。无窗口测试覆盖原出生点碰撞、前进输入、Q/E 环绕、C 回正、V 切镜、R 请求重开本关及逐 tick 回放（每关通过）。根据原 Unity 角色的六种碰撞网格、尺寸、质量和出生朝向恢复形态，并恢复足球在钢丝上的引导。**原版三关均从真实出生点以正常输入完整通关**：第一关 3311 tick、第二关 3767 tick（均零坠落），第三关 39766 tick、11 次正常检查点重试。三关逐 tick 确定性回放一致；前两关实际请求下一关，第三关实际在足球形态到达球门且升层、攀岩、滑梯三个必要进度全部触发。第三关回归使用实际通关记录的固定输入，不预置位置或进度。

`balanceball_play_campaign` 启动独立创作的《空中航路》Demo，包含赤岩渡口、潮汐泵站和盐场信标。该 Demo 的完整路线回放由现有 CTest 用例覆盖（最新主线 4/4）。

- [截图索引](docs/screenshots/README.md)
- [构建、导入与验收说明](kagami/README.md)
- [Unity 构建清单](ProjectSettings/EditorBuildSettings.asset) · [Unity 第三关场景规划](docs/第三关.md)
- [仓库许可](LICENSE) · [历史 Kagami 补丁的 Apache-2.0 许可](kagami/engine/LICENSE)
