"""
Metrics Dashboard Module

This module provides visualization and analysis of the learning system's performance.
It generates reports, charts, and live statistics.

Classes:
    LearningDashboard: Main dashboard for learning metrics
"""

import os
import json
from typing import Dict, List, Any, Optional
from datetime import datetime
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)

# Optional visualization imports
MATPLOTLIB_AVAILABLE = False
try:
    import matplotlib
    matplotlib.use('Agg', force=True)
    import matplotlib.pyplot as plt
    import seaborn as sns
    MATPLOTLIB_AVAILABLE = True
except Exception as e:
    logger.warning(f"[LearningDashboard] matplotlib not available: {e}")


@dataclass
class TimeSeriesPoint:
    """Single point in a time series."""
    timestamp: datetime
    value: float
    label: str = ""


class LearningDashboard:
    """
    Dashboard for visualizing and analyzing learning performance.
    
    Features:
    - Accuracy over time plots
    - Feature importance charts
    - Decision distribution analysis
    - HTML report generation
    - Live console statistics
    
    Attributes:
        output_dir: Directory for saving reports and charts
    """
    
    def __init__(self, output_dir: str = "reports"):
        """
        Initialize the dashboard.
        
        Args:
            output_dir: Directory for saving reports
        """
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)
        
        # Data storage
        self._accuracy_history: List[TimeSeriesPoint] = []
        self._feedback_history: List[TimeSeriesPoint] = []
        self._decision_history: List[Dict[str, Any]] = []
        self._feature_importance: Dict[str, float] = {}
        
        # Configure style if matplotlib available
        if MATPLOTLIB_AVAILABLE:
            sns.set_style("darkgrid")
            plt.rcParams['figure.figsize'] = (12, 6)
        
        logger.info(f"[LearningDashboard] Initialized (matplotlib: {MATPLOTLIB_AVAILABLE})")
    
    def record_decision(
        self,
        decision_type: str,
        feedback: float,
        decision: Any,
        timestamp: Optional[datetime] = None
    ):
        """
        Record a decision for tracking.
        
        Args:
            decision_type: "camera" or "driver"
            feedback: Feedback score (0-1)
            decision: The decision that was made
            timestamp: When the decision was made
        """
        if timestamp is None:
            timestamp = datetime.now()
        
        # Record feedback
        self._feedback_history.append(TimeSeriesPoint(
            timestamp=timestamp,
            value=feedback,
            label=decision_type
        ))
        
        # Record decision
        self._decision_history.append({
            'timestamp': timestamp,
            'type': decision_type,
            'decision': str(decision),
            'feedback': feedback,
            'success': feedback >= 0.5
        })
        
        # Update rolling accuracy
        self._update_accuracy(timestamp)
    
    def _update_accuracy(self, timestamp: datetime):
        """Update accuracy statistics."""
        if len(self._feedback_history) < 5:
            return
        
        # Calculate rolling accuracy (last 50 decisions)
        recent = self._feedback_history[-50:]
        successes = sum(1 for p in recent if p.value >= 0.5)
        accuracy = (successes / len(recent)) * 100
        
        self._accuracy_history.append(TimeSeriesPoint(
            timestamp=timestamp,
            value=accuracy
        ))
    
    def record_feature_importance(self, importance: Dict[str, float]):
        """
        Record feature importance scores.
        
        Args:
            importance: Dict of feature_name -> importance
        """
        self._feature_importance = importance.copy()
    
    def plot_accuracy_over_time(self, filepath: Optional[str] = None) -> Optional[str]:
        """
        Generate accuracy over time plot.
        
        Args:
            filepath: Output file path (optional)
            
        Returns:
            Path to saved image, or None if matplotlib not available
        """
        if not MATPLOTLIB_AVAILABLE:
            logger.warning("[LearningDashboard] matplotlib not available")
            return None
        
        if len(self._accuracy_history) < 2:
            logger.warning("[LearningDashboard] Not enough data for accuracy plot")
            return None
        
        fig, ax = plt.subplots(figsize=(12, 5))
        
        timestamps = [p.timestamp for p in self._accuracy_history]
        values = [p.value for p in self._accuracy_history]
        
        ax.plot(timestamps, values, 'b-', linewidth=2, marker='o', markersize=3)
        ax.axhline(y=50, color='r', linestyle='--', alpha=0.5, label='Random (50%)')
        ax.axhline(y=70, color='g', linestyle='--', alpha=0.5, label='Target (70%)')
        
        ax.set_xlabel('Time')
        ax.set_ylabel('Accuracy (%)')
        ax.set_title('Learning Accuracy Over Time')
        ax.legend()
        ax.grid(True, alpha=0.3)
        
        plt.tight_layout()
        
        if filepath is None:
            filepath = os.path.join(self.output_dir, f'accuracy_{datetime.now():%Y%m%d_%H%M%S}.png')
        
        plt.savefig(filepath, dpi=150)
        plt.close()
        
        logger.info(f"[LearningDashboard] Saved accuracy plot to {filepath}")
        return filepath
    
    def plot_feature_importance(self, filepath: Optional[str] = None, top_n: int = 15) -> Optional[str]:
        """
        Generate feature importance bar chart.
        
        Args:
            filepath: Output file path (optional)
            top_n: Number of top features to show
            
        Returns:
            Path to saved image, or None if matplotlib not available
        """
        if not MATPLOTLIB_AVAILABLE:
            logger.warning("[LearningDashboard] matplotlib not available")
            return None
        
        if not self._feature_importance:
            logger.warning("[LearningDashboard] No feature importance data")
            return None
        
        # Sort and take top N
        sorted_features = sorted(
            self._feature_importance.items(),
            key=lambda x: x[1],
            reverse=True
        )[:top_n]
        
        features = [f[0] for f in sorted_features]
        values = [f[1] for f in sorted_features]
        
        fig, ax = plt.subplots(figsize=(12, 6))
        
        colors = plt.cm.viridis([i / len(features) for i in range(len(features))])
        ax.barh(features[::-1], values[::-1], color=colors[::-1])
        
        ax.set_xlabel('Importance')
        ax.set_title(f'Top {len(features)} Feature Importance')
        ax.grid(True, alpha=0.3, axis='x')
        
        plt.tight_layout()
        
        if filepath is None:
            filepath = os.path.join(self.output_dir, f'feature_importance_{datetime.now():%Y%m%d_%H%M%S}.png')
        
        plt.savefig(filepath, dpi=150)
        plt.close()
        
        logger.info(f"[LearningDashboard] Saved feature importance plot to {filepath}")
        return filepath
    
    def plot_decision_distribution(self, filepath: Optional[str] = None) -> Optional[str]:
        """
        Generate decision type distribution pie chart.
        
        Args:
            filepath: Output file path (optional)
            
        Returns:
            Path to saved image, or None if matplotlib not available
        """
        if not MATPLOTLIB_AVAILABLE:
            return None
        
        if not self._decision_history:
            return None
        
        # Count by type
        type_counts: Dict[str, int] = {}
        for decision in self._decision_history:
            d_type = decision['type']
            type_counts[d_type] = type_counts.get(d_type, 0) + 1
        
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))
        
        # Pie chart of decision types
        labels = list(type_counts.keys())
        sizes = list(type_counts.values())
        colors = plt.cm.Set3([i / len(labels) for i in range(len(labels))])
        
        ax1.pie(sizes, labels=labels, autopct='%1.1f%%', colors=colors, startangle=90)
        ax1.set_title('Decision Type Distribution')
        
        # Bar chart of success rates
        success_rates = {}
        for d_type in type_counts.keys():
            type_decisions = [d for d in self._decision_history if d['type'] == d_type]
            successes = sum(1 for d in type_decisions if d['success'])
            rate = (successes / len(type_decisions)) * 100 if type_decisions else 0
            success_rates[d_type] = rate
        
        ax2.bar(success_rates.keys(), success_rates.values(), color=['#2ecc71', '#3498db'][:len(success_rates)])
        ax2.axhline(y=50, color='r', linestyle='--', alpha=0.5)
        ax2.set_xlabel('Decision Type')
        ax2.set_ylabel('Success Rate (%)')
        ax2.set_title('Success Rate by Decision Type')
        ax2.grid(True, alpha=0.3, axis='y')
        
        plt.tight_layout()
        
        if filepath is None:
            filepath = os.path.join(self.output_dir, f'decision_distribution_{datetime.now():%Y%m%d_%H%M%S}.png')
        
        plt.savefig(filepath, dpi=150)
        plt.close()
        
        logger.info(f"[LearningDashboard] Saved decision distribution to {filepath}")
        return filepath
    
    def plot_feedback_histogram(self, filepath: Optional[str] = None) -> Optional[str]:
        """
        Generate feedback score histogram.
        
        Args:
            filepath: Output file path (optional)
            
        Returns:
            Path to saved image, or None if matplotlib not available
        """
        if not MATPLOTLIB_AVAILABLE:
            return None
        
        if not self._feedback_history:
            return None
        
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))
        
        values = [p.value for p in self._feedback_history]
        
        # Histogram
        ax1.hist(values, bins=20, color='#3498db', edgecolor='white', alpha=0.7)
        ax1.axvline(x=0.5, color='r', linestyle='--', linewidth=2, label='Success threshold')
        ax1.set_xlabel('Feedback Score')
        ax1.set_ylabel('Frequency')
        ax1.set_title('Feedback Score Distribution')
        ax1.legend()
        
        # Cumulative distribution
        sorted_values = sorted(values)
        cumulative = [i / len(sorted_values) for i in range(len(sorted_values))]
        ax2.plot(sorted_values, cumulative, 'b-', linewidth=2)
        ax2.axvline(x=0.5, color='r', linestyle='--', linewidth=2, label='Success threshold')
        ax2.set_xlabel('Feedback Score')
        ax2.set_ylabel('Cumulative Probability')
        ax2.set_title('Cumulative Feedback Distribution')
        ax2.legend()
        
        plt.tight_layout()
        
        if filepath is None:
            filepath = os.path.join(self.output_dir, f'feedback_histogram_{datetime.now():%Y%m%d_%H%M%S}.png')
        
        plt.savefig(filepath, dpi=150)
        plt.close()
        
        logger.info(f"[LearningDashboard] Saved feedback histogram to {filepath}")
        return filepath
    
    def generate_report(self, filepath: Optional[str] = None) -> str:
        """
        Generate HTML report with all metrics and charts.
        
        Args:
            filepath: Output file path
            
        Returns:
            Path to saved report
        """
        if filepath is None:
            filepath = os.path.join(self.output_dir, f'report_{datetime.now():%Y%m%d_%H%M%S}.html')
        
        # Generate charts
        charts = {
            'accuracy': self.plot_accuracy_over_time(),
            'feature_importance': self.plot_feature_importance(),
            'distribution': self.plot_decision_distribution(),
            'feedback': self.plot_feedback_histogram()
        }
        
        # Calculate statistics
        total_decisions = len(self._decision_history)
        successes = sum(1 for d in self._decision_history if d['success'])
        overall_accuracy = (successes / total_decisions * 100) if total_decisions > 0 else 0
        
        avg_feedback = sum(p.value for p in self._feedback_history) / len(self._feedback_history) if self._feedback_history else 0
        
        # Calculate per-type stats
        type_stats: Dict[str, Dict] = {}
        for d_type in set(d['type'] for d in self._decision_history):
            type_decisions = [d for d in self._decision_history if d['type'] == d_type]
            type_successes = sum(1 for d in type_decisions if d['success'])
            type_stats[d_type] = {
                'count': len(type_decisions),
                'successes': type_successes,
                'accuracy': (type_successes / len(type_decisions) * 100) if type_decisions else 0
            }
        
        # Generate HTML
        html = self._generate_html_report(
            total_decisions=total_decisions,
            successes=successes,
            overall_accuracy=overall_accuracy,
            avg_feedback=avg_feedback,
            type_stats=type_stats,
            charts=charts,
            feature_importance=self._feature_importance
        )
        
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(html)
        
        logger.info(f"[LearningDashboard] Generated report: {filepath}")
        return filepath
    
    def _generate_html_report(
        self,
        total_decisions: int,
        successes: int,
        overall_accuracy: float,
        avg_feedback: float,
        type_stats: Dict[str, Dict],
        charts: Dict[str, Optional[str]],
        feature_importance: Dict[str, float]
    ) -> str:
        """Generate HTML content for the report."""
        
        chart_html = ""
        for name, path in charts.items():
            if path:
                chart_html += f'<div class="chart"><h3>{name.replace("_", " ").title()}</h3><img src="{os.path.basename(path)}" alt="{name}"></div>\n'
        
        feature_rows = ""
        for feature, importance in sorted(feature_importance.items(), key=lambda x: x[1], reverse=True)[:20]:
            feature_rows += f'<tr><td>{feature}</td><td>{importance:.4f}</td></tr>\n'
        
        type_rows = ""
        for d_type, stats in type_stats.items():
            type_rows += f'''<tr>
                <td>{d_type}</td>
                <td>{stats['count']}</td>
                <td>{stats['successes']}</td>
                <td>{stats['accuracy']:.1f}%</td>
            </tr>\n'''
        
        html = f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>LMU Broadcasting - Learning Report</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 20px; background: #1a1a2e; color: #eee; }}
        .container {{ max-width: 1200px; margin: 0 auto; }}
        h1 {{ color: #00d4ff; border-bottom: 2px solid #00d4ff; padding-bottom: 10px; }}
        h2 {{ color: #00d4ff; margin-top: 30px; }}
        .stats {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 20px; margin: 20px 0; }}
        .stat-card {{ background: #16213e; padding: 20px; border-radius: 10px; text-align: center; }}
        .stat-value {{ font-size: 2em; font-weight: bold; color: #00d4ff; }}
        .stat-label {{ color: #888; margin-top: 5px; }}
        table {{ width: 100%; border-collapse: collapse; margin: 20px 0; }}
        th, td {{ padding: 12px; text-align: left; border-bottom: 1px solid #333; }}
        th {{ background: #16213e; color: #00d4ff; }}
        tr:hover {{ background: #1a1a3e; }}
        .chart {{ margin: 30px 0; text-align: center; }}
        .chart img {{ max-width: 100%; border-radius: 10px; box-shadow: 0 4px 6px rgba(0,0,0,0.3); }}
        .footer {{ margin-top: 40px; padding-top: 20px; border-top: 1px solid #333; color: #666; text-align: center; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>📊 LMU Broadcasting - Learning Report</h1>
        <p>Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
        
        <h2>📈 Overall Statistics</h2>
        <div class="stats">
            <div class="stat-card">
                <div class="stat-value">{total_decisions}</div>
                <div class="stat-label">Total Decisions</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{successes}</div>
                <div class="stat-label">Successful</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{overall_accuracy:.1f}%</div>
                <div class="stat-label">Accuracy</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{avg_feedback:.2f}</div>
                <div class="stat-label">Avg Feedback</div>
            </div>
        </div>
        
        <h2>📋 Performance by Decision Type</h2>
        <table>
            <tr><th>Type</th><th>Count</th><th>Successes</th><th>Accuracy</th></tr>
            {type_rows}
        </table>
        
        <h2>📊 Feature Importance</h2>
        <table>
            <tr><th>Feature</th><th>Importance</th></tr>
            {feature_rows}
        </table>
        
        <h2>📉 Charts</h2>
        {chart_html}
        
        <div class="footer">
            <p>LMU Broadcasting Autonomous System - Learning Dashboard</p>
        </div>
    </div>
</body>
</html>'''
        
        return html
    
    def live_stats(self) -> str:
        """
        Get live statistics for console display.
        
        Returns:
            Formatted string with current statistics
        """
        total = len(self._decision_history)
        if total == 0:
            return "No decisions recorded yet."
        
        successes = sum(1 for d in self._decision_history if d['success'])
        accuracy = (successes / total) * 100
        
        avg_feedback = sum(p.value for p in self._feedback_history) / len(self._feedback_history) if self._feedback_history else 0
        
        # Per-type stats
        type_lines = []
        for d_type in set(d['type'] for d in self._decision_history):
            type_decisions = [d for d in self._decision_history if d['type'] == d_type]
            type_successes = sum(1 for d in type_decisions if d['success'])
            type_acc = (type_successes / len(type_decisions)) * 100 if type_decisions else 0
            type_lines.append(f"  - {d_type}: {len(type_decisions)} decisions, {type_acc:.1f}% accuracy")
        
        stats = f"""
╔══════════════════════════════════════════════╗
║     LMU BROADCASTING - LEARNING STATS         ║
╠══════════════════════════════════════════════╣
║  Total Decisions:    {total:>6}                     ║
║  Successes:         {successes:>6}                     ║
║  Accuracy:          {accuracy:>6.1f}%                    ║
║  Avg Feedback:      {avg_feedback:>6.2f}                     ║
╠══════════════════════════════════════════════╣
║  By Type:                                     ║
{chr(10).join(type_lines)}
╚══════════════════════════════════════════════╝"""
        
        return stats
    
    def export_csv(self, filepath: Optional[str] = None) -> str:
        """
        Export all data to CSV.
        
        Args:
            filepath: Output file path
            
        Returns:
            Path to saved file
        """
        if filepath is None:
            filepath = os.path.join(self.output_dir, f'learning_data_{datetime.now():%Y%m%d_%H%M%S}.csv')
        
        import csv
        
        with open(filepath, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            
            # Write decisions
            writer.writerow(['timestamp', 'type', 'decision', 'feedback', 'success'])
            for d in self._decision_history:
                writer.writerow([
                    d['timestamp'].isoformat(),
                    d['type'],
                    d['decision'],
                    d['feedback'],
                    d['success']
                ])
        
        logger.info(f"[LearningDashboard] Exported data to {filepath}")
        return filepath
    
    def export_json(self, filepath: Optional[str] = None) -> str:
        """
        Export all data to JSON.
        
        Args:
            filepath: Output file path
            
        Returns:
            Path to saved file
        """
        if filepath is None:
            filepath = os.path.join(self.output_dir, f'learning_data_{datetime.now():%Y%m%d_%H%M%S}.json')
        
        data = {
            'generated_at': datetime.now().isoformat(),
            'decisions': self._decision_history,
            'accuracy_history': [
                {'timestamp': p.timestamp.isoformat(), 'value': p.value}
                for p in self._accuracy_history
            ],
            'feature_importance': self._feature_importance,
            'summary': {
                'total_decisions': len(self._decision_history),
                'successes': sum(1 for d in self._decision_history if d['success']),
                'accuracy': sum(p.value for p in self._feedback_history) / len(self._feedback_history) if self._feedback_history else 0
            }
        }
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, default=str)
        
        logger.info(f"[LearningDashboard] Exported JSON to {filepath}")
        return filepath
    
    def reset(self):
        """Reset all dashboard data."""
        self._accuracy_history.clear()
        self._feedback_history.clear()
        self._decision_history.clear()
        self._feature_importance.clear()
        logger.info("[LearningDashboard] Reset")
    
    def get_summary(self) -> Dict[str, Any]:
        """Get summary statistics."""
        total = len(self._decision_history)
        successes = sum(1 for d in self._decision_history if d['success'])
        
        return {
            'total_decisions': total,
            'successes': successes,
            'accuracy': (successes / total * 100) if total > 0 else 0,
            'avg_feedback': sum(p.value for p in self._feedback_history) / len(self._feedback_history) if self._feedback_history else 0,
            'decision_types': list(set(d['type'] for d in self._decision_history)),
            'feature_count': len(self._feature_importance)
        }


__all__ = ['LearningDashboard', 'TimeSeriesPoint']