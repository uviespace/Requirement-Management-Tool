"""
Tests for ExcelProcessor._display_column_mapping_menu.

Mocks debug_input to simulate user interaction without terminal I/O.
"""

from unittest.mock import patch
import pytest

from processors.excel_processor import ExcelProcessor
from utils.constants import COLUMNS


@pytest.fixture
def processor():
    """ExcelProcessor with no cache."""
    return ExcelProcessor(cache=None)


class TestDisplayColumnMappingMenu:
    """Tests for _display_column_mapping_menu."""

    @patch("processors.excel_processor.debug_input")
    def test_skip_column(self, mock_input, processor):
        """User types 'skip' — should return (None, True)."""
        mock_input.return_value = "skip"
        target, skip = processor._display_column_mapping_menu("unknown_col", {})
        assert target is None
        assert skip is True

    @patch("processors.excel_processor.debug_input")
    def test_select_by_number(self, mock_input, processor):
        """User enters a valid column number (1 = first column)."""
        mock_input.return_value = "1"
        target, skip = processor._display_column_mapping_menu("src_col", {})
        assert target == COLUMNS[0]
        assert skip is False

    @patch("processors.excel_processor.debug_input")
    def test_select_by_name(self, mock_input, processor):
        """User enters exact column name."""
        mock_input.return_value = "Definition"
        target, skip = processor._display_column_mapping_menu("desc", {})
        assert target == "Definition"
        assert skip is False

    @patch("processors.excel_processor.debug_input")
    def test_overwrite_confirmed(self, mock_input, processor):
        """Column already mapped, user confirms overwrite with 'y'."""
        mock_input.side_effect = ["1", "y"]
        already_mapped = {COLUMNS[0]: "other_col"}
        target, skip = processor._display_column_mapping_menu("new_col", already_mapped)
        assert target == COLUMNS[0]
        assert skip is False

    @patch("processors.excel_processor.debug_input")
    def test_overwrite_declined_then_skip(self, mock_input, processor):
        """Column already mapped, user declines overwrite, then skips."""
        mock_input.side_effect = ["1", "n", "skip"]
        already_mapped = {COLUMNS[0]: "other_col"}
        target, skip = processor._display_column_mapping_menu("new_col", already_mapped)
        assert target is None
        assert skip is True

    @patch("processors.excel_processor.debug_input")
    def test_invalid_number_then_valid(self, mock_input, processor):
        """User enters out-of-range number, then a valid one."""
        mock_input.side_effect = ["999", "2"]
        target, skip = processor._display_column_mapping_menu("col", {})
        assert target == COLUMNS[1]
        assert skip is False

    @patch("processors.excel_processor.debug_input")
    def test_invalid_name_then_valid(self, mock_input, processor):
        """User enters unrecognized column name, then a valid one."""
        mock_input.side_effect = ["NotAColumn", "Type"]
        target, skip = processor._display_column_mapping_menu("col", {})
        assert target == "Type"
        assert skip is False

    @patch("processors.excel_processor.debug_input")
    def test_empty_input_retries(self, mock_input, processor):
        """Empty input should retry until valid choice."""
        mock_input.side_effect = ["", "", "3"]
        target, skip = processor._display_column_mapping_menu("col", {})
        assert target == COLUMNS[2]
        assert skip is False

    @patch("processors.excel_processor.debug_input")
    def test_last_column_by_number(self, mock_input, processor):
        """User selects the last column by number."""
        mock_input.return_value = str(len(COLUMNS))
        target, skip = processor._display_column_mapping_menu("col", {})
        assert target == COLUMNS[-1]
        assert skip is False

    @patch("processors.excel_processor.debug_input")
    def test_keyboard_interrupt_aborts(self, mock_input, processor):
        """Ctrl+C (or EOF, which debug_input turns into Ctrl+C) aborts instead
        of being taken as a 'skip' decision."""
        mock_input.side_effect = KeyboardInterrupt
        with pytest.raises(KeyboardInterrupt):
            processor._display_column_mapping_menu("col", {})
