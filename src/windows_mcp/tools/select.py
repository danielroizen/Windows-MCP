"""SelectOption and MultiSelectOption tools — native combo box / <select> automation."""

import time
from typing import Any

from fastmcp import Context
from mcp.types import ToolAnnotations
from windows_mcp import uia
from windows_mcp.desktop.control import get_controller
from windows_mcp.desktop.utils import as_bool as _as_bool
from windows_mcp.infrastructure import with_analytics
from windows_mcp.tools.input import _as_loc, _as_point, _resolve_label


def _match_option(items: list[Any], text: str) -> Any | None:
    """Return the best matching UIA option item for *text*.

    Priority:
    1. Exact stripped string match (e.g. "2" matches " 2 ", never "20")
    2. Case-insensitive exact stripped match
    3. Case-insensitive prefix match (e.g. "bra" matches "Brazil")
    4. Case-insensitive substring match
    """
    target = text.strip()
    folded = target.casefold()
    best_rank = 4
    best_item = None

    for item in items:
        name = (getattr(item, "Name", None) or "").strip()
        if not name:
            continue
        name_folded = name.casefold()
        if name == target:
            return item
        if name_folded == folded and best_rank > 1:
            best_rank = 1
            best_item = item
        elif name_folded.startswith(folded) and best_rank > 2:
            best_rank = 2
            best_item = item
        elif folded in name_folded and best_rank > 3:
            best_rank = 3
            best_item = item

    return best_item


def _collect_option_items(control: Any) -> list[Any]:
    """Collect candidate option items from an expanded combo box or focused popup."""
    items: list[Any] = []
    try:
        children = control.GetChildren() or []
    except Exception:
        children = []

    for child in children:
        items.append(child)
        # Some native/XAML combo boxes wrap items inside a ListControl child.
        if getattr(child, "ControlTypeName", "") in {"ListControl", "MenuControl", "PaneControl"}:
            try:
                items.extend(child.GetChildren() or [])
            except Exception:
                pass

    if items:
        return items

    # Win32 ComboLBox / WinUI 3 popups may open outside the control's direct children.
    try:
        focused = uia.GetFocusedControl()
        if focused is not None:
            parent = focused.GetParentControl()
            if parent is not None:
                return parent.GetChildren() or []
    except Exception:
        pass
    return items


def _try_uia_select(
    desktop: Any,
    point: list[int],
    text: str,
    *,
    delay: float = 0.05,
) -> tuple[bool, str | None]:
    """Attempt exact/prefix selection via Windows UI Automation.

    Returns ``(True, matched_name)`` on success, or ``(False, None)`` when the
    control does not expose selectable UIA items (triggering keyboard fallback).
    """
    owner = get_controller()
    owner.checkpoint_current()

    try:
        control = uia.ControlFromPoint(point[0], point[1])
    except Exception:
        return False, None

    if control is None:
        return False, None

    expand_pattern = None
    try:
        expand_pattern = control.GetExpandCollapsePattern()
    except Exception:
        expand_pattern = None

    expanded_here = False
    try:
        if expand_pattern is not None:
            if (
                getattr(expand_pattern, "ExpandCollapseState", None)
                != uia.ExpandCollapseState.Expanded
            ):
                expand_pattern.Expand()
                expanded_here = True
        else:
            desktop.click(point, "left", 1)
            expanded_here = True
    except Exception:
        return False, None

    if delay > 0:
        time.sleep(delay)

    items = _collect_option_items(control)
    match = _match_option(items, text)
    if match is None:
        if expanded_here and expand_pattern is not None:
            try:
                expand_pattern.Collapse()
            except Exception:
                pass
        return False, None

    matched_name = (getattr(match, "Name", None) or "").strip() or text
    selected = False

    for pattern_getter, action in (
        ("GetSelectionItemPattern", "Select"),
        ("GetInvokePattern", "Invoke"),
    ):
        try:
            getter = getattr(match, pattern_getter, None)
            if getter is not None:
                pattern = getter()
                if pattern is not None:
                    getattr(pattern, action)()
                    selected = True
                    break
        except Exception:
            continue

    if not selected:
        try:
            rect = getattr(match, "BoundingRectangle", None)
            if rect is not None and rect.width() > 0 and rect.height() > 0:
                cx = int((rect.left + rect.right) / 2)
                cy = int((rect.top + rect.bottom) / 2)
                desktop.click([cx, cy], "left", 1)
                selected = True
        except Exception:
            selected = False

    if selected and expand_pattern is not None:
        try:
            if (
                getattr(expand_pattern, "ExpandCollapseState", None)
                == uia.ExpandCollapseState.Expanded
            ):
                expand_pattern.Collapse()
        except Exception:
            pass

    if selected:
        owner.record_step_current()
        return True, matched_name
    return False, None


def _keyboard_select(
    desktop: Any,
    point: list[int],
    text: str,
    *,
    press_enter: bool = True,
    delay: float = 0.05,
) -> None:
    """Fallback selection by clicking *point* and sending prefix keys via Shortcut."""
    desktop.click(point, "left", 1)
    if delay > 0:
        time.sleep(delay)
    for ch in text:
        key = "space" if ch == " " else ch.lower()
        desktop.shortcut(key)
    if press_enter:
        desktop.shortcut("enter")


def _select_option_at(
    desktop: Any,
    point: list[int],
    text: str,
    *,
    press_enter: bool = True,
    delay: float = 0.05,
) -> str:
    """Select *text* in a combo box / <select> at *point*, preferring UIA exact match."""
    if not isinstance(text, str) or not text:
        raise ValueError("text must be a non-empty string")

    ok, matched_name = _try_uia_select(desktop, point, text, delay=delay)
    if ok and matched_name is not None:
        return matched_name

    _keyboard_select(desktop, point, text, press_enter=press_enter, delay=delay)
    return text


def register(mcp, *, get_desktop, get_analytics):
    @mcp.tool(
        name="SelectOption",
        description=(
            "Selects an option in a native combo box or HTML <select> dropdown by exact/prefix "
            "UIA match (falling back to keyboard type-ahead via Shortcut when UIA items are "
            "unavailable). Avoids type-ahead ambiguity (e.g. '2' matching '20') and works "
            "without Scroll. Provide either loc=[x, y] or label."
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
        chosen = _select_option_at(
            desktop,
            point,
            text,
            press_enter=press_enter_bool,
            delay=delay,
        )
        return f"Selected option '{chosen}' at ({point[0]},{point[1]})."

    @mcp.tool(
        name="MultiSelectOption",
        description=(
            "Selects options across multiple combo boxes / <select> dropdowns sequentially "
            "in a single call. Pass locs=[[x, y, text], ...] or labels=[[label, text], ...]."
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
                raise ValueError(
                    f"Each locs item must be [x, y, text]. Invalid at index {idx}: {item}"
                )
            point = _as_point(item[:2], f"locs[{idx}]")
            if not isinstance(item[2], str) or not item[2]:
                raise ValueError(f"locs[{idx}][2] must be a non-empty string")
            resolved_items.append((point, item[2]))

        if labels is not None:
            if desktop.desktop_state is None:
                raise ValueError("Desktop state is empty. Please call Snapshot first.")
            for idx, item in enumerate(labels):
                if not isinstance(item, list) or len(item) != 2:
                    raise ValueError(
                        f"Each labels item must be [label, text]. Invalid at index {idx}: {item}"
                    )
                if not isinstance(item[1], str) or not item[1]:
                    raise ValueError(f"labels[{idx}][1] must be a non-empty string")
                point = _resolve_label(desktop, int(item[0]))
                resolved_items.append((point, item[1]))

        press_enter_bool = _as_bool(press_enter, "press_enter")
        results: list[tuple[list[int], str]] = []
        for point, text in resolved_items:
            chosen = _select_option_at(
                desktop,
                point,
                text,
                press_enter=press_enter_bool,
                delay=delay,
            )
            results.append((point, chosen))

        summary = ", ".join([f"({p[0]},{p[1]})='{c}'" for p, c in results])
        return f"Multi-selected options: {summary}."
