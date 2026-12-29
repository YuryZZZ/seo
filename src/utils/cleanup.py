"""Code Cleanup Utilities for SEO/GEO Framework.

Provides tools for cleaning and optimizing Python code including
unused import removal, dead code detection, and formatting.
"""

import ast
import re
from typing import List, Tuple, Set


class UnusedImportVisitor(ast.NodeVisitor):
    """AST visitor to find unused imports in Python code."""
    
    def __init__(self) -> None:
        self.imports: Dict[str, Tuple[str, int]] = {}  # name -> (module, line)
        self.used_names: Set[str] = set()
        self.from_imports: Dict[str, Tuple[str, str, int]] = {}  # alias -> (module, name, line)
    
    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            name = alias.asname if alias.asname else alias.name
            self.imports[name] = (alias.name, node.lineno)
        self.generic_visit(node)
    
    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module or ''
        for alias in node.names:
            name = alias.asname if alias.asname else alias.name
            self.from_imports[name] = (module, alias.name, node.lineno)
        self.generic_visit(node)
    
    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self.used_names.add(node.id)
        self.generic_visit(node)
    
    def get_unused(self) -> List[Tuple[str, int]]:
        """Return list of (import_name, line_number) for unused imports."""
        unused = []
        for name, (module, line) in self.imports.items():
            if name not in self.used_names:
                unused.append((name, line))
        for name, (module, orig, line) in self.from_imports.items():
            if name not in self.used_names:
                unused.append((name, line))
        return unused


class VariableVisitor(ast.NodeVisitor):
    """AST visitor to find unused variables."""
    
    def __init__(self) -> None:
        self.assigned: Dict[str, int] = {}
        self.used: Set[str] = set()
    
    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Store):
            self.assigned[node.id] = node.lineno
        elif isinstance(node.ctx, ast.Load):
            self.used.add(node.id)
        self.generic_visit(node)
    
    def get_unused(self) -> List[str]:
        """Return list of unused variable names."""
        return [name for name in self.assigned if name not in self.used and not name.startswith('_')]


class CodeCleaner:
    """Cleans and optimizes Python code."""
    
    def __init__(self) -> None:
        """Initialize the code cleaner."""
        self._autopep8_available = False
        self._black_available = False
        try:
            import autopep8
            self._autopep8_available = True
        except ImportError:
            pass
        try:
            import black
            self._black_available = True
        except ImportError:
            pass
    
    def remove_unused_imports(self, code: str) -> str:
        """Remove unused imports from Python code.
        
        Args:
            code: Python source code
            
        Returns:
            Code with unused imports removed
        """
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return code
        
        visitor = UnusedImportVisitor()
        visitor.visit(tree)
        unused_lines = {line for _, line in visitor.get_unused()}
        
        if not unused_lines:
            return code
        
        lines = code.split('\n')
        cleaned_lines = []
        for i, line in enumerate(lines, 1):
            if i not in unused_lines:
                cleaned_lines.append(line)
        
        return '\n'.join(cleaned_lines)
    
    def format_code(self, code: str, style: str = "pep8") -> str:
        """Format code according to specified style.
        
        Args:
            code: Python source code
            style: Format style ("pep8", "black", or "compact")
            
        Returns:
            Formatted code
        """
        if style == "pep8" and self._autopep8_available:
            try:
                import autopep8
                return autopep8.fix_code(code, options={'max_line_length': 100})
            except Exception:
                pass
        elif style == "black" and self._black_available:
            try:
                import black
                return black.format_str(code, mode=black.Mode())
            except Exception:
                pass
        
        # Basic formatting if tools not available
        lines = code.split('\n')
        formatted = []
        prev_empty = False
        for line in lines:
            stripped = line.rstrip()
            if stripped == '':
                if not prev_empty:
                    formatted.append('')
                prev_empty = True
            else:
                formatted.append(stripped)
                prev_empty = False
        
        return '\n'.join(formatted)
    
    def remove_dead_code(self, code: str) -> str:
        """Remove obvious dead code (after return, break, continue).
        
        Args:
            code: Python source code
            
        Returns:
            Code with dead code removed
        """
        lines = code.split('\n')
        result = []
        skip_block = False
        base_indent = None
        
        for line in lines:
            stripped = line.strip()
            indent = len(line) - len(line.lstrip())
            
            if skip_block:
                if base_indent is not None and indent > base_indent:
                    continue
                else:
                    skip_block = False
                    base_indent = None
            
            if stripped.startswith(('return ', 'return\n', 'break', 'continue', 'raise ')):
                if stripped.endswith(':'):
                    continue
                skip_block = True
                base_indent = indent
            
            result.append(line)
        
        return '\n'.join(result)
    
    def find_unused_variables(self, code: str) -> List[str]:
        """Find variables that are assigned but never used.
        
        Args:
            code: Python source code
            
        Returns:
            List of unused variable names
        """
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return []
        
        visitor = VariableVisitor()
        visitor.visit(tree)
        return visitor.get_unused()
    
    def clean_all(self, code: str) -> Tuple[str, List[str]]:
        """Apply all cleanup operations.
        
        Args:
            code: Python source code
            
        Returns:
            Tuple of (cleaned_code, list of issues found)
        """
        issues = []
        
        unused_vars = self.find_unused_variables(code)
        if unused_vars:
            issues.append(f"Unused variables: {', '.join(unused_vars)}")
        
        code = self.remove_unused_imports(code)
        code = self.remove_dead_code(code)
        code = self.format_code(code)
        
        return code, issues
