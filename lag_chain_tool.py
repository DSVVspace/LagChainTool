# -*- coding: utf-8 -*-
"""LagChainTool — expression-based exponential delay chain for Maya.

Usage in Maya (after copying the package into your Maya scripts folder):
    import LagChainTool
    LagChainTool.show()

Or from the Maya command line:
    LagChainTool;

Workflow: select 2+ objects -> set parameters -> click Execute.

Delay model (v1.1.0)
--------------------
The chain head carries four keyable attributes that can be tuned live in the
Channel Box or from the panel:

    lagHeadTime / lagTailTime : delay time constant in seconds (>= 0.01)
    lagHeadAmp  / lagTailAmp  : delay amplitude in 0..1
                                (1 = full exponential lag, 0 = instant follow)

Every follower interpolates the four head attributes by its normalized
position along the chain (first follower -> head params, last follower ->
tail params, linear in between) and steps toward
"previous object + rest offset" once per evaluation:

    tau   = head_time + (tail_time - head_time) * pos          (seconds)
    amp   = head_amp  + (tail_amp  - head_amp)  * pos          (0..1)
    s     = amp * exp(-(1 / fps) / tau)                        (fps-aware)
    pos_i <- target_i + (pos_i - target_i) * s

- Larger time -> slower convergence per second -> longer lasting lag.
- Larger amplitude -> more of the lag displacement is kept each step ->
  stronger lag; 0 makes the follower snap to the target.
The scene's current frame rate is read inside every expression
(``currentTimeUnitToFPS()``) so the feel is consistent at different fps.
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

# --------------------------------------------------------------------------
# chain parameters (stored as keyable attributes on the chain head)
# --------------------------------------------------------------------------
HEAD_TIME_ATTR = "lagHeadTime"
TAIL_TIME_ATTR = "lagTailTime"
HEAD_AMP_ATTR = "lagHeadAmp"
TAIL_AMP_ATTR = "lagTailAmp"
HEAD_MARKER_ATTR = "lagChainToolHead"
LEGACY_LAG_ATTR = "lag"  # v1.0.x single-lag attribute, cleaned up as well

DEFAULT_HEAD_TIME = 0.15  # seconds
DEFAULT_TAIL_TIME = 0.60  # seconds
DEFAULT_HEAD_AMP = 1.0    # 0..1
DEFAULT_TAIL_AMP = 1.0    # 0..1
TIME_MIN, TIME_MAX = 0.01, 5.0
AMP_MIN, AMP_MAX = 0.0, 1.0

# (attribute, panel label, nice name, default, min, max)
PARAM_SPECS = (
    (HEAD_TIME_ATTR, "头部延迟时间", "头部延迟时间 (s)", DEFAULT_HEAD_TIME, TIME_MIN, TIME_MAX),
    (TAIL_TIME_ATTR, "尾部延迟时间", "尾部延迟时间 (s)", DEFAULT_TAIL_TIME, TIME_MIN, TIME_MAX),
    (HEAD_AMP_ATTR, "头部延迟幅度", "头部延迟幅度 (0~1)", DEFAULT_HEAD_AMP, AMP_MIN, AMP_MAX),
    (TAIL_AMP_ATTR, "尾部延迟幅度", "尾部延迟幅度 (0~1)", DEFAULT_TAIL_AMP, AMP_MIN, AMP_MAX),
)
PARAM_ATTRS = tuple(spec[0] for spec in PARAM_SPECS)
DEFAULTS = tuple(spec[3] for spec in PARAM_SPECS)

_window = None


# --------------------------------------------------------------------------
# scene helpers
# --------------------------------------------------------------------------
def _attr_exists(node, attr):
    return mc.attributeQuery(attr, node=node, exists=True)


def _nodes_with_attr(attr):
    return [n for n in (mc.ls(type="transform") or []) if _attr_exists(n, attr)]


def _chain_members():
    """All transforms that belong to a LagChainTool chain (new or legacy)."""
    out = []
    seen = set()
    for probe in ("lagRestX", HEAD_TIME_ATTR, HEAD_MARKER_ATTR):
        for n in _nodes_with_attr(probe):
            if n not in seen:
                seen.add(n)
                out.append(n)
    return out


def _chain_heads():
    """Chain head transforms (new v1.1 attributes or legacy marker)."""
    out = []
    seen = set()
    for probe in (HEAD_MARKER_ATTR, HEAD_TIME_ATTR):
        for n in _nodes_with_attr(probe):
            if n not in seen:
                seen.add(n)
                out.append(n)
    return out


def _first_chain_head():
    heads = _chain_heads()
    return heads[0] if heads else None


def _write_head_params(head, values):
    """Push the four parameter values onto an existing chain head (live tuning)."""
    for attr, val in zip(PARAM_ATTRS, values):
        if _attr_exists(head, attr):
            mc.setAttr(head + "." + attr, float(val))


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
    """Remove the tool's expressions/attributes and put members back at rest.

    Cleans both the v1.1.0 four-attribute layout and legacy v1.0.x scenes that
    still carry the single ``lag`` attribute / old expressions.
    """
    _delete_our_expressions()
    members = _chain_members()
    for o in members:
        for ax in AXES:
            rest_attr = REST_ATTR[ax]
            if _attr_exists(o, rest_attr):
                mc.setAttr(o + "." + SHORT_TRANS[ax], mc.getAttr(o + "." + rest_attr))
    for o in members:
        for ax in AXES:
            if _attr_exists(o, REST_ATTR[ax]):
                mc.deleteAttr(o + "." + REST_ATTR[ax])
        for attr in (LEGACY_LAG_ATTR,) + PARAM_ATTRS + (HEAD_MARKER_ATTR,):
            if _attr_exists(o, attr):
                mc.deleteAttr(o + "." + attr)
    return len(members)


def _chain_position(index, count):
    """Normalized position of follower ``index`` (1..count-1) along the chain.

    0.0 = first follower (closest to the head -> head parameters)
    1.0 = last follower (tail -> tail parameters)
    Linear in between. With only one follower it sits at the head end (0.0).
    """
    if count <= 2:
        return 0.0
    return float(index - 1) / float(count - 2)


def _validate_param(value, spec):
    attr, label, _nice, _default, lo, hi = spec
    try:
        fval = float(value)
    except (TypeError, ValueError):
        raise ValueError("%s 必须是数字：%r" % (label, value))
    if not (lo <= fval <= hi):
        raise ValueError("%s 超出范围 [%s, %s]：%s" % (label, lo, hi, fval))
    return fval


def _add_double_attr(node, ln, dv, lo, hi, keyable=True, nice=None):
    kwargs = dict(ln=ln, at="double", dv=dv, min=lo, max=hi, k=keyable)
    if nice:
        try:
            mc.addAttr(node, nn=nice, **kwargs)
            return
        except Exception:
            pass  # fall back to a plain attribute name if nice names are unsupported
    mc.addAttr(node, **kwargs)


def build_lag_chain(objs, head_time=DEFAULT_HEAD_TIME, tail_time=DEFAULT_TAIL_TIME,
                    head_amp=DEFAULT_HEAD_AMP, tail_amp=DEFAULT_TAIL_AMP,
                    axes=None, keep_gap=True):
    """Build the chain on 'objs' (ordered head -> tail). Returns info dict.

    Parameters
    ----------
    objs : list[str]
        Ordered transforms, index 0 is the chain head.
    head_time, tail_time : float
        Delay time constant in seconds for the head/tail end of the chain
        (0.01 .. 5.0). Converted to per-evaluation decay with the scene fps.
    head_amp, tail_amp : float
        Delay amplitude 0..1 for the head/tail end (1 = full lag,
        0 = instant follow).
    axes : iterable[str] | None
        Axes affected, subset of ("X", "Y", "Z"); None means all three.
    keep_gap : bool
        Keep the original spacing between neighbours, or collapse them.
    """
    if len(objs) < 2:
        raise ValueError("至少需要 2 个物体")

    head_time = _validate_param(head_time, PARAM_SPECS[0])
    tail_time = _validate_param(tail_time, PARAM_SPECS[1])
    head_amp = _validate_param(head_amp, PARAM_SPECS[2])
    tail_amp = _validate_param(tail_amp, PARAM_SPECS[3])
    axes = list(AXES) if axes is None else [ax for ax in AXES if ax in axes]
    if not axes:
        raise ValueError("至少勾选一个影响轴向（X / Y / Z）")

    # executing again replaces the previous chain (cleans legacy lag as well)
    clear_lag_chain()

    head = objs[0]

    # rest positions: snapshot current positions (rest attrs were just cleaned)
    rest = {}
    for o in objs:
        rest[o] = [mc.getAttr(o + "." + SHORT_TRANS[a]) for a in AXES]
        for ax, val in zip(AXES, rest[o]):
            mc.addAttr(o, ln=REST_ATTR[ax], at="double", dv=val, keyable=False)

    # four shared delay parameters on the chain head
    values = (head_time, tail_time, head_amp, tail_amp)
    for spec, value in zip(PARAM_SPECS, values):
        attr, _label, nice, _default, lo, hi = spec
        if _attr_exists(head, attr):
            mc.setAttr(head + "." + attr, value)
        else:
            _add_double_attr(head, attr, value, lo, hi, keyable=True, nice=nice)
    if not _attr_exists(head, HEAD_MARKER_ATTR):
        mc.addAttr(head, ln=HEAD_MARKER_ATTR, at="bool", dv=True, keyable=False)

    # one expression per follower, interpolating the four head attributes
    n_expr = 0
    positions = []
    for i in range(1, len(objs)):
        prev, cur = objs[i - 1], objs[i]
        pos = _chain_position(i, len(objs))
        positions.append(round(pos, 6))
        lines = [
            "float $fps = currentTimeUnitToFPS();",
            "if ($fps < 1.0) $fps = 24.0;",
            "float $dt = 1.0 / $fps;",
            "float $pos = %.6f;" % pos,
            "float $headT = %s.%s;" % (head, HEAD_TIME_ATTR),
            "float $tailT = %s.%s;" % (head, TAIL_TIME_ATTR),
            "float $headA = %s.%s;" % (head, HEAD_AMP_ATTR),
            "float $tailA = %s.%s;" % (head, TAIL_AMP_ATTR),
            "float $tau = $headT + ($tailT - $headT) * $pos;",
            "if ($tau < 0.001) $tau = 0.001;",
            "float $amp = $headA + ($tailA - $headA) * $pos;",
            "if ($amp < 0.0) $amp = 0.0;",
            "float $s = $amp * exp(-$dt / $tau);",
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

    return {
        "head": head,
        "tail": objs[-1],
        "count": len(objs),
        "expressions": n_expr,
        "head_time": head_time,
        "tail_time": tail_time,
        "head_amp": head_amp,
        "tail_amp": tail_amp,
        "positions": positions,
    }


# --------------------------------------------------------------------------
# UI
# --------------------------------------------------------------------------
class LagChainWindow(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super(LagChainWindow, self).__init__(parent)
        self.setObjectName(WINDOW_OBJECT_NAME)
        self.setWindowTitle("指数延迟链 · Lag Chain")
        self.setModal(False)
        self.setMinimumWidth(560)
        self._last_sig = None
        self._loading_params = False
        self._build_ui()
        self._load_params_from_head(_first_chain_head())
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
            "每个物体按链上的位置（头 → 尾线性插值）取「延迟时间」与「延迟幅度」，"
            "按 exp(-dt/时间) × 幅度 向「前一个物体 + 原始间距」靠近。")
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
        par_box = QtWidgets.QGroupBox("2  参数（链头 4 个通道，可在通道盒实时调整）")
        form = QtWidgets.QFormLayout(par_box)
        form.setLabelAlignment(_ALIGN_RIGHT)

        self.param_spins = {}
        for attr, label, _nice, default, lo, hi in PARAM_SPECS:
            sp = QtWidgets.QDoubleSpinBox()
            sp.setObjectName("lagChainSpin_" + attr)
            sp.setDecimals(2)
            sp.setRange(lo, hi)
            if "Time" in attr:
                sp.setSingleStep(0.05)
                sp.setSuffix(" s")
                sp.setToolTip("%s：延迟时间常数（秒），范围 %s ~ %s；越大滞后越久。" % (label, lo, hi))
                row_label = "%s (s)：" % label
            else:
                sp.setSingleStep(0.05)
                sp.setSuffix("")
                sp.setToolTip("%s：延迟幅度，范围 %s ~ %s；1 = 完整延迟，0 = 立即跟随。" % (label, lo, hi))
                row_label = "%s (0~1)：" % label
            sp.setValue(default)
            self.param_spins[attr] = sp
            form.addRow(row_label, sp)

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
            "提示：执行后选中链头物体，在通道盒改 lagHeadTime / lagTailTime / "
            "lagHeadAmp / lagTailAmp，或直接改本面板的 4 个数值，都会实时更新整条链。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #9aa4b2;")
        root.addWidget(hint)

        for sp in self.param_spins.values():
            sp.valueChanged.connect(self._on_params_changed)
        self.order_combo.currentIndexChanged.connect(self._refresh_summary)
        self.reverse_cb.toggled.connect(self._refresh_summary)
        self.exec_btn.clicked.connect(self._on_execute)
        self.clear_btn.clicked.connect(self._on_clear)

    # ---- parameter widgets <-> chain head ----
    def _param_values(self):
        return tuple(float(self.param_spins[attr].value()) for attr in PARAM_ATTRS)

    def _set_param_widgets(self, values):
        self._loading_params = True
        try:
            for attr, val in zip(PARAM_ATTRS, values):
                sp = self.param_spins[attr]
                sp.blockSignals(True)
                sp.setValue(float(val))
                sp.blockSignals(False)
        finally:
            self._loading_params = False

    def _load_params_from_head(self, head):
        if not head or not _attr_exists(head, HEAD_TIME_ATTR):
            return
        values = []
        for attr, spec in zip(PARAM_ATTRS, PARAM_SPECS):
            if _attr_exists(head, attr):
                values.append(mc.getAttr(head + "." + attr))
            else:
                values.append(spec[3])
        self._set_param_widgets(values)

    def _on_params_changed(self, *_args):
        if self._loading_params:
            return
        values = self._param_values()
        heads = _chain_heads()
        if not heads:
            self.status_label.setText(
                "参数已调整（尚未创建延迟链）；点击「执行 · 创建延迟链」后生效。")
            return
        for head in heads:
            _write_head_params(head, values)
        mc.refresh()
        msg = "已实时更新链头参数：头部延迟时间 %.2fs · 尾部延迟时间 %.2fs · 头部延迟幅度 %.2f · 尾部延迟幅度 %.2f" % values
        self.status_label.setText(msg)
        print("[LagChainTool] " + msg)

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
        for o in objs:
            if _attr_exists(o, HEAD_TIME_ATTR):
                self._load_params_from_head(o)
                break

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
        head_time, tail_time, head_amp, tail_amp = self._param_values()
        keep_gap = self.keep_gap_cb.isChecked()
        try:
            info = build_lag_chain(
                ordered,
                head_time=head_time, tail_time=tail_time,
                head_amp=head_amp, tail_amp=tail_amp,
                axes=axes, keep_gap=keep_gap)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "执行失败", str(e))
            return
        mc.select(ordered[0], replace=True)
        mc.refresh()
        msg = ("已创建：链头 %s → 链尾 %s（共 %d 个物体，%d 条表达式）· "
               "头部延迟时间 %.2fs / 尾部延迟时间 %.2fs · 头部延迟幅度 %.2f / 尾部延迟幅度 %.2f" % (
                   info["head"], info["tail"], info["count"], info["expressions"],
                   head_time, tail_time, head_amp, tail_amp))
        self.status_label.setText(msg)
        print("[LagChainTool] " + msg)
        self._last_sig = None  # force selection summary refresh after select(head)

    def _on_clear(self):
        try:
            n = clear_lag_chain()
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "清除失败", str(e))
            return
        mc.refresh()
        msg = "已清除 %d 个物体的延迟效果（含旧 lag 与新 4 属性）并复位到原始位置。" % n
        self.status_label.setText(msg)
        print("[LagChainTool] " + msg)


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
