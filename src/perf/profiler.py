"""Performance profiler using cProfile for function-level profiling."""

import cProfile
import pstats
from io import StringIO
from typing import Any, Callable, Dict, Optional
import time


class Profiler:
    """Profiler for analyzing function performance using cProfile."""
    
    def __init__(self) -> None:
        """Initialize a new profiler."""
        self.profiler = cProfile.Profile()
        self.stats: Optional[pstats.Stats] = None
        self.start_time: Optional[float] = None
        self.end_time: Optional[float] = None
        
    def profile_function(self, func: Callable, *args, **kwargs) -> Dict[str, Any]:
        """
        Profile a function execution.
        
        Args:
            func: Function to profile
            *args: Positional arguments for the function
            **kwargs: Keyword arguments for the function
            
        Returns:
            Dictionary with profiling results
        """
        self.profiler.enable()
        self.start_time = time.perf_counter()
        
        try:
            result = func(*args, **kwargs)
        finally:
            self.end_time = time.perf_counter()
            self.profiler.disable()
            
        # Capture stats
        stream = StringIO()
        self.stats = pstats.Stats(self.profiler, stream=stream).sort_stats('cumulative')
        self.stats.print_stats()
        
        stats_output = stream.getvalue()
        execution_time = self.end_time - self.start_time
        
        return {
            'result': result,
            'execution_time': execution_time,
            'stats_output': stats_output,
            'stats': self._parse_stats(stats_output),
        }
        
    def get_stats(self) -> Dict[str, Any]:
        """
        Get the current profiling statistics.
        
        Returns:
            Dictionary with profiling statistics
        """
        if self.stats is None:
            return {}
            
        stream = StringIO()
        self.stats.stream = stream
        self.stats.print_stats()
        stats_output = stream.getvalue()
        
        return {
            'stats_output': stats_output,
            'parsed_stats': self._parse_stats(stats_output),
        }
        
    def reset(self) -> None:
        """Reset the profiler state."""
        self.profiler = cProfile.Profile()
        self.stats = None
        self.start_time = None
        self.end_time = None
        
    def compare_profiles(self, baseline: Dict[str, Any], current: Dict[str, Any]) -> Dict[str, Any]:
        """
        Compare two profile results.
        
        Args:
            baseline: Baseline profiling results
            current: Current profiling results
            
        Returns:
            Dictionary with comparison results
        """
        baseline_time = baseline.get('execution_time', 0)
        current_time = current.get('execution_time', 0)
        
        if baseline_time == 0:
            time_change_pct = 0
        else:
            time_change_pct = ((current_time - baseline_time) / baseline_time) * 100
            
        return {
            'baseline_time': baseline_time,
            'current_time': current_time,
            'time_change': current_time - baseline_time,
            'time_change_pct': time_change_pct,
            'is_faster': current_time < baseline_time,
            'comparison': {
                'baseline_stats': baseline.get('stats', {}),
                'current_stats': current.get('stats', {}),
            }
        }
        
    def _parse_stats(self, stats_output: str) -> Dict[str, Any]:
        """
        Parse cProfile stats output into structured data.
        
        Args:
            stats_output: Raw stats output from cProfile
            
        Returns:
            Parsed statistics dictionary
        """
        lines = stats_output.strip().split('\n')
        parsed = {
            'total_calls': 0,
            'primitive_calls': 0,
            'total_time': 0.0,
            'functions': [],
        }
        
        for line in lines:
            if line.startswith('   ncalls'):
                continue
                
            if line.startswith('          '):
                parts = line.strip().split()
                if len(parts) >= 6:
                    try:
                        ncalls = parts[0]
                        if '/' in ncalls:
                            total_calls, primitive_calls = ncalls.split('/')
                            total_calls = int(total_calls)
                            primitive_calls = int(primitive_calls)
                        else:
                            total_calls = int(ncalls)
                            primitive_calls = total_calls
                            
                        tottime = float(parts[1])
                        percall = float(parts[2])
                        cumtime = float(parts[3])
                        percall_cum = float(parts[4])
                        filename_line_func = ' '.join(parts[5:])
                        
                        parsed['functions'].append({
                            'ncalls': total_calls,
                            'primitive_calls': primitive_calls,
                            'tottime': tottime,
                            'percall': percall,
                            'cumtime': cumtime,
                            'percall_cum': percall_cum,
                            'function': filename_line_func,
                        })
                        
                        parsed['total_calls'] += total_calls
                        parsed['primitive_calls'] += primitive_calls
                        parsed['total_time'] += cumtime
                    except (ValueError, IndexError):
                        continue
                        
        return parsed
