"""Tests for SelectOption and MultiSelectOption tools."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastmcp import FastMCP
from windows_mcp.tools.select import _match_option, _select_option_at, register


def test_match_option_prefers_exact_stripped_over_prefix():
    items = [
        SimpleNamespace(Name=" 20 "),
        SimpleNamespace(Name=" 2 "),
        SimpleNamespace(Name=" 21 "),
    ]
    matched = _match_option(items, "2")
    assert matched is not None
    assert matched.Name.strip() == "2"


def test_match_option_prefix_and_case_insensitive():
    items = [
        SimpleNamespace(Name="Select"),
        SimpleNamespace(Name="Botswana"),
        SimpleNamespace(Name=" Brazil "),
        SimpleNamespace(Name="British Virgin Islands"),
    ]
    matched = _match_option(items, "bra")
    assert matched is not None
    assert matched.Name.strip() == "Brazil"


def test_select_option_uses_uia_selection_and_controller_guard():
    desktop = MagicMock()
    owner = MagicMock()
    sel_pattern = MagicMock()
    item_2 = SimpleNamespace(Name=" 2 ", GetSelectionItemPattern=lambda: sel_pattern)
    item_20 = SimpleNamespace(Name=" 20 ", GetSelectionItemPattern=MagicMock())
    expand_pattern = MagicMock(ExpandCollapseState=0)
    control = SimpleNamespace(
        GetExpandCollapsePattern=lambda: expand_pattern,
        GetChildren=lambda: [item_20, item_2],
    )

    with (
        patch("windows_mcp.tools.select.get_controller", return_value=owner),
        patch("windows_mcp.tools.select.uia.ControlFromPoint", return_value=control),
    ):
        chosen = _select_option_at(desktop, [876, 724], "2", delay=0)

    assert chosen == "2"
    owner.checkpoint_current.assert_called_once()
    owner.record_step_current.assert_called_once()
    expand_pattern.Expand.assert_called_once()
    sel_pattern.Select.assert_called_once()
    desktop.shortcut.assert_not_called()


def test_select_option_falls_back_to_keyboard_when_no_uia_items():
    desktop = MagicMock()
    owner = MagicMock()
    with (
        patch("windows_mcp.tools.select.get_controller", return_value=owner),
        patch("windows_mcp.tools.select.uia.ControlFromPoint", return_value=None),
    ):
        chosen = _select_option_at(desktop, [1038, 515], "bra", press_enter=True, delay=0)

    assert chosen == "bra"
    desktop.click.assert_called_once_with([1038, 515], "left", 1)
    assert [c.args[0] for c in desktop.shortcut.call_args_list] == ["b", "r", "a", "enter"]


def test_select_option_rejects_empty_text():
    with pytest.raises(ValueError, match="non-empty string"):
        _select_option_at(MagicMock(), [100, 100], "")


@pytest.mark.asyncio
async def test_tools_register_on_fastmcp():
    mcp = FastMCP("test")
    register(mcp, get_desktop=MagicMock, get_analytics=lambda: None)
    names = {t.name for t in await mcp.list_tools()}
    assert {"SelectOption", "MultiSelectOption"} <= names
