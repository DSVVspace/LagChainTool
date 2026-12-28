# -*- coding: utf-8 -*-
"""LagChainTool — expression-based exponential delay chain for Maya.

Usage in Maya (after copying the package into your Maya scripts folder):
    import LagChainTool
    LagChainTool.show()

Or from the Maya command line:
    LagChainTool;

Workflow: select 2+ objects -> set parameters -> click Execute.
Each follower gets an expression that steps toward
"previous object + rest offset" by the factor exp(-lag) on every evaluation.
The chain head gets a keyable 'lag' attribute for live tuning in the Channel Box.
"""

try:
    from PySide2 import QtWidgets, QtCore
    import shiboken2 as shiboken
except ImportError:  # Maya 2025+
    from PySide6 import QtWidgets, QtCore
    import shiboken6 as shiboken

from maya import OpenMayaUI as omui
import maya.cmds as mc

# Qt6 (PySide6) moved enum members under Qt.AlignmentFlag; keep one code path for both.
_ALIGN_RIGHT = getattr(QtCore.Qt, "AlignmentFlag", QtCore.Qt).AlignRight

WINDOW_OBJECT_NAME = "lagChainToolWindow"

# Qt5 exposes QEvent.DeferredDelete directly, Qt6 nests it under QEvent.Type.
_QT_EVENT = getattr(QtCore, "QEvent", None)
_DEFERRED_DELETE = getattr(_QT_EVENT, "DeferredDelete", None)
if _DEFERRED_DELETE is None and _QT_EVENT is not None:
    _DEFERRED_DELETE = getattr(getattr(_QT_EVENT, "Type", None), "DeferredDelete", None)

EXPR_PREFIXES = ("lagChainExpr", "lagChainToolExpr")
AXES = ("X", "Y", "Z")
TRANS_ATTR = {"X": "translateX", "Y": "translateY", "Z": "translateZ"}
SHORT_TRANS = {"X": "tx", "Y": "ty", "Z": "tz"}
REST_ATTR = {"X": "lagRestX", "Y": "lagRestY", "Z": "lagRestZ"}

ORDER_MODES = ["自动（最长轴）", "X 轴", "Y 轴", "Z 轴", "选择顺序"]

_window = None


# --------------------------------------------------------------------------
# scene helpers
# --------------------------------------------------------------------------
def _attr_exists(node, attr):
    return mc.attributeQuery(attr, node=node, exists=True)


def _nodes_with_attr(attr):
    return [n for n in (mc.ls(type="transform") or []) if _attr_exists(n, attr)]


def selected_transforms():
    """Current selection as unique transform names, preserving selection order."""
    out = []
    seen = set()
    for s in (mc.ls(selection=True, long=False) or []):
        if mc.nodeType(s) == "transform":
            t = s
        else:
            parents = mc.listRelatives(s, parent=True, fullPath=False) or []
            if not parents:
                continue
            t = parents[0]
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _order_objects(objs, mode, reverse):
    if not objs:
        return []
    if mode == "选择顺序":
        ordered = list(objs)
    else:
        coords = {o: mc.xform(o, q=True, ws=True, t=True) for o in objs}
        if mode == "自动（最长轴）":
            spans = []
            for i in range(3):
                vals = [coords[o][i] for o in objs]
                spans.append(max(vals) - min(vals))
            axis_idx = max(range(3), key=lambda i: spans[i])
        else:
            axis_idx = {"X 轴": 0, "Y 轴": 1, "Z 轴": 2}.get(mode, 0)
        ordered = sorted(objs, key=lambda o: coords[o][axis_idx])
    if reverse:
        ordered.reverse()
    return ordered


def _delete_our_expressions():
    for ex in (mc.ls(type="expression") or []):
        if ex.startswith(EXPR_PREFIXES):
            mc.delete(ex)


def clear_lag_chain():
    """Remove the tool's expressions/attributes and put members back at rest."""
    _delete_our_expressions()
    members = _nodes_with_attr("lagRestX")
    for o in members:
        for ax in AXES:
            rest_attr = REST_ATTR[ax]
            if _attr_exists(o, rest_attr):
                mc.setAttr(o + "." + SHORT_TRANS[ax], mc.getAttr(o + "." + rest_attr))
    for o in members:
        for ax in AXES:
            if _attr_exists(o, REST_ATTR[ax]):
                mc.deleteAttr(o + "." + REST_ATTR[ax])
        if _attr_exists(o, "lag"):
            mc.deleteAttr(o + ".lag")
        if _attr_exists(o, "lagChainToolHead"):
            mc.deleteAttr(o + ".lagChainToolHead")
    return len(members)


def build_lag_chain(objs, lag, axes, keep_gap):
    """Build the chain on 'objs' (ordered head -> tail). Returns info dict."""
    if len(objs) < 2:
        raise ValueError("至少需要 2 个物体")

    # executing again replaces the previous chain
    clear_lag_chain()

    head = objs[0]

    # rest positions: reuse stored values if they exist, otherwise snapshot now
    rest = {}
    for o in objs:
        if _attr_exists(o, "lagRestX"):
            rest[o] = [mc.getAttr(o + "." + REST_ATTR[a]) for a in AXES]
        elif _attr_exists(o, "restX"):
            rest[o] = [mc.getAttr(o + ".rest" + a) for a in AXES]
        else:
            rest[o] = [mc.getAttr(o + "." + SHORT_TRANS[a]) for a in AXES]
        for ax, val in zip(AXES, rest[o]):
            if not _attr_exists(o, REST_ATTR[ax]):
                mc.addAttr(o, ln=REST_ATTR[ax], at="double", dv=val, keyable=False)
        for ax in AXES:
            mc.setAttr(o + "." + SHORT_TRANS[ax], mc.getAttr(o + "." + REST_ATTR[ax]))

    # shared lag control on the head
    if not _attr_exists(head, "lag"):
        mc.addAttr(head, ln="lag", at="double", dv=lag, min=0.01, max=3.0, k=True)
    else:
        mc.setAttr(head + ".lag", lag)
    if not _attr_exists(head, "lagChainToolHead"):
        mc.addAttr(head, ln="lagChainToolHead", at="bool", dv=True, keyable=False)

    # one expression per follower
    n_expr = 0
    for i in range(1, len(objs)):
        prev, cur = objs[i - 1], objs[i]
        lines = [
            "float $k = %s.lag;" % head,
            "float $s = exp(-$k);",
        ]
        for ax in axes:
            idx = AXES.index(ax)
            off = (rest[cur][idx] - rest[prev][idx]) if keep_gap else 0.0
            tvar = "$t" + ax
            lines.append("float %s = %s.%s + (%.6f);" % (tvar, prev, TRANS_ATTR[ax], off))
            lines.append("%s.%s = %s + (%s.%s - %s) * $s;" % (
                cur, TRANS_ATTR[ax], tvar, cur, TRANS_ATTR[ax], tvar))
        code = "\n".join(lines) + "\n"
        name = "lagChainToolExpr%02d" % i
        mc.expression(s=code, n=name, o=cur, ae=True)
        n_expr += 1

    return {"head": head, "tail": objs[-1], "count": len(objs), "expressions": n_expr}


# --------------------------------------------------------------------------
# UI
# --------------------------------------------------------------------------
class LagChainWindow(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super(LagChainWindow, self).__init__(parent)
        self.setObjectName(WINDOW_OBJECT_NAME)
        self.setWindowTitle("指数延迟链 · Lag Chain")
        self.setModal(False)
        self.setMinimumWidth(520)
        self._last_sig = None
        self._build_ui()
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self._refresh_summary)
        self._timer.start(350)
        self._refresh_summary()

    def _build_ui(self):
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        title = QtWidgets.QLabel("指数延迟链工具")
        title.setStyleSheet("font-size: 17px; font-weight: 600;")
        root.addWidget(title)

        intro = QtWidgets.QLabel(
            "选择一串物体（至少 2 个）→ 设置参数 → 点击执行。\n"
            "每个物体在每次求值时按 exp(-lag) 向「前一个物体 + 原始间距」靠近。")
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #9aa4b2;")
        root.addWidget(intro)

        # ---- 1. selection ----
        sel_box = QtWidgets.QGroupBox("1  选择物体")
        sel_lay = QtWidgets.QVBoxLayout(sel_box)
        self.sel_label = QtWidgets.QLabel("当前选择：无")
        self.sel_label.setWordWrap(True)
        self.sel_label.setStyleSheet("font-weight: 600;")
        sel_lay.addWidget(self.sel_label)
        tip = QtWidgets.QLabel("直接在视口或大纲中框选 / Shift 多选；面板会自动刷新选择。")
        tip.setStyleSheet("color: #9aa4b2;")
        tip.setWordWrap(True)
        sel_lay.addWidget(tip)
        root.addWidget(sel_box)

        # ---- 2. parameters ----
        par_box = QtWidgets.QGroupBox("2  参数")
        form = QtWidgets.QFormLayout(par_box)
        form.setLabelAlignment(_ALIGN_RIGHT)

        self.lag_spin = QtWidgets.QDoubleSpinBox()
        self.lag_spin.setRange(0.01, 3.0)
        self.lag_spin.setDecimals(2)
        self.lag_spin.setSingleStep(0.05)
        self.lag_spin.setValue(0.30)
        self.lag_spin.setSuffix("   (越大越拖)")
        form.addRow("延迟系数 lag：", self.lag_spin)

        ax_row = QtWidgets.QHBoxLayout()
        self.ax_cbs = {}
        for ax in AXES:
            cb = QtWidgets.QCheckBox(ax)
            cb.setChecked(True)
            self.ax_cbs[ax] = cb
            ax_row.addWidget(cb)
        ax_row.addStretch(1)
        form.addRow("影响轴向：", ax_row)

        self.order_combo = QtWidgets.QComboBox()
        self.order_combo.addItems(ORDER_MODES)
        form.addRow("链条排序：", self.order_combo)

        self.reverse_cb = QtWidgets.QCheckBox("反向排序（交换链头 / 链尾）")
        form.addRow("", self.reverse_cb)

        self.keep_gap_cb = QtWidgets.QCheckBox("保持原始间距（取消勾选则全部贴到前一个物体上）")
        self.keep_gap_cb.setChecked(True)
        form.addRow("间距：", self.keep_gap_cb)

        root.addWidget(par_box)

        # ---- 3. actions ----
        btn_row = QtWidgets.QHBoxLayout()
        self.exec_btn = QtWidgets.QPushButton("执行 · 创建延迟链")
        self.exec_btn.setMinimumHeight(36)
        self.exec_btn.setStyleSheet(
            "QPushButton { background: #2f7ed8; color: white; font-weight: 600;"
            " border-radius: 4px; padding: 6px 14px; }"
            "QPushButton:hover { background: #3b8ce8; }"
            "QPushButton:pressed { background: #2567b3; }")
        self.clear_btn = QtWidgets.QPushButton("清除延迟效果")
        self.clear_btn.setMinimumHeight(36)
        btn_row.addWidget(self.exec_btn, 3)
        btn_row.addWidget(self.clear_btn, 1)
        root.addLayout(btn_row)

        self.status_label = QtWidgets.QLabel("就绪。")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color: #7f8c9a;")
        root.addWidget(self.status_label)

        hint = QtWidgets.QLabel(
            "提示：执行后选中链头物体，在通道盒里改 lag 属性即可实时调整延迟。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #9aa4b2;")
        root.addWidget(hint)

        self.order_combo.currentIndexChanged.connect(self._refresh_summary)
        self.reverse_cb.toggled.connect(self._refresh_summary)
        self.exec_btn.clicked.connect(self._on_execute)
        self.clear_btn.clicked.connect(self._on_clear)

    def _refresh_summary(self):
        objs = selected_transforms()
        sig = (tuple(objs), self.order_combo.currentText(), self.reverse_cb.isChecked())
        if sig == self._last_sig:
            return
        self._last_sig = sig
        if not objs:
            self.sel_label.setText("当前选择：无（请先在视口或大纲中选择物体）")
        elif len(objs) == 1:
            self.sel_label.setText("当前选择：1 个物体（%s）—— 至少需要 2 个" % objs[0])
        else:
            ordered = _order_objects(objs, self.order_combo.currentText(), self.reverse_cb.isChecked())
            self.sel_label.setText("当前选择：%d 个物体　%s → %s（链头 → 链尾）" % (
                len(ordered), ordered[0], ordered[-1]))

    def _on_execute(self):
        objs = selected_transforms()
        if len(objs) < 2:
            QtWidgets.QMessageBox.warning(self, "指数延迟链", "请先在场景中选择至少 2 个物体。")
            return
        axes = [ax for ax in AXES if self.ax_cbs[ax].isChecked()]
        if not axes:
            QtWidgets.QMessageBox.warning(self, "指数延迟链", "至少勾选一个影响轴向（X / Y / Z）。")
            return
        ordered = _order_objects(objs, self.order_combo.currentText(), self.reverse_cb.isChecked())
        lag = float(self.lag_spin.value())
        keep_gap = self.keep_gap_cb.isChecked()
        try:
            info = build_lag_chain(ordered, lag, axes, keep_gap)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "执行失败", str(e))
            return
        mc.select(ordered[0], replace=True)
        mc.refresh()
        self.status_label.setText(
            "已创建：链头 %s → 链尾 %s（共 %d 个物体，%d 条表达式），lag = %.2f" % (
                info["head"], info["tail"], info["count"], info["expressions"], lag))

    def _on_clear(self):
        try:
            n = clear_lag_chain()
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "清除失败", str(e))
            return
        mc.refresh()
        self.status_label.setText("已清除 %d 个物体的延迟效果并复位到原始位置。" % n)


def _flush_deferred_deletes():
    """Process pending deleteLater() right away so closed panels really disappear."""
    if _DEFERRED_DELETE is None:
        return
    try:
        QtCore.QCoreApplication.sendPostedEvents(None, _DEFERRED_DELETE)
    except Exception:
        pass


def _close_existing_windows():
    """Close any panel window left over from a previous call or module reload.

    The panel is opened from several entry points (MEL command, shelf button,
    Python import).  Each call must reuse the single visible panel instead of
    stacking duplicate windows; after ``importlib.reload`` the module-level
    ``_window`` reference is gone, so also scan the widget tree by object name.
    """
    try:
        widgets = list(QtWidgets.QApplication.allWidgets())
    except Exception:
        widgets = []
    for w in widgets:
        try:
            if w.objectName() == WINDOW_OBJECT_NAME and shiboken.isValid(w):
                w.close()
                w.deleteLater()
        except Exception:
            pass
    _flush_deferred_deletes()


def show():
    global _window
    try:
        if _window is not None and shiboken.isValid(_window):
            _window.close()
            _window.deleteLater()
    except Exception:
        pass
    _window = None
    _close_existing_windows()
    ptr = omui.MQtUtil.mainWindow()
    parent = shiboken.wrapInstance(int(ptr), QtWidgets.QWidget) if ptr else None
    _window = LagChainWindow(parent)
    _window.show()
    _window.raise_()
    _window.activateWindow()
    return _window


if __name__ == "__main__":
    show()
