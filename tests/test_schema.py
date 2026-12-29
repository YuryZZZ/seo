"""Tests for Schema module."""
import pytest
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from schema import (
    CoreColumns, ExtendedColumns, ColumnGroups, 
    get_core_columns, get_extended_columns, validate_column
)


class TestCoreColumns:
    """Tests for CoreColumns."""
    
    def test_core_columns_exist(self):
        """Test that core columns are defined."""
        assert CoreColumns is not None
    
    def test_get_core_columns(self):
        """Test getting core columns list."""
        cols = get_core_columns()
        assert isinstance(cols, list)
        assert len(cols) >= 10  # At least 10 core columns
        assert 'post_id' in cols
        assert 'post_title' in cols
    
    def test_core_column_types(self):
        """Test that core columns have correct types."""
        cols = get_core_columns()
        for col in cols:
            assert isinstance(col, str)


class TestExtendedColumns:
    """Tests for ExtendedColumns."""
    
    def test_extended_columns_exist(self):
        """Test that extended columns are defined."""
        assert ExtendedColumns is not None
    
    def test_get_extended_columns(self):
        """Test getting extended columns list."""
        cols = get_extended_columns()
        assert isinstance(cols, dict) or isinstance(cols, list)
    
    def test_extended_columns_count(self):
        """Test that we have enough extended columns."""
        cols = get_extended_columns()
        if isinstance(cols, dict):
            total = sum(len(v) for v in cols.values())
            assert total >= 50  # At least 50 extended columns


class TestColumnGroups:
    """Tests for ColumnGroups."""
    
    def test_column_groups_defined(self):
        """Test that column groups exist."""
        assert ColumnGroups is not None


class TestValidateColumn:
    """Tests for validate_column function."""
    
    def test_validate_core_column(self):
        """Test validating a core column."""
        result = validate_column('post_id')
        assert result is True or result == 'core'
    
    def test_validate_invalid_column(self):
        """Test validating an invalid column."""
        result = validate_column('nonexistent_column_xyz')
        assert result is False or result is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])