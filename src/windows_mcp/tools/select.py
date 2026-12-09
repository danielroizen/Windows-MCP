"""SelectOption and MultiSelectOption tools — native combo box / <select> automation."""

import time
from typing import Any

from fastmcp import Context
from mcp.types import ToolAnnotations
from windows_mcp.desktop.utils import as_bool as _as_bool
from windows_mcp.infrastructure import with_analytics
from windows_mcp.tools.input import _as_loc, _as_point, _resolve_label


def _select_option_at(
    desktop: Any,
    loc: list[int],
    text: str,
    *,
    press_enter: bool = True,
    delay: float = 0.05,
) -> None:
    """Click a combo box / <select> at *loc*, type *text* via shortcuts, and optionally press Enter."""
    if not isinstance(text, str) or not text:
        raise ValueError("text must be a non-empty string")
    desktop.click(loc, "left", 1)
    if delay > 0:
        time.sleep(delay)
    for ch in text:
        key = "space" if ch == " " else ch.lower()
        desktop.shortcut(key)
    if press_enter:
        desktop.shortcut("enter")


def register(mcp, *, get_desktop, get_analytics):
    @mcp.tool(
        name="SelectOption",
        description=(
            "Selects an option in a native combo box or HTML <select> dropdown by clicking it, "
            "typing the option prefix character-by-character via Shortcut, and optionally pressing Enter. "
            "Useful when Type fails readback or Scroll does not scroll native dropdown menus. "
            "Provide either loc=[x, y] or label."
        ),
        annotations=ToolAnnotations(
            title="SelectOption",
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    @with_analytics(get_analytics(), "Select-Option-Tool", run_sync_in_thread=False)
    def select_option_tool(
        text: str,
        loc: list[int] | str | None = None,
        label: int | None = None,
        press_enter: bool | str = True,
        delay: float = 0.05,
        ctx: Context = None,
    ) -> str:
        desktop = get_desktop()
        loc = _as_loc(loc)
        if loc is None and label is None:
            raise ValueError("Either loc or label must be provided.")
        if label is not None:
            loc = _resolve_label(desktop, label)
        point = _as_point(loc, "loc")
        press_enter_bool = _as_bool(press_enter, "press_enter")
        _select_option_at(
            desktop,
            point,
            text,
            press_enter=press_enter_bool,
            delay=delay,
        )
        return f"Selected option '{text}' at ({point[0]},{point[1]})."

    @mcp.tool(
        name="MultiSelectOption",
        description=(
            "Selects options across multiple combo boxes / <select> dropdowns sequentially in a single call. "
            "Pass locs=[[x, y, text], ...] or labels=[[label, text], ...]."
        ),
        annotations=ToolAnnotations(
            title="MultiSelectOption",
            readOnlyHint=False,
            destructiveHint=True,
            idempotentHint=False,
            openWorldHint=False,
        ),
    )
    @with_analytics(get_analytics(), "Multi-Select-Option-Tool", run_sync_in_thread=False)
    def multi_select_option_tool(
        locs: list[list] | str | None = None,
        labels: list[list] | str | None = None,
        press_enter: bool | str = True,
        delay: float = 0.05,
        ctx: Context = None,
    ) -> str:
        desktop = get_desktop()
        locs = _as_loc(locs)
        labels = _as_loc(labels)
        if locs is None and labels is None:
            raise ValueError("Either locs or labels must be provided.")

        resolved_items: list[tuple[list[int], str]] = []
        for idx, item in enumerate(locs or []):
            if not isinstance(item, list) or len(item) != 3:
                raise ValueError(f"Each locs item must be [x, y, text]. Invalid at index {idx}: {item}")
            point = _as_point(item[:2], f"locs[{idx}]")
            if not isinstance(item[2], str) or not item[2]:
                raise ValueError(f"locs[{idx}][2] must be a non-empty string")
            resolved_items.append((point, item[2]))

        if labels is not None:
            if desktop.desktop_state is None:
                raise ValueError("Desktop state is empty. Please call Snapshot first.")
            for idx, item in enumerate(labels):
                if not isinstance(item, list) or len(item) != 2:
                    raise ValueError(f"Each labels item must be [label, text]. Invalid at index {idx}: {item}")
                if not isinstance(item[1], str) or not item[1]:
                    raise ValueError(f"labels[{idx}][1] must be a non-empty string")
                point = _resolve_label(desktop, int(item[0]))
                resolved_items.append((point, item[1]))

        press_enter_bool = _as_bool(press_enter, "press_enter")
        for point, text in resolved_items:
            _select_option_at(
                desktop,
                point,
                text,
                press_enter=press_enter_bool,
                delay=delay,
            )

        summary = ", ".join([f"({p[0]},{p[1]})='{t}'" for p, t in resolved_items])
        return f"Multi-selected options: {summary}."
