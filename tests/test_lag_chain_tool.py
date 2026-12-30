# -*- coding: utf-8 -*-
"""Automated tests for LagChainTool.

Run inside Maya's Python (2022+), e.g.:

    # 1) headless / standalone (logic tests; panel UI tests are skipped automatically)
    mayapy tests/test_lag_chain_tool.py

    # 2) any Maya session / mayabatch with Qt (GUI sessions also run the panel tests)
    python("exec(open(r'<repo>/tests/test_lag_chain_tool.py', encoding='utf-8').read())")

The tests cover:
  * the four keyable head attributes (names / type / defaults / ranges / cleanup)
  * normalized head->tail interpolation coefficients in the expressions
  * delay time and amplitude independently changing the expression results
  * fps-aware time constant (ft per second conversion inside the expression)
  * clear_lag_chain restoring rest positions and removing legacy 'lag' too
  * panel: 4 spin controls, single-instance show(), live param updates,
    channel-box -> panel read-back, clear
  * PySide2 / PySide6 compatible enum access in the source
"""

import math
import os
import re
import sys
import unittest


def _init_maya():
    try:
        import maya.cmds as mc
        mc.about(version=True)
        return
    except Exception:
        pass
    import maya.standalone
    maya.standalone.initialize(name="python")


_init_maya()
import maya.cmds as mc  # noqa: E402
import maya.mel as mel  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import lag_chain_tool as lct  # noqa: E402


def _gui_available():
    try:
        from maya import OpenMayaUI as omui
        return bool(int(omui.MQtUtil.mainWindow()))
    except Exception:
        return False


GUI_AVAILABLE = _gui_available()


def _fps():
    return float(mel.eval("currentTimeUnitToFPS"))


def _new_scene():
    try:
        mc.file(new=True, force=True)
    except Exception:
        pass


def _cubes(count, spacing=2.0, name="lctCube"):
    names = []
    for i in range(count):
        c = mc.polyCube(name="%s%d" % (name, i))[0]
        mc.setAttr(c + ".translateX", i * spacing)
        names.append(c)
    return names


def _rest(cubes, spacing=2.0):
    for i, c in enumerate(cubes):
        mc.setAttr(c + ".translateX", i * spacing)


def _pump():
    """Force one dependency-graph evaluation pass (batch, mayapy and GUI)."""
    mc.dgdirty(allPlugs=True)
    try:
        mc.refresh(force=True)
    except Exception:
        pass


def _eval_steps(cubes, steps):
    """Advance the chain by 'steps' DG evaluations.

    Maya evaluates nodes lazily: after dirtying, the expression only runs when
    one of its plugs is read (or a viewport refresh happens).  Read the
    translate channels after each dirty so the test works identically in
    mayapy standalone, mayabatch and the GUI.
    """
    for _ in range(steps):
        _pump()
        for c in cubes:
            for ax in ("X", "Y", "Z"):
                mc.getAttr(c + ".translate" + ax)


def _run_case(head_time, tail_time, head_amp, tail_amp, steps=6):
    _new_scene()
    cubes = _cubes(4)
    lct.build_lag_chain(
        cubes, head_time=head_time, tail_time=tail_time,
        head_amp=head_amp, tail_amp=tail_amp,
        axes=["X", "Y", "Z"], keep_gap=True)
    mc.setAttr(cubes[0] + ".translateX", 10.0)
    _eval_steps(cubes, steps)
    xs = [mc.getAttr(c + ".translateX") for c in cubes]
    return cubes, xs


# --------------------------------------------------------------------------
# logic / API tests
# --------------------------------------------------------------------------
class LogicTests(unittest.TestCase):

    def setUp(self):
        _new_scene()
        self.head = mc.polyCube(name="lctCube0")[0]
        mc.setAttr(self.head + ".translateX", 0.0)

    def tearDown(self):
        _new_scene()

    def test_four_keyable_attrs_and_defaults(self):
        cubes = _cubes(4)
        info = lct.build_lag_chain(cubes)
        head = cubes[0]
        self.assertEqual(info["head"], head)
        self.assertEqual(info["count"], 4)
        self.assertEqual(info["expressions"], 3)
        self.assertEqual(info["positions"], [0.0, 0.5, 1.0])
        self.assertAlmostEqual(info["head_time"], lct.DEFAULT_HEAD_TIME)
        self.assertAlmostEqual(info["tail_time"], lct.DEFAULT_TAIL_TIME)
        self.assertAlmostEqual(info["head_amp"], lct.DEFAULT_HEAD_AMP)
        self.assertAlmostEqual(info["tail_amp"], lct.DEFAULT_TAIL_AMP)

        for attr, _label, _nice, default, lo, hi in lct.PARAM_SPECS:
            self.assertTrue(mc.attributeQuery(attr, node=head, exists=True), attr)
            self.assertEqual(mc.attributeQuery(attr, node=head, attributeType=True), "double", attr)
            self.assertTrue(mc.attributeQuery(attr, node=head, keyable=True), attr)
            self.assertAlmostEqual(mc.getAttr(head + "." + attr), default, places=4)
            self.assertAlmostEqual(mc.attributeQuery(attr, node=head, minimum=True)[0], lo, places=4)
            self.assertAlmostEqual(mc.attributeQuery(attr, node=head, maximum=True)[0], hi, places=4)
            nice = mc.attributeQuery(attr, node=head, niceName=True)
            self.assertTrue(nice, "nice name missing for %s" % attr)

        # old single lag attribute must not come back
        self.assertFalse(mc.attributeQuery("lag", node=head, exists=True))
        self.assertTrue(mc.attributeQuery(lct.HEAD_MARKER_ATTR, node=head, exists=True))

        exprs = sorted(e for e in mc.ls(type="expression") if e.startswith("lagChainToolExpr"))
        self.assertEqual(exprs, ["lagChainToolExpr01", "lagChainToolExpr02", "lagChainToolExpr03"])

    def test_custom_initial_values(self):
        cubes = _cubes(3)
        lct.build_lag_chain(
            cubes, head_time=0.40, tail_time=1.20, head_amp=0.80, tail_amp=0.45,
            axes=["X"], keep_gap=False)
        head = cubes[0]
        self.assertAlmostEqual(mc.getAttr(head + ".lagHeadTime"), 0.40, places=4)
        self.assertAlmostEqual(mc.getAttr(head + ".lagTailTime"), 1.20, places=4)
        self.assertAlmostEqual(mc.getAttr(head + ".lagHeadAmp"), 0.80, places=4)
        self.assertAlmostEqual(mc.getAttr(head + ".lagTailAmp"), 0.45, places=4)
        info_positions = [round(lct._chain_position(i, 3), 6) for i in (1, 2)]
        self.assertEqual(info_positions, [0.0, 1.0])

    def test_param_validation(self):
        cubes = _cubes(3)
        for kwargs in (
            dict(head_time=0.0),
            dict(tail_time=99.0),
            dict(head_amp=-0.1),
            dict(tail_amp=1.5),
        ):
            with self.assertRaises(ValueError):
                lct.build_lag_chain(cubes, **kwargs)

    def test_clear_restores_positions_and_removes_everything(self):
        cubes = _cubes(4)
        lct.build_lag_chain(cubes)
        mc.setAttr(cubes[0] + ".translateX", 10.0)
        _eval_steps(cubes, 2)
        self.assertNotAlmostEqual(mc.getAttr(cubes[1] + ".translateX"), 2.0, places=3)

        n = lct.clear_lag_chain()
        self.assertEqual(n, 4)
        self.assertEqual(mc.ls(type="expression"), [])
        for i, c in enumerate(cubes):
            self.assertAlmostEqual(mc.getAttr(c + ".translateX"), i * 2.0, places=4)
            for attr in ("lagRestX", "lagRestY", "lagRestZ") + lct.PARAM_ATTRS + (
                    lct.HEAD_MARKER_ATTR, "lag"):
                self.assertFalse(mc.attributeQuery(attr, node=c, exists=True),
                                 "%s still on %s" % (attr, c))

    def test_interpolation_coefficients_and_expression_content(self):
        # helper directly
        self.assertAlmostEqual(lct._chain_position(1, 2), 0.0)
        self.assertAlmostEqual(lct._chain_position(1, 3), 0.0)
        self.assertAlmostEqual(lct._chain_position(2, 3), 1.0)
        self.assertAlmostEqual(lct._chain_position(1, 4), 0.0)
        self.assertAlmostEqual(lct._chain_position(2, 4), 0.5)
        self.assertAlmostEqual(lct._chain_position(3, 4), 1.0)

        cubes = _cubes(5)
        info = lct.build_lag_chain(cubes)
        expected = [0.0, 1.0 / 3.0, 2.0 / 3.0, 1.0]
        self.assertEqual(len(info["positions"]), 4)
        for got, exp in zip(info["positions"], expected):
            self.assertAlmostEqual(got, exp, places=5)

        for i, exp_pos in zip(range(1, 5), expected):
            expr = "lagChainToolExpr%02d" % i
            text = mc.getAttr(expr + ".expression")
            m = re.search(r"\$pos = ([0-9.]+);", text)
            self.assertIsNotNone(m, expr)
            self.assertAlmostEqual(float(m.group(1)), exp_pos, places=5)
            for token in ("lagHeadTime", "lagTailTime", "lagHeadAmp", "lagTailAmp",
                          "currentTimeUnitToFPS()", "exp(-$dt / $tau)",
                          "$tau = $headT + ($tailT - $headT) * $pos;",
                          "$amp = $headA + ($tailA - $headA) * $pos;",
                          "$s = $amp * exp(-$dt / $tau);"):
                self.assertIn(token, text, "%s missing in %s" % (token, expr))

    def test_time_and_amplitude_change_evaluation(self):
        fps = _fps()
        steps = 6
        cubes_b, xs_b = _run_case(0.15, 0.60, 1.0, 1.0, steps)
        cubes_s, xs_s = _run_case(1.50, 3.00, 1.0, 1.0, steps)   # slower time
        cubes_w, xs_w = _run_case(0.15, 0.60, 0.2, 0.2, steps)   # weaker amplitude

        # first follower sits at pos 0 -> only head params are used; target = 10 + 2 = 12
        def first_expected(time_s, amp):
            s = amp * math.exp(-(1.0 / fps) / time_s)
            return 12.0 + (2.0 - 12.0) * (s ** steps)

        self.assertAlmostEqual(xs_b[1], first_expected(0.15, 1.0), delta=0.05)
        self.assertAlmostEqual(xs_s[1], first_expected(1.5, 1.0), delta=0.05)
        self.assertAlmostEqual(xs_w[1], first_expected(0.15, 0.2), delta=0.05)

        # slower time -> follower is further behind; weaker amplitude -> closer to target
        self.assertLess(xs_s[1], xs_b[1])
        self.assertGreater(xs_w[1], xs_b[1])
        self.assertLess(xs_s[1], xs_w[1])

        # tail parameters must not affect the first follower...
        cubes_tt, xs_tt = _run_case(0.15, 3.00, 1.0, 1.0, steps)   # only tail time changes
        cubes_ta, xs_ta = _run_case(0.15, 0.60, 1.0, 0.2, steps)   # only tail amp changes
        self.assertAlmostEqual(xs_tt[1], xs_b[1], places=5)
        self.assertAlmostEqual(xs_ta[1], xs_b[1], places=5)
        # ...but they do affect the tail follower (pos 1)
        self.assertNotAlmostEqual(xs_tt[3], xs_b[3], places=3)
        self.assertNotAlmostEqual(xs_ta[3], xs_b[3], places=3)

    def test_live_channel_box_edit_updates_result_without_rebuild(self):
        fps = _fps()
        steps = 6
        _new_scene()
        cubes = _cubes(4)
        lct.build_lag_chain(cubes, head_time=0.15, tail_time=0.60,
                            head_amp=1.0, tail_amp=1.0)
        head = cubes[0]
        before = [mc.getAttr(e + ".expression") for e in sorted(mc.ls(type="expression"))]

        # change the head parameters through their attributes (like the Channel Box),
        # without rebuilding the chain or touching the expressions
        mc.setAttr(head + ".lagHeadTime", 1.50)
        mc.setAttr(head + ".lagTailTime", 3.00)
        after = [mc.getAttr(e + ".expression") for e in sorted(mc.ls(type="expression"))]
        self.assertEqual(before, after)

        mc.setAttr(head + ".translateX", 10.0)
        _eval_steps(cubes, steps)
        xs_live = [mc.getAttr(c + ".translateX") for c in cubes]

        s = math.exp(-(1.0 / fps) / 1.50)
        expected = 12.0 + (2.0 - 12.0) * (s ** steps)
        self.assertAlmostEqual(xs_live[1], expected, delta=0.05)
        self.assertLess(xs_live[1], 9.0)  # much slower than the 0.15 s default (~10.1)

    def test_legacy_lag_attrs_and_expressions_are_cleaned(self):
        _new_scene()
        a = mc.polyCube(name="legacyA")[0]
        b = mc.polyCube(name="legacyB")[0]
        mc.setAttr(a + ".translateX", 0.0)
        mc.setAttr(b + ".translateX", 3.0)
        for o in (a, b):
            for ax in ("X", "Y", "Z"):
                mc.addAttr(o, ln="lagRest" + ax, at="double",
                           dv=mc.getAttr(o + ".translate" + ax), keyable=False)
        mc.addAttr(a, ln="lag", at="double", dv=0.3, min=0.01, max=3.0, k=True)
        mc.addAttr(a, ln="lagChainToolHead", at="bool", dv=True, keyable=False)
        # legacy v1.0 expression (old single lag + old expression prefix)
        old_code = (
            "float $k = legacyA.lag;\n"
            "float $s = exp(-$k);\n"
            "float $tX = legacyA.translateX + (3.0);\n"
            "legacyB.translateX = $tX + (legacyB.translateX - $tX) * $s;\n"
        )
        mc.expression(s=old_code, n="lagChainToolExpr01", o=b, ae=True)
        mc.expression(s="int $lagChainExprDummy = 1;", n="lagChainExpr01", ae=False)
        # legacy lag chain responds to moving its head (legacyA)
        mc.setAttr(a + ".translateX", 2.0)
        _pump()
        mc.getAttr(b + ".translateX")

        n = lct.clear_lag_chain()
        self.assertEqual(n, 2)
        self.assertEqual(mc.ls(type="expression"), [])
        self.assertAlmostEqual(mc.getAttr(a + ".translateX"), 0.0, places=4)
        self.assertAlmostEqual(mc.getAttr(b + ".translateX"), 3.0, places=4)
        for o in (a, b):
            for attr in ("lag", "lagChainToolHead", "lagRestX", "lagRestY", "lagRestZ",
                         "lagHeadTime", "lagTailTime", "lagHeadAmp", "lagTailAmp"):
                self.assertFalse(mc.attributeQuery(attr, node=o, exists=True),
                                 "%s still on %s" % (attr, o))


class SourceCompatTests(unittest.TestCase):
    def test_pyside2_and_pyside6_enum_usage(self):
        with open(lct.__file__, "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("from PySide2 import QtWidgets, QtCore", src)
        self.assertIn("from PySide6 import QtWidgets, QtCore", src)
        self.assertIn("AlignmentFlag", src)
        self.assertIn("DeferredDelete", src)
        # no direct Qt5-only enum access that would break under PySide6
        self.assertNotIn("QtCore.Qt.AlignRight", src)
        self.assertNotIn("Qt.AlignRight", src)


# --------------------------------------------------------------------------
# GUI panel tests (only run inside a real Maya GUI session)
# --------------------------------------------------------------------------
def _close_panels():
    try:
        from PySide2 import QtWidgets
    except ImportError:
        from PySide6 import QtWidgets
    app = QtWidgets.QApplication.instance()
    if app is None:
        return
    for w in list(app.allWidgets()):
        if w.objectName() == lct.WINDOW_OBJECT_NAME:
            try:
                w.close()
                w.deleteLater()
            except Exception:
                pass
    app.processEvents()


@unittest.skipUnless(GUI_AVAILABLE, "requires a Maya GUI session (main window + Qt)")
class PanelTests(unittest.TestCase):

    def setUp(self):
        try:
            from PySide2 import QtWidgets
        except ImportError:
            from PySide6 import QtWidgets
        self.QtWidgets = QtWidgets
        self.app = QtWidgets.QApplication.instance()
        _new_scene()
        _close_panels()

    def tearDown(self):
        _close_panels()
        _new_scene()

    def _pump(self, n=20):
        for _ in range(n):
            self.app.processEvents()

    def _windows(self):
        return [w for w in self.app.allWidgets()
                if w.objectName() == lct.WINDOW_OBJECT_NAME]

    def test_panel_four_controls_singleton_live_update(self):
        w1 = lct.show()
        w2 = lct.show()
        self._pump()
        wins = self._windows()
        self.assertEqual(len(wins), 1)
        w = wins[0]
        self.assertTrue(w.isVisible())

        # 4 spin controls with correct ranges/defaults
        for attr, _label, _nice, default, lo, hi in lct.PARAM_SPECS:
            sp = w.param_spins[attr]
            self.assertIsInstance(sp, self.QtWidgets.QDoubleSpinBox)
            self.assertAlmostEqual(sp.minimum(), lo, places=4)
            self.assertAlmostEqual(sp.maximum(), hi, places=4)
            self.assertAlmostEqual(sp.value(), default, places=4)

        cubes = _cubes(4)
        mc.select(cubes, replace=True)
        self._pump()
        w.exec_btn.click()
        self._pump()
        head = cubes[0]
        for attr in lct.PARAM_ATTRS:
            self.assertTrue(mc.attributeQuery(attr, node=head, exists=True), attr)
        self.assertEqual(len([e for e in mc.ls(type="expression")
                              if e.startswith("lagChainToolExpr")]), 3)
        status = w.status_label.text()
        for label in ("头部延迟时间", "尾部延迟时间", "头部延迟幅度", "尾部延迟幅度"):
            self.assertIn(label, status)

        # live update: change any spin -> head attribute updates immediately
        w.param_spins[lct.TAIL_TIME_ATTR].setValue(1.25)
        self._pump(5)
        self.assertAlmostEqual(mc.getAttr(head + ".lagTailTime"), 1.25, places=3)
        self.assertIn("已实时更新", w.status_label.text())
        w.param_spins[lct.HEAD_AMP_ATTR].setValue(0.35)
        self._pump(5)
        self.assertAlmostEqual(mc.getAttr(head + ".lagHeadAmp"), 0.35, places=3)

        # channel box edit -> panel reads the head values back when head is (re)selected
        mc.setAttr(head + ".lagTailAmp", 0.42)
        w._last_sig = None
        w._refresh_summary()
        self._pump(5)
        self.assertAlmostEqual(w.param_spins[lct.TAIL_AMP_ATTR].value(), 0.42, places=2)

        # clear removes the four attrs and expressions
        w.clear_btn.click()
        self._pump(5)
        self.assertFalse(mc.attributeQuery(lct.HEAD_TIME_ATTR, node=head, exists=True))
        self.assertEqual(mc.ls(type="expression"), [])

        # close + reopen still gives exactly one panel
        w.close()
        self._pump()
        lct.show()
        self._pump()
        wins = self._windows()
        self.assertEqual(len(wins), 1)
        self.assertTrue(wins[0].isVisible())


if __name__ == "__main__":
    unittest.main(verbosity=2)
