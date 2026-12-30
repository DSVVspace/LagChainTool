# LagChainTool — 指数延迟链（Maya 表达式驱动）

一个轻量的 Maya 面板工具：选中一串物体（2 个及以上），一键为它们建立**指数延迟跟随链**。
每个跟随物体按它在链上的位置（头 → 尾线性插值）取对应的**延迟时间**与**延迟幅度**，每次求值时向「前一个物体 + 原始间距」按 `exp(-dt / 时间) × 幅度` 靠近。链头带 4 个可在通道盒实时调节的属性，适合快速制作尾巴、头发、触手、挂饰、锁链、拖尾等延迟跟随效果，无需逐帧烘焙关键帧。

## 链头 4 个属性

| 属性名（Channel Box） | 面板标签 | 含义 | 默认值 | 范围 |
| --- | --- | --- | --- | --- |
| `lagHeadTime` | 头部延迟时间 (s) | 靠近链头端的延迟时间常数（秒），越大滞后持续越久 / 收敛越慢；表达式内用当前场景 fps 换算为每步衰减 | `0.15` s | `0.01 ~ 5.00` s |
| `lagTailTime` | 尾部延迟时间 (s) | 靠近链尾端的延迟时间常数（秒） | `0.60` s | `0.01 ~ 5.00` s |
| `lagHeadAmp` | 头部延迟幅度 | 靠近链头端的延迟强度（0 = 立即跟随，1 = 完整延迟） | `1.00` | `0.00 ~ 1.00` |
| `lagTailAmp` | 尾部延迟幅度 | 靠近链尾端的延迟强度 | `1.00` | `0.00 ~ 1.00` |

- 4 个属性都加在**链头**上，`double`、`keyable`（通道盒可见、可打关键帧、可被面板读取/写回），并带 nice name（如 `头部延迟时间 (s)`）。
- 链上的**第 1 个跟随者用头部参数，最后一个跟随者用尾部参数，中间线性插值**；只有 1 个跟随者时取头部参数。
- 面板改这 4 个数值会直接写回链头属性并实时刷新表达式结果，**不需要重新创建链**；在通道盒里改也一样实时生效，重新选中链头时面板会自动读回当前值。

## 特性

- **零烘焙**：完全基于 Maya 原生 `expression` 节点，拖动链头即可在视口实时预览延迟跟随
- **时间 / 幅度独立可调**：时间管“滞后持续多久”（秒，按场景 fps 自动换算，不同帧率体感一致）；幅度管“滞后强度 / 保留的偏移量”
- **头尾渐变**：一条链从头到尾延迟时间与幅度线性过渡，做出自然的渐强拖尾
- **实时调参**：链头 4 个 keyable 属性可在通道盒实时调整，面板 4 个数值框同步读写
- **灵活排序**：自动（最长轴）/ 指定 X、Y、Z 轴 / 按选择顺序，可一键反向（交换链头链尾）
- **可选轴向**：可只让 X / Y / Z 中的某几个轴参与延迟
- **间距控制**：保持原始间距，或让所有物体紧贴前一个物体
- **一键清除**：删除工具创建的表达式与自定义属性（包括旧版单一 `lag`），并把物体复位到原始位置
- **兼容新旧 Maya**：自动适配 PySide2（Maya 2024 及更早）与 PySide6（Maya 2025+）

## 兼容性

| 项目 | 说明 |
| --- | --- |
| Maya 版本 | 2022 及以上（Python 3，自动适配 PySide2 / PySide6） |
| 依赖 | 无第三方依赖，仅使用 Maya 自带的 `maya.cmds` / `maya.OpenMayaUI` |

## 安装

1. 将本仓库中的 `LagChainTool` 文件夹与 `LagChainTool.mel` 复制到 Maya 的用户脚本目录：
   - Windows：`C:\Users\<用户名>\Documents\maya\<版本>\scripts\`；**中文/多语言版 Maya 2024 实际使用 `Documents\maya\<版本>\zh_CN\scripts\`**（以 Maya 内 `maya.cmds.internalVar(userScriptDir=True)` 的返回值为准）
   - macOS：`~/Library/Preferences/Autodesk/maya/<版本>/scripts/`
   - Linux：`~/maya/<版本>/scripts/`
2. 重启 Maya（或在脚本编辑器中执行 `rehash;` 刷新脚本路径）。
3. 注意：本仓库根目录即包本体，安装时目录名必须是 `LagChainTool`（即 `scripts/LagChainTool/__init__.py` 与 `scripts/LagChainTool/lag_chain_tool.py`），并把 `LagChainTool.mel` 放到 `scripts/` 根下（也建议在包目录内留一份副本）。不要在其它 `scripts` 目录里放同名空文件夹，以免混淆；覆盖升级后如怀疑旧字节码干扰，可删掉包内 `__pycache__`。

安装完成后目录结构应为：

```
scripts/
├── LagChainTool.mel
└── LagChainTool/
    ├── __init__.py
    ├── lag_chain_tool.py
    └── ...
```

## 使用

**打开面板**（任选其一）：

- Maya 左下角命令行输入 `LagChainTool;` 回车
- 点击 Maya 工具架上的 LagChainTool 按钮（按钮命令应为 `import LagChainTool` + `LagChainTool.show()`，不要用顶层模块名 `lag_chain_tool.show()`）
- 脚本编辑器 Python 标签执行：

```python
import LagChainTool
LagChainTool.show()
```

**操作流程**：

1. 在视口或大纲中框选 / Shift 多选至少 2 个物体（支持选择组或 shape，会自动取所属 transform）
2. 在面板「2 参数」里设置 4 个数值：
   - **头部延迟时间 (s)**：`0.01 ~ 5.00`，默认 `0.15`
   - **尾部延迟时间 (s)**：`0.01 ~ 5.00`，默认 `0.60`
   - **头部延迟幅度 (0~1)**：`0.00 ~ 1.00`，默认 `1.00`
   - **尾部延迟幅度 (0~1)**：`0.00 ~ 1.00`，默认 `1.00`
   其余选项：影响轴向 X/Y/Z、链条排序（自动/单轴/选择顺序）、反向排序、保持原始间距
3. 点击 **执行 · 创建延迟链**：链头添加 4 个 keyable 属性，每个跟随物体添加一条表达式
4. 执行后自动选中链头。可以直接拖链头，或：
   - 在通道盒修改链头 `lagHeadTime / lagTailTime / lagHeadAmp / lagTailAmp`（实时生效）
   - 或在面板里改这 4 个数值框（直接写回链头属性，实时生效，无需重新执行）
5. 点击 **清除延迟效果** 可删除表达式与全部属性，并把所有成员复位到原始位置

## 工作原理

设链上第 `i` 个跟随物体的归一化位置为 `pos`（第 1 个跟随者 `pos = 0`，最后一个 `pos = 1`，中间线性）：

```
pos = (i - 1) / (n - 2)            （n 为链上物体总数；只有 1 个跟随者时 pos = 0）

tau = lagHeadTime + (lagTailTime - lagHeadTime) * pos        （秒）
amp = lagHeadAmp  + (lagTailAmp  - lagHeadAmp)  * pos        （0 ~ 1）
dt  = 1 / fps                                                （每次求值一步，fps 取当前场景帧率）

s               = amp * exp(-dt / tau)
target_i        = pos_{i-1} + gap_i        （gap_i 为原始间距，取消保持间距时为 0）
pos_i          <- target_i + (pos_i - target_i) * s
```

- **延迟时间** `tau` 越大 → `exp(-dt/tau)` 越接近 1 → 每步只追一点点、按秒计的收敛越慢 → 拖尾持续更久；越小 → 跟随越紧。因为表达式里用 `currentTimeUnitToFPS()` 把时间换算成每步 `dt`，24fps 与 60fps 下每秒的迟滞体感一致。
- **延迟幅度** `amp` 是每步保留的滞后位移比例：`amp = 1` 是完整的指数延迟；调小 `amp`（如 0.3）会明显减弱初始滞后程度 / 偏移量、更快贴向目标；`amp = 0` 直接贴到目标（无延迟）。
- 链头 → 链尾对时间与幅度分别做线性插值，因此可以做出“头紧尾松 / 头慢尾快 / 头弱尾强”等渐变拖尾。
- 链头保持可 K 状态，链尾依次滞后，形成自然的延迟链效果。

**场景内写入的节点约定**：

| 名称 | 类型 | 位置 | 说明 |
| --- | --- | --- | --- |
| `lagRestX / lagRestY / lagRestZ` | double（非 keyable） | 每个链成员 | 记录原始位置，复位与间距计算使用 |
| `lagHeadTime` | double（keyable，0.01 ~ 5.0） | 链头 | 头部延迟时间常数（秒） |
| `lagTailTime` | double（keyable，0.01 ~ 5.0） | 链头 | 尾部延迟时间常数（秒） |
| `lagHeadAmp` | double（keyable，0 ~ 1） | 链头 | 头部延迟幅度 |
| `lagTailAmp` | double（keyable，0 ~ 1） | 链头 | 尾部延迟幅度 |
| `lagChainToolHead` | bool（非 keyable） | 链头 | 标记链头 |
| `lagChainToolExpr01...` | expression | 每个跟随物体 | 指数平滑表达式（含头尾插值 + fps 换算） |

> 注意：再次执行会先清除场景中已有的 `lagChainToolExpr*` / 旧 `lagChainExpr*` 表达式与旧属性；v1.0.x 场景里的单一 `lag` 属性在「清除」或重新执行时也会被一并清理。清除效果前请确认不需要保留当前延迟形态。

## API

```python
import LagChainTool

info = LagChainTool.build_lag_chain(
    objs,                      # 按 链头 -> 链尾 排好序的 transform 列表（>= 2 个）
    head_time=0.15,            # 头部延迟时间（秒，0.01 ~ 5.0）
    tail_time=0.60,            # 尾部延迟时间（秒，0.01 ~ 5.0）
    head_amp=1.0,              # 头部延迟幅度（0 ~ 1）
    tail_amp=1.0,              # 尾部延迟幅度（0 ~ 1）
    axes=["X", "Y", "Z"],      # 参与延迟的轴
    keep_gap=True,             # 保持原始间距
)
# info: head, tail, count, expressions, head_time, tail_time, head_amp, tail_amp, positions

LagChainTool.clear_lag_chain()          # 清除表达式/属性并复位
LagChainTool.selected_transforms()      # 当前选择对应的 transform 列表
LagChainTool.show()                     # 打开面板（单例）
```

> v1.1.0 起 `build_lag_chain` 移除了旧的单一 `lag` 参数，改为 `head_time / tail_time / head_amp / tail_amp` 四个关键字参数；旧场景可直接用 `clear_lag_chain()` 清理。

## 示例

`examples/build_chain_demo.py` 可在一排立方体上快速体验工具。在 Maya 脚本编辑器中打开该文件并执行，或：

```python
exec(open(r"<scripts路径>/LagChainTool/examples/build_chain_demo.py", encoding="utf-8").read())
```

示例会沿 X 轴生成一列立方体（橙色链头 → 青色链尾），调用 `LagChainTool.build_lag_chain` 建立延迟链并选中链头，拖动或修改链头 4 个延迟属性即可观察拖尾。

## 自动化测试

`tests/test_lag_chain_tool.py` 使用标准库 `unittest`，覆盖：4 个 keyable 属性及默认值/范围、头尾插值系数、时间与幅度分别影响求值结果、fps 换算、通道盒实时修改属性后无需重建即生效、清除复位与旧 `lag` 兼容清理、PySide2/PySide6 枚举写法；在 GUI Maya 中还会运行面板单例、4 个控件、实时写回与读取、清除等 UI 测试（无 GUI 的 mayapy 环境自动跳过 UI 测试）。

```bat
rem 无头 / 脚本模式（逻辑测试）
"C:\Program Files\Autodesk\Maya2024\bin\mayapy.exe" tests\test_lag_chain_tool.py

rem 或在任意 Maya 会话 / 脚本编辑器 Python 标签里执行（GUI 会话会连面板测试一起跑）
python("exec(open(r'<repo>/tests/test_lag_chain_tool.py', encoding='utf-8').read())")
```

## 目录结构

```
LagChainTool/
├── LagChainTool.mel            # MEL 入口：命令行输入 LagChainTool;
├── __init__.py                 # 包入口：show / build_lag_chain / clear_lag_chain / selected_transforms
├── lag_chain_tool.py           # 核心逻辑与 PySide 面板
├── examples/
│   └── build_chain_demo.py     # 沿 X 轴生成一列立方体的演示脚本
├── tests/
│   └── test_lag_chain_tool.py  # 自动化测试（mayapy / mayabatch / GUI Maya）
├── LICENSE
└── README.md
```

## 更新记录

### v1.1.0 (2026-12-30)

- **链头 4 参数**：单一 `lag` 拆为 `lagHeadTime / lagTailTime / lagHeadAmp / lagTailAmp` 四个 keyable 属性（头部延迟时间、尾部延迟时间、头部延迟幅度、尾部延迟幅度），可在通道盒实时调整并与面板 4 个数值框双向同步。
- **头尾插值模型**：每个跟随者按归一化位置在头部/尾部参数间线性插值；延迟时间按场景 fps 换算为 `exp(-dt/tau)` 时间常数，延迟幅度作为每步保留的滞后位移比例 `amp`，两者独立影响结果。默认：头时间 0.15 s、尾时间 0.60 s、头幅度 1.0、尾幅度 1.0。
- **实时调参**：面板改任意数值直接写回链头属性并立即刷新表达式结果，无需重新创建链；选中链头时面板自动读回当前值。
- **兼容清理**：`clear_lag_chain()` / 重新执行会同时清理旧版 `lag` 属性与旧表达式前缀，并复位原始位置。
- **测试**：新增 `tests/test_lag_chain_tool.py` 自动化测试（逻辑 + GUI 面板 + PySide2/6 源码写法）。
- 说明：`build_lag_chain` 签名更新为 `(objs, head_time, tail_time, head_amp, tail_amp, axes, keep_gap)`。

### v1.0.1 (2026-12-28)

- **面板单例去重**：`show()` 除了检查模块级 `_window`，还会遍历 `QApplication.allWidgets()` 关闭所有 `objectName == "lagChainToolWindow"` 的旧面板，并立即处理 `deleteLater()`，确保旧窗口真正销毁；修复经 MEL 入口重复打开（`LagChainTool;` 会 reload 模块导致 `_window` 重置）时叠出多个窗口的问题；关闭面板后重新打开也不会失效。
- **Qt6 / PySide6 兼容**：`Qt.AlignRight` 改为通过 `Qt.AlignmentFlag.AlignRight`（带回退）解析，兼容 Maya 2025+ 的 PySide6。
- README 补充中文版 Maya 2024 `zh_CN/scripts` 安装路径说明。

### v1.0.0 (2026-12-24)

- 首个公开版本：面板 UI、指数延迟链构建/清除、链头 `lag` 通道、排序/轴向/间距选项、MEL 入口 `LagChainTool;`、PySide2/PySide6 双兼容。

## 许可

本项目基于 [MIT License](LICENSE) 开源。

## English

**LagChainTool** is a lightweight Maya panel tool that builds an expression-based exponential delay chain on a string of selected objects (2+). Since v1.1.0 the chain head exposes **four keyable attributes** instead of a single `lag`:

| Attribute | Meaning | Default | Range |
| --- | --- | --- | --- |
| `lagHeadTime` / `lagTailTime` | Delay time constant in seconds at the head / tail end | `0.15` / `0.60` s | `0.01 ~ 5.0` s |
| `lagHeadAmp` / `lagTailAmp` | Delay amplitude (strength, 1 = full lag, 0 = instant follow) at the head / tail end | `1.0` / `1.0` | `0.0 ~ 1.0` |

Each follower interpolates the four head attributes linearly by its normalized position along the chain (first follower → head params, last follower → tail params) and steps once per evaluation:

```
tau = head_time + (tail_time - head_time) * pos        (seconds)
amp = head_amp  + (tail_amp  - head_amp)  * pos        (0..1)
s   = amp * exp(-(1 / fps) / tau)                      (fps read from the scene)
pos_i <- target_i + (pos_i - target_i) * s
```

- **Time** controls how long the lag persists (time constant in seconds, converted with the scene fps so it feels the same at any frame rate).
- **Amplitude** controls how much lag displacement is retained each step (weaker amplitude = smaller initial lag / faster settle; 0 snaps to target).
- The head's four attributes are live-tunable in the Channel Box and two-way synced with the panel's four spin boxes; editing them updates the expressions immediately without rebuilding the chain.
- `clear_lag_chain()` also cleans up legacy `lag` attributes/expressions and restores rest positions.

**Install**: copy the `LagChainTool` folder and `LagChainTool.mel` into your Maya scripts directory (`Documents/maya/<version>/scripts`, for localized Maya 2024 use `Documents/maya/2024/zh_CN/scripts`), then run `LagChainTool;` in the Maya command line or `import LagChainTool; LagChainTool.show()` in the Python script editor.

**Usage**: select 2+ objects → set head/tail time (s) and amplitude (0~1) / axes / ordering / gap → click Execute → tweak the head's four attributes or the panel's four spin boxes for live preview. "Clear" removes the tool's expressions and attributes and restores rest positions.

**Tests**: `mayapy tests/test_lag_chain_tool.py` (headless logic tests), or run the same file in a Maya GUI session to include the panel UI tests.

**License**: MIT.
