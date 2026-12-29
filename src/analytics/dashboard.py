"""Analytics Dashboard for SEO/GEO Framework.

Provides dashboard functionality with metric cards, HTML export, and JSON serialization.
"""

from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Any, Union
import json
from datetime import datetime
from pathlib import Path

try:
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    MATPLOTLIB_AVAILABLE = True
except ImportError:
    MATPLOTLIB_AVAILABLE = False


@dataclass
class MetricCard:
    """Represents a single metric card on the dashboard.
    
    Attributes:
        title: Display title for the metric
        value: Current value (can be numeric or string)
        change: Percentage change from previous period (optional)
        trend: Trend direction ('up', 'down', 'stable', 'neutral')
        timestamp: When the metric was recorded
        metadata: Additional contextual data
    """
    title: str
    value: Union[int, float, str]
    change: Optional[float] = None
    trend: str = "neutral"
    timestamp: Optional[datetime] = None
    metadata: Optional[Dict[str, Any]] = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now()


@dataclass
class DashboardConfig:
    """Configuration for dashboard appearance and behavior.
    
    Attributes:
        title: Dashboard title
        theme: Color theme ('light', 'dark')
        max_cards: Maximum number of cards to display
        refresh_interval: Auto-refresh interval in seconds (0 = disabled)
    """
    title: str = "SEO Analytics Dashboard"
    theme: str = "light"
    max_cards: int = 100
    refresh_interval: int = 0


class Dashboard:
    """Main dashboard class for managing and displaying analytics metrics.
    
    Provides functionality to add metrics, generate visualizations,
    and export data in various formats.
    
    Example:
        >>> dashboard = Dashboard(config=DashboardConfig(title="My Dashboard"))
        >>> dashboard.add_metric(MetricCard(
        ...     title="Organic Traffic",
        ...     value=15000,
        ...     change=12.5,
        ...     trend="up"
        ... ))
        >>> dashboard.export_html("report.html")
    """
    
    def __init__(self, config: Optional[DashboardConfig] = None) -> None:
        """Initialize the dashboard with optional configuration.
        
        Args:
            config: Dashboard configuration options
        """
        self.config = config or DashboardConfig()
        self._metrics: List[MetricCard] = []
        self._created_at: datetime = datetime.now()
        self._charts: Dict[str, Any] = {}
    
    def add_metric(self, card: MetricCard) -> None:
        """Add a metric card to the dashboard.
        
        Args:
            card: MetricCard instance to add
            
        Raises:
            ValueError: If max_cards limit would be exceeded
        """
        if len(self._metrics) >= self.config.max_cards:
            raise ValueError(f"Cannot exceed max_cards limit ({self.config.max_cards})")
        self._metrics.append(card)
    
    def remove_metric(self, title: str) -> bool:
        """Remove a metric by title.
        
        Args:
            title: Title of the metric to remove
            
        Returns:
            True if removed, False if not found
        """
        for i, metric in enumerate(self._metrics):
            if metric.title == title:
                del self._metrics[i]
                return True
        return False
    
    def get_metrics(self) -> List[MetricCard]:
        """Get all metric cards.
        
        Returns:
            List of all MetricCard instances
        """
        return self._metrics.copy()
    
    def get_metric_by_title(self, title: str) -> Optional[MetricCard]:
        """Find a metric by its title.
        
        Args:
            title: Title to search for
            
        Returns:
            Matching MetricCard or None
        """
        for metric in self._metrics:
            if metric.title == title:
                return metric
        return None
    
    def clear_metrics(self) -> None:
        """Remove all metrics from the dashboard."""
        self._metrics.clear()
    
    def create_chart(self, chart_id: str, metric_titles: List[str], chart_type: str = "line") -> Optional[str]:
        """Create a chart from existing metrics (requires matplotlib).
        
        Args:
            chart_id: Unique identifier for the chart
            metric_titles: List of metric titles to include
            chart_type: Type of chart ('line', 'bar', 'pie')
            
        Returns:
            Path to saved chart image or None if matplotlib unavailable
        """
        if not MATPLOTLIB_AVAILABLE:
            return None
        
        values = []
        labels = []
        for title in metric_titles:
            metric = self.get_metric_by_title(title)
            if metric and isinstance(metric.value, (int, float)):
                values.append(float(metric.value))
                labels.append(title)
        
        if not values:
            return None
        
        fig, ax = plt.subplots(figsize=(10, 6))
        
        if chart_type == "bar":
            ax.bar(labels, values)
        elif chart_type == "pie":
            ax.pie(values, labels=labels, autopct='%1.1f%%')
        else:
            ax.plot(labels, values, marker='o')
        
        ax.set_title(f"{self.config.title} - {chart_id}")
        plt.xticks(rotation=45)
        plt.tight_layout()
        
        chart_path = f"{chart_id}.png"
        plt.savefig(chart_path)
        plt.close()
        
        self._charts[chart_id] = chart_path
        return chart_path
    
    def export_html(self, filepath: str) -> None:
        """Export dashboard as HTML file.
        
        Args:
            filepath: Path to save HTML file
        """
        theme_bg = "#1a1a1a" if self.config.theme == "dark" else "#ffffff"
        theme_fg = "#ffffff" if self.config.theme == "dark" else "#333333"
        card_bg = "#2d2d2d" if self.config.theme == "dark" else "#f5f5f5"
        
        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{self.config.title}</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: {theme_bg};
            color: {theme_fg};
            margin: 0;
            padding: 20px;
        }}
        .header {{
            border-bottom: 2px solid #4CAF50;
            padding-bottom: 10px;
            margin-bottom: 20px;
        }}
        .grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
            gap: 20px;
        }}
        .card {{
            background: {card_bg};
            border-radius: 8px;
            padding: 20px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.1);
        }}
        .card-title {{
            font-size: 14px;
            text-transform: uppercase;
            opacity: 0.7;
            margin-bottom: 8px;
        }}
        .card-value {{
            font-size: 32px;
            font-weight: bold;
            margin-bottom: 8px;
        }}
        .card-change {{
            font-size: 14px;
            display: flex;
            align-items: center;
            gap: 5px;
        }}
        .trend-up {{ color: #4CAF50; }}
        .trend-down {{ color: #f44336; }}
        .trend-stable {{ color: #FF9800; }}
        .trend-neutral {{ color: #9E9E9E; }}
        .footer {{
            margin-top: 30px;
            text-align: center;
            opacity: 0.6;
            font-size: 12px;
        }}
    </style>
</head>
<body>
    <div class="header">
        <h1>{self.config.title}</h1>
        <p>Generated: {self._created_at.strftime("%Y-%m-%d %H:%M:%S")}</p>
    </div>
    <div class="grid">
"""
        
        for metric in self._metrics:
            change_str = ""
            if metric.change is not None:
                sign = "+" if metric.change > 0 else ""
                change_str = f"{sign}{metric.change:.1f}%"
            
            trend_class = f"trend-{metric.trend}"
            value_display = metric.value if isinstance(metric.value, str) else f"{metric.value:,.0f}"
            
            html_content += f"""        <div class="card">
            <div class="card-title">{metric.title}</div>
            <div class="card-value">{value_display}</div>
            <div class="card-change {trend_class}">
                <span>{change_str}</span>
                <span>({metric.trend})</span>
            </div>
        </div>
"""
        
        html_content += """    </div>
    <div class="footer">
        <p>SEO/GEO Analytics Dashboard</p>
    </div>
</body>
</html>"""
        
        Path(filepath).write_text(html_content, encoding="utf-8")
    
    def to_json(self) -> Dict[str, Any]:
        """Convert dashboard to JSON-serializable dictionary.
        
        Returns:
            Dictionary containing all dashboard data
        """
        return {
            "config": {
                "title": self.config.title,
                "theme": self.config.theme,
                "max_cards": self.config.max_cards,
                "refresh_interval": self.config.refresh_interval
            },
            "metrics": [asdict(m) for m in self._metrics],
            "created_at": self._created_at.isoformat(),
            "metric_count": len(self._metrics)
        }
    
    def export_json(self, filepath: str) -> None:
        """Export dashboard data to JSON file.
        
        Args:
            filepath: Path to save JSON file
        """
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(self.to_json(), f, indent=2, default=str)
    
    def get_summary(self) -> Dict[str, Any]:
        """Get summary statistics of current metrics.
        
        Returns:
            Dictionary with summary statistics
        """
        numeric_values = [
            m.value for m in self._metrics 
            if isinstance(m.value, (int, float))
        ]
        
        if not numeric_values:
            return {"count": 0, "numeric_count": 0}
        
        return {
            "count": len(self._metrics),
            "numeric_count": len(numeric_values),
            "total": sum(numeric_values),
            "average": sum(numeric_values) / len(numeric_values),
            "min": min(numeric_values),
            "max": max(numeric_values),
            "positive_trends": sum(1 for m in self._metrics if m.trend == "up"),
            "negative_trends": sum(1 for m in self._metrics if m.trend == "down")
        }
