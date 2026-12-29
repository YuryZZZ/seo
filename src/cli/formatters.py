"""Output formatters for CLI results."""
import json
import csv
from typing import Dict, List, Any, Optional
from io import StringIO


class OutputFormatter:
    """Format data for CLI output."""
    
    def format_json(self, data: Dict[str, Any]) -> str:
        """Format data as JSON string."""
        return json.dumps(data, indent=2, ensure_ascii=False)
    
    def format_table(self, data: List[Dict[str, Any]], columns: Optional[List[str]] = None) -> str:
        """Format data as a table string.
        
        Args:
            data: List of dictionaries to display
            columns: Optional list of column names to include
            
        Returns:
            Formatted table as string
        """
        if not data:
            return "No data to display"
        
        # Determine columns if not provided
        if columns is None:
            columns = list(data[0].keys())
        
        # Calculate column widths
        col_widths = {}
        for col in columns:
            max_len = len(str(col))
            for row in data:
                if col in row:
                    cell_len = len(str(row[col]))
                    if cell_len > max_len:
                        max_len = cell_len
            col_widths[col] = max_len + 2  # Add padding
        
        # Build header
        header = "| "
        for col in columns:
            header += str(col).ljust(col_widths[col]) + " | "
        header = header.rstrip()
        
        # Build separator
        separator = "+-"
        for col in columns:
            separator += "-" * col_widths[col] + "-+-"
        separator = separator.rstrip("+-") + "+"
        
        # Build rows
        rows = []
        for row in data:
            row_str = "| "
            for col in columns:
                value = row.get(col, "")
                row_str += str(value).ljust(col_widths[col]) + " | "
            rows.append(row_str.rstrip())
        
        # Combine everything
        return f"{separator}\n{header}\n{separator}\n" + "\n".join(rows) + f"\n{separator}"
    
    def format_csv(self, data: List[Dict[str, Any]]) -> str:
        """Format data as CSV string."""
        if not data:
            return ""
        
        output = StringIO()
        fieldnames = list(data[0].keys())
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        
        writer.writeheader()
        for row in data:
            writer.writerow(row)
        
        return output.getvalue()
    
    def format_rich_table(self, data: List[Dict[str, Any]], columns: Optional[List[str]] = None) -> Optional[str]:
        """Format data as a rich table (if rich library is available).
        
        Returns:
            Formatted table string or None if rich is not available
        """
        try:
            from rich.console import Console
            from rich.table import Table
            
            console = Console()
            table = Table(show_header=True, header_style="bold magenta")
            
            if columns is None and data:
                columns = list(data[0].keys())
            
            if columns:
                for col in columns:
                    table.add_column(str(col))
                
                for row in data:
                    table.add_row(*[str(row.get(col, "")) for col in columns])
                
                # Capture output
                with StringIO() as output:
                    console.print(table, file=output)
                    return output.getvalue()
        except ImportError:
            pass
        
        return None
