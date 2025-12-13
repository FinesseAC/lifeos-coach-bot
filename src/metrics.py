"""
Metrics and monitoring module for LifeOS Coach bot.
Provides Prometheus-compatible metrics for dashboards and alerting.
"""

import time
import logging
from typing import Optional
from dataclasses import dataclass, field
from collections import defaultdict
from datetime import datetime, timedelta
from threading import Lock
from enum import Enum

logger = logging.getLogger(__name__)


class MetricType(str, Enum):
    COUNTER = "counter"
    GAUGE = "gauge"
    HISTOGRAM = "histogram"
    SUMMARY = "summary"


@dataclass
class ApiCallMetrics:
    """Metrics for a single API endpoint/operation."""
    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    total_response_time_ms: float = 0.0
    min_response_time_ms: float = float('inf')
    max_response_time_ms: float = 0.0
    retry_attempts: int = 0
    rate_limit_errors: int = 0
    timeout_errors: int = 0
    network_errors: int = 0
    other_errors: int = 0
    
    @property
    def success_rate(self) -> float:
        if self.total_calls == 0:
            return 0.0
        return (self.successful_calls / self.total_calls) * 100
    
    @property
    def failure_rate(self) -> float:
        if self.total_calls == 0:
            return 0.0
        return (self.failed_calls / self.total_calls) * 100
    
    @property
    def avg_response_time_ms(self) -> float:
        if self.successful_calls == 0:
            return 0.0
        return self.total_response_time_ms / self.successful_calls


@dataclass
class UserEngagementMetrics:
    """Metrics for user engagement tracking."""
    commands_used: dict = field(default_factory=lambda: defaultdict(int))
    tasks_created: int = 0
    tasks_completed: int = 0
    tasks_parked: int = 0
    tasks_killed: int = 0
    voice_messages_processed: int = 0
    text_messages_processed: int = 0
    brain_dumps_processed: int = 0
    morning_pings_sent: int = 0
    active_users: set = field(default_factory=set)
    
    @property
    def total_commands(self) -> int:
        return sum(self.commands_used.values())
    
    @property
    def task_completion_rate(self) -> float:
        total = self.tasks_created
        if total == 0:
            return 0.0
        return (self.tasks_completed / total) * 100


class MetricsCollector:
    """
    Singleton metrics collector for the LifeOS Coach bot.
    Thread-safe and supports Prometheus export format.
    """
    
    _instance: Optional['MetricsCollector'] = None
    _lock = Lock()
    
    def __new__(cls) -> 'MetricsCollector':
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        
        self._lock = Lock()
        self._start_time = datetime.utcnow()
        
        self._api_metrics: dict[str, ApiCallMetrics] = defaultdict(ApiCallMetrics)
        self._engagement = UserEngagementMetrics()
        
        self._response_time_buckets = [10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000]
        self._response_time_histogram: dict[str, dict[float, int]] = defaultdict(
            lambda: {b: 0 for b in self._response_time_buckets + [float('inf')]}
        )
        
        self._initialized = True
        logger.info("MetricsCollector initialized")
    
    def record_api_call_start(self, operation: str) -> float:
        """Start timing an API call. Returns start time."""
        return time.time()
    
    def record_api_call_success(self, operation: str, start_time: float, retry_count: int = 0) -> None:
        """Record a successful API call."""
        elapsed_ms = (time.time() - start_time) * 1000
        
        with self._lock:
            metrics = self._api_metrics[operation]
            metrics.total_calls += 1
            metrics.successful_calls += 1
            metrics.total_response_time_ms += elapsed_ms
            metrics.min_response_time_ms = min(metrics.min_response_time_ms, elapsed_ms)
            metrics.max_response_time_ms = max(metrics.max_response_time_ms, elapsed_ms)
            metrics.retry_attempts += retry_count
            
            self._record_histogram(operation, elapsed_ms)
    
    def record_api_call_failure(
        self, 
        operation: str, 
        start_time: float, 
        error_type: str = "unknown",
        retry_count: int = 0
    ) -> None:
        """Record a failed API call."""
        elapsed_ms = (time.time() - start_time) * 1000
        
        with self._lock:
            metrics = self._api_metrics[operation]
            metrics.total_calls += 1
            metrics.failed_calls += 1
            metrics.retry_attempts += retry_count
            
            if error_type == "rate_limit":
                metrics.rate_limit_errors += 1
            elif error_type == "timeout":
                metrics.timeout_errors += 1
            elif error_type == "network":
                metrics.network_errors += 1
            else:
                metrics.other_errors += 1
    
    def _record_histogram(self, operation: str, value_ms: float) -> None:
        """Record value in histogram buckets."""
        histogram = self._response_time_histogram[operation]
        for bucket in self._response_time_buckets:
            if value_ms <= bucket:
                histogram[bucket] += 1
                return
        histogram[float('inf')] += 1
    
    def record_command(self, command: str, user_id: int) -> None:
        """Record a command usage."""
        with self._lock:
            self._engagement.commands_used[command] += 1
            self._engagement.active_users.add(user_id)
    
    def record_task_created(self, count: int = 1) -> None:
        """Record task(s) created."""
        with self._lock:
            self._engagement.tasks_created += count
    
    def record_task_completed(self) -> None:
        """Record a task completion."""
        with self._lock:
            self._engagement.tasks_completed += 1
    
    def record_task_parked(self) -> None:
        """Record a task parked."""
        with self._lock:
            self._engagement.tasks_parked += 1
    
    def record_task_killed(self) -> None:
        """Record a task killed."""
        with self._lock:
            self._engagement.tasks_killed += 1
    
    def record_voice_message(self, user_id: int) -> None:
        """Record a voice message processed."""
        with self._lock:
            self._engagement.voice_messages_processed += 1
            self._engagement.active_users.add(user_id)
    
    def record_text_message(self, user_id: int) -> None:
        """Record a text message processed."""
        with self._lock:
            self._engagement.text_messages_processed += 1
            self._engagement.active_users.add(user_id)
    
    def record_brain_dump(self, user_id: int) -> None:
        """Record a brain dump processed."""
        with self._lock:
            self._engagement.brain_dumps_processed += 1
            self._engagement.active_users.add(user_id)
    
    def record_morning_ping(self) -> None:
        """Record a morning ping sent."""
        with self._lock:
            self._engagement.morning_pings_sent += 1
    
    def get_api_metrics(self, operation: Optional[str] = None) -> dict:
        """Get API metrics for an operation or all operations."""
        with self._lock:
            if operation:
                metrics = self._api_metrics.get(operation, ApiCallMetrics())
                return {
                    "operation": operation,
                    "total_calls": metrics.total_calls,
                    "successful_calls": metrics.successful_calls,
                    "failed_calls": metrics.failed_calls,
                    "success_rate_percent": round(metrics.success_rate, 2),
                    "failure_rate_percent": round(metrics.failure_rate, 2),
                    "avg_response_time_ms": round(metrics.avg_response_time_ms, 2),
                    "min_response_time_ms": round(metrics.min_response_time_ms, 2) if metrics.min_response_time_ms != float('inf') else 0,
                    "max_response_time_ms": round(metrics.max_response_time_ms, 2),
                    "retry_attempts": metrics.retry_attempts,
                    "rate_limit_errors": metrics.rate_limit_errors,
                    "timeout_errors": metrics.timeout_errors,
                    "network_errors": metrics.network_errors,
                    "other_errors": metrics.other_errors,
                }
            
            return {
                op: self.get_api_metrics(op) 
                for op in self._api_metrics.keys()
            }
    
    def get_engagement_metrics(self) -> dict:
        """Get user engagement metrics."""
        with self._lock:
            return {
                "commands": dict(self._engagement.commands_used),
                "total_commands": self._engagement.total_commands,
                "tasks_created": self._engagement.tasks_created,
                "tasks_completed": self._engagement.tasks_completed,
                "tasks_parked": self._engagement.tasks_parked,
                "tasks_killed": self._engagement.tasks_killed,
                "task_completion_rate_percent": round(self._engagement.task_completion_rate, 2),
                "voice_messages_processed": self._engagement.voice_messages_processed,
                "text_messages_processed": self._engagement.text_messages_processed,
                "brain_dumps_processed": self._engagement.brain_dumps_processed,
                "morning_pings_sent": self._engagement.morning_pings_sent,
                "unique_active_users": len(self._engagement.active_users),
            }
    
    def get_uptime_seconds(self) -> float:
        """Get bot uptime in seconds."""
        return (datetime.utcnow() - self._start_time).total_seconds()
    
    def get_summary(self) -> dict:
        """Get a complete summary of all metrics."""
        return {
            "uptime_seconds": round(self.get_uptime_seconds(), 2),
            "api_metrics": self.get_api_metrics(),
            "engagement": self.get_engagement_metrics(),
        }
    
    def export_prometheus(self) -> str:
        """Export metrics in Prometheus text format."""
        lines = []
        
        lines.append("# HELP lifeos_uptime_seconds Bot uptime in seconds")
        lines.append("# TYPE lifeos_uptime_seconds gauge")
        lines.append(f"lifeos_uptime_seconds {round(self.get_uptime_seconds(), 2)}")
        lines.append("")
        
        with self._lock:
            lines.append("# HELP lifeos_api_calls_total Total API calls")
            lines.append("# TYPE lifeos_api_calls_total counter")
            for op, metrics in self._api_metrics.items():
                lines.append(f'lifeos_api_calls_total{{operation="{op}",status="success"}} {metrics.successful_calls}')
                lines.append(f'lifeos_api_calls_total{{operation="{op}",status="failure"}} {metrics.failed_calls}')
            lines.append("")
            
            lines.append("# HELP lifeos_api_response_time_ms API response time in milliseconds")
            lines.append("# TYPE lifeos_api_response_time_ms summary")
            for op, metrics in self._api_metrics.items():
                if metrics.successful_calls > 0:
                    lines.append(f'lifeos_api_response_time_avg_ms{{operation="{op}"}} {round(metrics.avg_response_time_ms, 2)}')
                    lines.append(f'lifeos_api_response_time_min_ms{{operation="{op}"}} {round(metrics.min_response_time_ms, 2) if metrics.min_response_time_ms != float("inf") else 0}')
                    lines.append(f'lifeos_api_response_time_max_ms{{operation="{op}"}} {round(metrics.max_response_time_ms, 2)}')
            lines.append("")
            
            lines.append("# HELP lifeos_api_retries_total Total retry attempts")
            lines.append("# TYPE lifeos_api_retries_total counter")
            for op, metrics in self._api_metrics.items():
                lines.append(f'lifeos_api_retries_total{{operation="{op}"}} {metrics.retry_attempts}')
            lines.append("")
            
            lines.append("# HELP lifeos_api_errors_total API errors by type")
            lines.append("# TYPE lifeos_api_errors_total counter")
            for op, metrics in self._api_metrics.items():
                lines.append(f'lifeos_api_errors_total{{operation="{op}",type="rate_limit"}} {metrics.rate_limit_errors}')
                lines.append(f'lifeos_api_errors_total{{operation="{op}",type="timeout"}} {metrics.timeout_errors}')
                lines.append(f'lifeos_api_errors_total{{operation="{op}",type="network"}} {metrics.network_errors}')
                lines.append(f'lifeos_api_errors_total{{operation="{op}",type="other"}} {metrics.other_errors}')
            lines.append("")
            
            lines.append("# HELP lifeos_response_time_bucket Response time histogram buckets")
            lines.append("# TYPE lifeos_response_time_bucket histogram")
            for op, histogram in self._response_time_histogram.items():
                cumulative = 0
                for bucket in self._response_time_buckets:
                    cumulative += histogram[bucket]
                    lines.append(f'lifeos_response_time_bucket{{operation="{op}",le="{bucket}"}} {cumulative}')
                cumulative += histogram[float('inf')]
                lines.append(f'lifeos_response_time_bucket{{operation="{op}",le="+Inf"}} {cumulative}')
            lines.append("")
            
            lines.append("# HELP lifeos_commands_total Commands used")
            lines.append("# TYPE lifeos_commands_total counter")
            for cmd, count in self._engagement.commands_used.items():
                lines.append(f'lifeos_commands_total{{command="{cmd}"}} {count}')
            lines.append("")
            
            lines.append("# HELP lifeos_tasks_total Task actions")
            lines.append("# TYPE lifeos_tasks_total counter")
            lines.append(f'lifeos_tasks_total{{action="created"}} {self._engagement.tasks_created}')
            lines.append(f'lifeos_tasks_total{{action="completed"}} {self._engagement.tasks_completed}')
            lines.append(f'lifeos_tasks_total{{action="parked"}} {self._engagement.tasks_parked}')
            lines.append(f'lifeos_tasks_total{{action="killed"}} {self._engagement.tasks_killed}')
            lines.append("")
            
            lines.append("# HELP lifeos_messages_total Messages processed")
            lines.append("# TYPE lifeos_messages_total counter")
            lines.append(f'lifeos_messages_total{{type="text"}} {self._engagement.text_messages_processed}')
            lines.append(f'lifeos_messages_total{{type="voice"}} {self._engagement.voice_messages_processed}')
            lines.append(f'lifeos_messages_total{{type="brain_dump"}} {self._engagement.brain_dumps_processed}')
            lines.append("")
            
            lines.append("# HELP lifeos_morning_pings_total Morning pings sent")
            lines.append("# TYPE lifeos_morning_pings_total counter")
            lines.append(f"lifeos_morning_pings_total {self._engagement.morning_pings_sent}")
            lines.append("")
            
            lines.append("# HELP lifeos_active_users_total Unique active users")
            lines.append("# TYPE lifeos_active_users_total gauge")
            lines.append(f"lifeos_active_users_total {len(self._engagement.active_users)}")
        
        return "\n".join(lines)
    
    def reset(self) -> None:
        """Reset all metrics (useful for testing)."""
        with self._lock:
            self._api_metrics.clear()
            self._engagement = UserEngagementMetrics()
            self._response_time_histogram.clear()
            self._start_time = datetime.utcnow()
            logger.info("Metrics reset")


metrics = MetricsCollector()


class MetricsTimer:
    """Context manager for timing operations."""
    
    def __init__(self, operation: str, collector: Optional[MetricsCollector] = None):
        self.operation = operation
        self.collector = collector or metrics
        self.start_time: float = 0
        self.retry_count: int = 0
    
    def __enter__(self) -> 'MetricsTimer':
        self.start_time = self.collector.record_api_call_start(self.operation)
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        if exc_type is None:
            self.collector.record_api_call_success(
                self.operation, self.start_time, self.retry_count
            )
        else:
            error_type = "unknown"
            error_name = exc_type.__name__.lower() if exc_type else ""
            if "ratelimit" in error_name:
                error_type = "rate_limit"
            elif "timeout" in error_name:
                error_type = "timeout"
            elif "network" in error_name or "connection" in error_name:
                error_type = "network"
            
            self.collector.record_api_call_failure(
                self.operation, self.start_time, error_type, self.retry_count
            )
        return False
    
    def set_retry_count(self, count: int) -> None:
        """Set the retry count for this operation."""
        self.retry_count = count
