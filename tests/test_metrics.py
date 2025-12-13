"""
Unit tests for the metrics module.
"""

import pytest
import time
from src.metrics import (
    MetricsCollector,
    MetricsTimer,
    ApiCallMetrics,
    UserEngagementMetrics,
    MetricType,
)


@pytest.fixture
def fresh_collector():
    """Create a fresh metrics collector for each test."""
    collector = MetricsCollector()
    collector.reset()
    return collector


class TestApiCallMetrics:
    """Test ApiCallMetrics dataclass."""
    
    def test_default_values(self):
        metrics = ApiCallMetrics()
        assert metrics.total_calls == 0
        assert metrics.successful_calls == 0
        assert metrics.failed_calls == 0
    
    def test_success_rate_no_calls(self):
        metrics = ApiCallMetrics()
        assert metrics.success_rate == 0.0
    
    def test_success_rate_calculation(self):
        metrics = ApiCallMetrics(total_calls=100, successful_calls=80, failed_calls=20)
        assert metrics.success_rate == 80.0
    
    def test_failure_rate_calculation(self):
        metrics = ApiCallMetrics(total_calls=100, successful_calls=80, failed_calls=20)
        assert metrics.failure_rate == 20.0
    
    def test_avg_response_time_no_calls(self):
        metrics = ApiCallMetrics()
        assert metrics.avg_response_time_ms == 0.0
    
    def test_avg_response_time_calculation(self):
        metrics = ApiCallMetrics(
            successful_calls=10,
            total_response_time_ms=1000.0
        )
        assert metrics.avg_response_time_ms == 100.0


class TestUserEngagementMetrics:
    """Test UserEngagementMetrics dataclass."""
    
    def test_default_values(self):
        metrics = UserEngagementMetrics()
        assert metrics.tasks_created == 0
        assert metrics.total_commands == 0
    
    def test_total_commands(self):
        metrics = UserEngagementMetrics()
        metrics.commands_used["start"] = 5
        metrics.commands_used["help"] = 3
        assert metrics.total_commands == 8
    
    def test_task_completion_rate_no_tasks(self):
        metrics = UserEngagementMetrics()
        assert metrics.task_completion_rate == 0.0
    
    def test_task_completion_rate(self):
        metrics = UserEngagementMetrics(tasks_created=10, tasks_completed=7)
        assert metrics.task_completion_rate == 70.0


class TestMetricsCollector:
    """Test MetricsCollector class."""
    
    def test_singleton_pattern(self):
        collector1 = MetricsCollector()
        collector2 = MetricsCollector()
        assert collector1 is collector2
    
    def test_record_api_call_success(self, fresh_collector):
        start_time = fresh_collector.record_api_call_start("test_op")
        time.sleep(0.01)
        fresh_collector.record_api_call_success("test_op", start_time)
        
        metrics = fresh_collector.get_api_metrics("test_op")
        assert metrics["total_calls"] == 1
        assert metrics["successful_calls"] == 1
        assert metrics["failed_calls"] == 0
        assert metrics["avg_response_time_ms"] > 0
    
    def test_record_api_call_failure(self, fresh_collector):
        start_time = fresh_collector.record_api_call_start("test_op")
        fresh_collector.record_api_call_failure("test_op", start_time, "rate_limit")
        
        metrics = fresh_collector.get_api_metrics("test_op")
        assert metrics["total_calls"] == 1
        assert metrics["failed_calls"] == 1
        assert metrics["rate_limit_errors"] == 1
    
    def test_record_multiple_error_types(self, fresh_collector):
        for error_type in ["rate_limit", "timeout", "network", "other"]:
            start_time = fresh_collector.record_api_call_start("test_op")
            fresh_collector.record_api_call_failure("test_op", start_time, error_type)
        
        metrics = fresh_collector.get_api_metrics("test_op")
        assert metrics["rate_limit_errors"] == 1
        assert metrics["timeout_errors"] == 1
        assert metrics["network_errors"] == 1
        assert metrics["other_errors"] == 1
    
    def test_record_retries(self, fresh_collector):
        start_time = fresh_collector.record_api_call_start("test_op")
        fresh_collector.record_api_call_success("test_op", start_time, retry_count=3)
        
        metrics = fresh_collector.get_api_metrics("test_op")
        assert metrics["retry_attempts"] == 3
    
    def test_record_command(self, fresh_collector):
        fresh_collector.record_command("start", 123)
        fresh_collector.record_command("help", 123)
        fresh_collector.record_command("start", 456)
        
        engagement = fresh_collector.get_engagement_metrics()
        assert engagement["commands"]["start"] == 2
        assert engagement["commands"]["help"] == 1
        assert engagement["unique_active_users"] == 2
    
    def test_record_tasks(self, fresh_collector):
        fresh_collector.record_task_created(5)
        fresh_collector.record_task_completed()
        fresh_collector.record_task_completed()
        fresh_collector.record_task_parked()
        fresh_collector.record_task_killed()
        
        engagement = fresh_collector.get_engagement_metrics()
        assert engagement["tasks_created"] == 5
        assert engagement["tasks_completed"] == 2
        assert engagement["tasks_parked"] == 1
        assert engagement["tasks_killed"] == 1
        assert engagement["task_completion_rate_percent"] == 40.0
    
    def test_record_messages(self, fresh_collector):
        fresh_collector.record_text_message(123)
        fresh_collector.record_voice_message(456)
        fresh_collector.record_brain_dump(123)
        
        engagement = fresh_collector.get_engagement_metrics()
        assert engagement["text_messages_processed"] == 1
        assert engagement["voice_messages_processed"] == 1
        assert engagement["brain_dumps_processed"] == 1
    
    def test_record_morning_ping(self, fresh_collector):
        fresh_collector.record_morning_ping()
        fresh_collector.record_morning_ping()
        
        engagement = fresh_collector.get_engagement_metrics()
        assert engagement["morning_pings_sent"] == 2
    
    def test_get_uptime(self, fresh_collector):
        time.sleep(0.1)
        uptime = fresh_collector.get_uptime_seconds()
        assert uptime >= 0.1
    
    def test_get_summary(self, fresh_collector):
        fresh_collector.record_command("start", 123)
        start_time = fresh_collector.record_api_call_start("gemini")
        fresh_collector.record_api_call_success("gemini", start_time)
        
        summary = fresh_collector.get_summary()
        assert "uptime_seconds" in summary
        assert "api_metrics" in summary
        assert "engagement" in summary
    
    def test_reset(self, fresh_collector):
        fresh_collector.record_command("start", 123)
        fresh_collector.record_task_created(10)
        
        fresh_collector.reset()
        
        engagement = fresh_collector.get_engagement_metrics()
        assert engagement["total_commands"] == 0
        assert engagement["tasks_created"] == 0


class TestPrometheusExport:
    """Test Prometheus format export."""
    
    def test_export_has_uptime(self, fresh_collector):
        output = fresh_collector.export_prometheus()
        assert "lifeos_uptime_seconds" in output
    
    def test_export_has_api_calls(self, fresh_collector):
        start_time = fresh_collector.record_api_call_start("gemini_coach")
        fresh_collector.record_api_call_success("gemini_coach", start_time)
        
        output = fresh_collector.export_prometheus()
        assert "lifeos_api_calls_total" in output
        assert 'operation="gemini_coach"' in output
    
    def test_export_has_tasks(self, fresh_collector):
        fresh_collector.record_task_created(3)
        
        output = fresh_collector.export_prometheus()
        assert "lifeos_tasks_total" in output
        assert 'action="created"' in output
    
    def test_export_has_commands(self, fresh_collector):
        fresh_collector.record_command("help", 123)
        
        output = fresh_collector.export_prometheus()
        assert "lifeos_commands_total" in output
        assert 'command="help"' in output
    
    def test_export_has_messages(self, fresh_collector):
        fresh_collector.record_text_message(123)
        
        output = fresh_collector.export_prometheus()
        assert "lifeos_messages_total" in output
        assert 'type="text"' in output
    
    def test_export_has_histogram(self, fresh_collector):
        start_time = fresh_collector.record_api_call_start("test")
        time.sleep(0.01)
        fresh_collector.record_api_call_success("test", start_time)
        
        output = fresh_collector.export_prometheus()
        assert "lifeos_response_time_bucket" in output


class TestMetricsTimer:
    """Test MetricsTimer context manager."""
    
    def test_timer_success(self, fresh_collector):
        with MetricsTimer("timer_test", fresh_collector):
            time.sleep(0.01)
        
        metrics = fresh_collector.get_api_metrics("timer_test")
        assert metrics["successful_calls"] == 1
        assert metrics["avg_response_time_ms"] > 0
    
    def test_timer_failure(self, fresh_collector):
        try:
            with MetricsTimer("timer_test", fresh_collector):
                raise ValueError("Test error")
        except ValueError:
            pass
        
        metrics = fresh_collector.get_api_metrics("timer_test")
        assert metrics["failed_calls"] == 1
    
    def test_timer_with_retry_count(self, fresh_collector):
        with MetricsTimer("timer_test", fresh_collector) as timer:
            timer.set_retry_count(2)
        
        metrics = fresh_collector.get_api_metrics("timer_test")
        assert metrics["retry_attempts"] == 2
