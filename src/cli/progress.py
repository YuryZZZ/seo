"""
Progress bar implementation using Rich library.
"""
from typing import Optional
from rich.progress import Progress, TaskID, TextColumn, BarColumn, TaskProgressColumn, TimeRemainingColumn


class ProgressBar:
    """Rich-based progress bar with update and description capabilities."""
    
    def __init__(self, total: int, description: str = ""):
        """
        Initialize progress bar.
        
        Args:
            total: Total number of steps
            description: Initial description text
        """
        self.total = total
        self.description = description
        self._progress: Optional[Progress] = None
        self._task_id: Optional[TaskID] = None
        self._current = 0
        
    def __enter__(self):
        """Context manager entry."""
        self._progress = Progress(
            TextColumn("[progress.description]{task.description}"),
            BarColumn(complete_style="green", finished_style="green"),
            TaskProgressColumn(),
            TimeRemainingColumn(),
        )
        self._progress.start()
        self._task_id = self._progress.add_task(self.description, total=self.total)
        return self
        
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()
        
    def update(self, n: int = 1) -> None:
        """
        Update progress by n steps.
        
        Args:
            n: Number of steps to advance (default 1)
        """
        if self._progress and self._task_id is not None:
            self._progress.update(self._task_id, advance=n)
            self._current += n
            
    def set_description(self, desc: str) -> None:
        """
        Update the progress bar description.
        
        Args:
            desc: New description text
        """
        self.description = desc
        if self._progress and self._task_id is not None:
            self._progress.update(self._task_id, description=desc)
            
    def close(self) -> None:
        """Close and cleanup progress bar."""
        if self._progress:
            self._progress.stop()
            self._progress = None
            self._task_id = None
