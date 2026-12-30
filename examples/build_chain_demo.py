# -*- coding: utf-8 -*-
"""build_chain_demo.py — LagChainTool 快速演示脚本。

在 Maya 中运行本文件（脚本编辑器 -> Python 标签 -> 打开并执行）：
会沿 +X 轴生成一排立方体，建立指数延迟链，并用颜色区分链头（橙）到链尾（青）。
执行后拖动链头，或修改其通道盒中的 4 个延迟属性
（lagHeadTime / lagTailTime / lagHeadAmp / lagTailAmp），即可观察整条链的拖尾效果。
"""

from maya import cmds as mc

import LagChainTool

COUNT = 10
SPACING = 1.5
HEAD_TIME = 0.15   # 秒：头部延迟时间
TAIL_TIME = 0.60   # 秒：尾部延迟时间
HEAD_AMP = 1.0     # 0~1：头部延迟幅度
TAIL_AMP = 1.0     # 0~1：尾部延迟幅度


def main():
    names = []
    for i in range(COUNT):
        cube = mc.polyCube(name="lagChainDemo%02d" % (i + 1), width=1.0, height=1.0, depth=1.0)[0]
        mc.move(i * SPACING, 0.5, 0, cube, absolute=True)
        names.append(cube)

    # 链头暖橙 -> 链尾青色（仅视口显示色）
    for i, name in enumerate(names):
        t = i / float(COUNT - 1)
        r = 1.00 + (0.10 - 1.00) * t
        g = 0.25 + (0.80 - 0.25) * t
        b = 0.12 + (1.00 - 0.12) * t
        shapes = mc.listRelatives(name, shapes=True) or []
        if shapes:
            mc.setAttr(shapes[0] + ".overrideEnabled", 1)
            mc.setAttr(shapes[0] + ".overrideRGBColors", 1)
            mc.setAttr(shapes[0] + ".overrideColorRGB", r, g, b, type="double3")

    # 直接调用工具 API 建立延迟链（链头 -> 链尾）
    info = LagChainTool.build_lag_chain(
        names,
        head_time=HEAD_TIME, tail_time=TAIL_TIME,
        head_amp=HEAD_AMP, tail_amp=TAIL_AMP,
        axes=["X", "Y", "Z"], keep_gap=True)
    mc.select(info["head"], replace=True)
    mc.viewFit("persp", all=False, fitFactor=1.0)
    print("LagChainTool demo ready: %s -> %s (%d objects). Drag the head or tweak "
          "lagHeadTime / lagTailTime / lagHeadAmp / lagTailAmp in the Channel Box."
          % (info["head"], info["tail"], info["count"]))


if __name__ == "__main__":
    main()
