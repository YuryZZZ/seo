"""Benchmarking utilities for performance testing."""

import time
import statistics
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional
import json


@dataclass
class BenchmarkResult:
    """Result of a benchmark run."""
    name: str
    iterations: int
    total_time: float
    avg_time: float
    min_time: float
    max_time: float
    std_dev: float = 0.0
    median_time: float = 0.0
    throughput: float = 0.0  # operations per second
    
    
class Benchmark:
    """Benchmark runner for performance testing."""
    
    def __init__(self, iterations: int = 100, warmup_iterations: int = 10) -> None:
        """
        Initialize benchmark runner.
        
        Args:
            iterations: Number of iterations to run for benchmarking
            warmup_iterations: Number of warmup iterations to run before benchmarking
        """
        self.iterations = iterations
        self.warmup_iterations = warmup_iterations
        self.results: List[BenchmarkResult] = []
        
    def run_benchmark(self, name: str, func: Callable, *args, **kwargs) -> BenchmarkResult:
        """
        Run a benchmark for a function.
        
        Args:
            name: Name of the benchmark
            func: Function to benchmark
            *args: Positional arguments for the function
            **kwargs: Keyword arguments for the function
            
        Returns:
            BenchmarkResult with timing statistics
        """
        # Warmup runs
        for _ in range(self.warmup_iterations):
            func(*args, **kwargs)
            
        # Benchmark runs
        times: List[float] = []
        
        for _ in range(self.iterations):
            start_time = time.perf_counter()
            func(*args, **kwargs)
            end_time = time.perf_counter()
            times.append(end_time - start_time)
            
        # Calculate statistics
        total_time = sum(times)
        avg_time = total_time / len(times)
        min_time = min(times)
        max_time = max(times)
        std_dev = statistics.stdev(times) if len(times) > 1 else 0.0
        median_time = statistics.median(times) if len(times) > 1 else avg_time
        throughput = self.iterations / total_time if total_time > 0 else 0.0
        
        result = BenchmarkResult(
            name=name,
            iterations=self.iterations,
            total_time=total_time,
            avg_time=avg_time,
            min_time=min_time,
            max_time=max_time,
            std_dev=std_dev,
            median_time=median_time,
            throughput=throughput,
        )
        
        self.results.append(result)
        return result
        
    def compare_results(self, results: List[BenchmarkResult]) -> Dict[str, Any]:
        """
        Compare multiple benchmark results.
        
        Args:
            results: List of BenchmarkResult objects
            
        Returns:
            Dictionary with comparison analysis
        """
        if not results:
            return {}
            
        # Find fastest and slowest
        fastest = min(results, key=lambda r: r.avg_time)
        slowest = max(results, key=lambda r: r.avg_time)
        
        # Calculate relative performance
        comparisons = []
        for i, result in enumerate(results):
            if result == fastest:
                continue
                
            speedup = fastest.avg_time / result.avg_time if result.avg_time > 0 else 0
            slowdown = result.avg_time / fastest.avg_time if fastest.avg_time > 0 else 0
            
            comparisons.append({
                'name': result.name,
                'vs_fastest': {
                    'speedup_factor': speedup,
                    'slowdown_factor': slowdown,
                    'percent_slower': ((result.avg_time - fastest.avg_time) / fastest.avg_time) * 100 if fastest.avg_time > 0 else 0,
                }
            })
            
        return {
            'fastest': {
                'name': fastest.name,
                'avg_time': fastest.avg_time,
                'throughput': fastest.throughput,
            },
            'slowest': {
                'name': slowest.name,
                'avg_time': slowest.avg_time,
                'throughput': slowest.throughput,
            },
            'comparisons': comparisons,
            'summary': {
                'total_benchmarks': len(results),
                'time_range': slowest.avg_time - fastest.avg_time,
                'time_range_pct': ((slowest.avg_time - fastest.avg_time) / fastest.avg_time) * 100 if fastest.avg_time > 0 else 0,
            }
        }
        
    def generate_report(self, results: List[BenchmarkResult]) -> str:
        """
        Generate a human-readable benchmark report.
        
        Args:
            results: List of BenchmarkResult objects
            
        Returns:
            Formatted report string
        """
        if not results:
            return "No benchmark results available."
            
        comparison = self.compare_results(results)
        
        report_lines = [
            "=" * 60,
            "BENCHMARK REPORT",
            "=" * 60,
            f"Total benchmarks: {len(results)}",
            "",
        ]
        
        # Individual results
        report_lines.append("INDIVIDUAL RESULTS:")
        report_lines.append("-" * 40)
        
        for result in sorted(results, key=lambda r: r.avg_time):
            report_lines.append(f"  {result.name}:")
            report_lines.append(f"    Iterations: {result.iterations}")
            report_lines.append(f"    Avg time:   {result.avg_time:.6f}s")
            report_lines.append(f"    Min time:   {result.min_time:.6f}s")
            report_lines.append(f"    Max time:   {result.max_time:.6f}s")
            report_lines.append(f"    Std dev:    {result.std_dev:.6f}s")
            report_lines.append(f"    Throughput: {result.throughput:.2f} ops/s")
            report_lines.append("")
            
        # Comparison
        if comparison:
            report_lines.append("COMPARISON:")
            report_lines.append("-" * 40)
            report_lines.append(f"Fastest: {comparison['fastest']['name']} ({comparison['fastest']['avg_time']:.6f}s)")
            report_lines.append(f"Slowest: {comparison['slowest']['name']} ({comparison['slowest']['avg_time']:.6f}s)")
            report_lines.append(f"Range: {comparison['summary']['time_range']:.6f}s ({comparison['summary']['time_range_pct']:.1f}%)")
            report_lines.append("")
            
            if comparison['comparisons']:
                report_lines.append("RELATIVE PERFORMANCE (vs fastest):")
                for comp in comparison['comparisons']:
                    vs = comp['vs_fastest']
                    report_lines.append(f"  {comp['name']}: {vs['percent_slower']:.1f}% slower (speedup factor: {vs['speedup_factor']:.2f}x)")
                    
        report_lines.append("=" * 60)
        
        return '\n'.join(report_lines)
