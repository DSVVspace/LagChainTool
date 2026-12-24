# -*- coding: utf-8 -*-
"""LagChainTool package entry.

In Maya Python:
    import LagChainTool
    LagChainTool.show()
"""

__version__ = "1.0.0"

from .lag_chain_tool import (
    show,
    build_lag_chain,
    clear_lag_chain,
    selected_transforms,
)

__all__ = [
    "show",
    "build_lag_chain",
    "clear_lag_chain",
    "selected_transforms",
    "__version__",
]
