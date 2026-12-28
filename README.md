# LagChainTool — 指数延迟链（Maya 表达式驱动）

一个轻量的 Maya 面板工具：选中一串物体（2 个及以上），一键为它们建立**指数延迟跟随链**。
每个跟随物体在每次求值时按 `exp(-lag)` 的比例向「前一个物体 + 原始间距」靠近，链头带一个可实时调节的 `lag` 通道，适合快速制作尾巴、头发、触手、挂饰、锁链、拖尾等延迟跟随效果，无需逐帧烘焙关键帧。

## 特性

- **零烘焙**：完全基于 Maya 原生 `expression` 节点，拖动链头即可在视口实时预览延迟跟随
- **实时调参**：执行后选中链头，在通道盒（Channel Box）中修改 `lag` 即可实时改变拖尾强度
- **灵活排序**：自动（最长轴）/ 指定 X、Y、Z 轴 / 按选择顺序，可一键反向（交换链头链尾）
- **可选轴向**：可只让 X / Y / Z 中的某几个轴参与延迟
- **间距控制**：保持原始间距，或让所有物体紧贴前一个物体
- **一键清除**：删除工具创建的表达式与自定义属性，并把物体复位到原始位置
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
3. 注意：本仓库根目录即包本体，安装时目录名必须是 `LagChainTool`（即 `scripts/LagChainTool/__init__.py` 与 `scripts/LagChainTool/lag_chain_tool.py`），并把 `LagChainTool.mel` 放到 `scripts/` 根下（也建议在包目录内留一份副本）。不要在其它 `scripts` 目录里放同名空文件夹，以免混淆。

安装完成后目录结构应为：

```
scripts/
├── LagChainTool.mel
└── LagChainTool/
    ├── __init__.py
    └── lag_chain_tool.py
```

## 使用

**打开面板**（任选其一）：

- Maya 左下角命令行输入 `LagChainTool;` 回车
- 脚本编辑器 Python 标签执行：

```python
import LagChainTool
LagChainTool.show()
```

**操作流程**：

1. 在视口或大纲中框选 / Shift 多选至少 2 个物体（支持选择组或 shape，会自动取所属 transform）
2. 设置参数：
   - **延迟系数 lag**：`0.01 ~ 3.0`，值越大跟随越慢、拖尾越长
   - **影响轴向**：X / Y / Z 可任意勾选
   - **链条排序**：自动（按跨度最长的轴排序）/ X 轴 / Y 轴 / Z 轴 / 选择顺序
   - **反向排序**：交换链头与链尾
   - **保持原始间距**：勾选则每个物体与前一个物体保持原始偏移；取消勾选则全部贴到前一个物体上
3. 点击 **执行 · 创建延迟链**
4. 选中链头物体，在通道盒修改 `lag` 属性实时调整延迟
5. 点击 **清除延迟效果** 可删除表达式与属性，并把所有成员复位到原始位置

## 工作原理

设链上第 `i` 个物体的目标位置为：

```
target_i = pos_{i-1} + gap_i        （gap_i 为原始间距，取消保持间距时为 0）
```

每个跟随物体对应一条表达式，在每次求值时执行一次一阶指数平滑：

```
pos_i ← target_i + (pos_i − target_i) · exp(−lag)
```

`exp(-lag)` 是每帧的收敛系数，因此：

- `lag` 越大 → 系数越小 → 收敛越慢 → 拖尾越长
- `lag` 越小 → 系数越接近 1 → 跟随越紧
- 链头保持可 K 状态，链尾依次滞后，形成自然的延迟链效果

**场景内写入的节点约定**：

| 名称 | 类型 | 位置 | 说明 |
| --- | --- | --- | --- |
| `lagRestX / lagRestY / lagRestZ` | double（非 keyable） | 每个链成员 | 记录原始位置，复位与间距计算使用 |
| `lag` | double（keyable，0.01 ~ 3.0） | 链头 | 全局延迟系数，可在通道盒实时调节 |
| `lagChainToolHead` | bool（非 keyable） | 链头 | 标记链头 |
| `lagChainToolExpr01...` | expression | 每个跟随物体 | 指数平滑表达式 |

> 注意：再次执行会先清除场景中已有的 `lagChainToolExpr*` 表达式；清除效果前请确认不需要保留当前延迟形态。

## 示例

`examples/build_chain_demo.py` 可在一排立方体上快速体验工具。在 Maya 脚本编辑器中打开该文件并执行，或：

```python
exec(open(r"<scripts路径>/LagChainTool/examples/build_chain_demo.py", encoding="utf-8").read())
```

示例会沿 X 轴生成一列立方体（橙色链头 → 青色链尾），调用 `LagChainTool.build_lag_chain` 建立延迟链并选中链头，拖动或修改链头 `lag` 即可观察拖尾。

## 目录结构

```
LagChainTool/
├── LagChainTool.mel         # MEL 入口：命令行输入 LagChainTool;
├── __init__.py              # 包入口：show / build_lag_chain / clear_lag_chain / selected_transforms
├── lag_chain_tool.py        # 核心逻辑与 PySide 面板
├── examples/
│   └── build_chain_demo.py  # 沿 X 轴生成一列立方体的演示脚本
├── LICENSE
└── README.md
```

## 更新记录

### v1.0.1 (2026-12-28)

- **面板单例去重**：`show()` 现在除了检查模块级 `_window`，还会遍历 `QApplication.allWidgets()` 关闭所有 `objectName == "lagChainToolWindow"` 的旧面板，并立即处理 `deleteLater()`，确保旧窗口真正销毁；修复经 MEL 入口重复打开（`LagChainTool;` 会 reload 模块导致 `_window` 重置）时叠出多个窗口的问题；关闭面板后重新打开也不会失效。
- **Qt6 / PySide6 兼容**：`Qt.AlignRight` 改为通过 `Qt.AlignmentFlag.AlignRight`（带回退）解析，兼容 Maya 2025+ 的 PySide6。
- 其余行为不变（表达式驱动、通道盒 `lag` 实时调参、一键清除）。

### v1.0.0 (2026-12-24)

- 首个公开版本：面板 UI、指数延迟链构建/清除、链头 `lag` 通道、排序/轴向/间距选项、MEL 入口 `LagChainTool;`、PySide2/PySide6 双兼容。

## 许可

本项目基于 [MIT License](LICENSE) 开源。

## English

**LagChainTool** is a lightweight Maya panel tool that builds an expression-based exponential delay chain on a string of selected objects (2+). Each follower steps toward "previous object + original gap" by the factor `exp(-lag)` on every evaluation, and the chain head exposes a keyable `lag` attribute for live tuning in the Channel Box — no keyframe baking required. Supports Maya 2022+ (auto-adapts PySide2 / PySide6).

**Install**: copy the `LagChainTool` folder and `LagChainTool.mel` into your Maya scripts directory (`Documents/maya/<version>/scripts`), then run `LagChainTool;` in the Maya command line or `import LagChainTool; LagChainTool.show()` in the Python script editor.

**Usage**: select 2+ objects → set `lag` / axes / ordering / gap options → click Execute → tweak the head's `lag` channel for live preview. "Clear" removes the tool's expressions and attributes and restores rest positions.

**License**: MIT.
