"""Real-time dashboard for monitoring API key balancer status."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Dict, List, Optional

if TYPE_CHECKING:
    from .balancer import OpenAIAPIBalancer

try:
    from rich.console import Console
    from rich.layout import Layout
    from rich.live import Live
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
except ImportError:  # pragma: no cover
    # Dashboard is an optional feature
    Console = None  # type: ignore[misc,assignment]
    Layout = None  # type: ignore[misc,assignment]
    Live = None  # type: ignore[misc,assignment]
    Panel = None  # type: ignore[misc,assignment]
    Table = None  # type: ignore[misc,assignment]
    Text = None  # type: ignore[misc,assignment]


@dataclass
class KeyMetrics:
    """Tracks metrics for a single API key.

    Attributes:
        key_id: Identifier for the API key (masked).
        total_requests: Total requests processed by this key.
        successful_requests: Count of successful requests.
        failed_requests: Count of failed requests.
        current_retry_count: Number of requests currently retrying.
        last_error: Last error message encountered.
        last_error_time: Timestamp of the last error.
        is_healthy: Whether the key is currently healthy.
        is_excluded: Whether the key is automatically excluded.
        total_tokens: Total tokens used by this key.
    """

    key_id: str
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    current_retry_count: int = 0
    last_error: Optional[str] = None
    last_error_time: Optional[datetime] = None
    is_healthy: bool = True
    is_excluded: bool = False
    total_tokens: int = 0
    worker_ids: List[int] = field(default_factory=list)


class BalancerDashboard:
    """Real-time terminal dashboard for API key balancer monitoring."""

    def __init__(
        self,
        balancer: OpenAIAPIBalancer,
        refresh_rate: float = 1.0,
        error_threshold: int = 5,
        sort_by: str = "default",
    ) -> None:
        """Initializes the dashboard for the given balancer.

        Args:
            balancer: The OpenAIAPIBalancer instance to monitor.
            refresh_rate: Update frequency in seconds.
            error_threshold: Consecutive errors before marking key unhealthy.
            sort_by: Sort order for keys. Options: "default", "total", "success",
                     "failed", "success_rate".

        Raises:
            ImportError: If the rich library is not installed.
        """
        if Console is None:
            raise ImportError(
                "Dashboard requires 'rich' library. "
                "Install with: uv add rich"
            )

        self.balancer = balancer
        self.refresh_rate = refresh_rate
        self.error_threshold = error_threshold
        self.sort_by = sort_by

        self.console = Console()
        self.running = False
        self._display_thread: Optional[threading.Thread] = None
        self._live: Optional[Live] = None

        # Metrics tracking
        self.key_metrics: Dict[str, KeyMetrics] = {}
        self._initialize_metrics()

        # Consecutive error tracking
        self._consecutive_errors: Dict[str, int] = {
            key_id: 0 for key_id in self.key_metrics
        }

    def _initialize_metrics(self) -> None:
        """Sets up initial metrics for each API key."""
        for idx, api_key in enumerate(self.balancer.api_keys):
            # Mask the API key for display
            masked_key = self._mask_key(api_key)
            key_id = f"key_{idx}"

            # Find worker IDs for this key
            worker_ids = [
                w.thread_id
                for w in self.balancer.workers
                if w.api_key == api_key
            ]

            self.key_metrics[key_id] = KeyMetrics(
                key_id=masked_key, worker_ids=worker_ids
            )

    def _mask_key(self, api_key: str) -> str:
        """Masks an API key for secure display."""
        if len(api_key) <= 8:
            return "***"
        return f"{api_key[:4]}...{api_key[-4:]}"

    def _update_metrics(self) -> None:
        """Refreshes metrics from the balancer statistics."""
        stats = self.balancer.get_statistics()

        # Get exclusion information
        excluded_keys_list = stats.get("auto_exclusion", {}).get("excluded_keys", [])

        # Update per-key metrics by aggregating worker stats
        for key_id, metrics in self.key_metrics.items():
            # Find workers for this key
            key_workers = [
                w for w in stats["workers"] if w["thread_id"] in metrics.worker_ids
            ]

            # Aggregate metrics
            total_processed = sum(w["processed"] for w in key_workers)
            total_failed = sum(w["failed"] for w in key_workers)
            total_tokens = sum(w.get("total_tokens", 0) for w in key_workers)

            # Update metrics
            old_failed = metrics.failed_requests
            metrics.total_requests = total_processed + total_failed
            metrics.successful_requests = total_processed
            metrics.failed_requests = total_failed
            metrics.total_tokens = total_tokens

            # Check if this key is excluded
            # Find the actual API key for this key_id
            key_index = int(key_id.split("_")[1])
            if key_index < len(self.balancer.api_keys):
                actual_key = self.balancer.api_keys[key_index]
                metrics.is_excluded = actual_key in excluded_keys_list

            # Check if new failures occurred
            if total_failed > old_failed:
                # New failures detected
                self._consecutive_errors[key_id] += 1
                metrics.last_error = "API request failed"
                metrics.last_error_time = datetime.now()

                # Mark as unhealthy if threshold exceeded
                if self._consecutive_errors[key_id] >= self.error_threshold:
                    metrics.is_healthy = False
            else:
                # No new failures, reset counter
                if self._consecutive_errors[key_id] > 0:
                    self._consecutive_errors[key_id] = max(
                        0, self._consecutive_errors[key_id] - 1
                    )

                # Mark as healthy if errors cleared
                if self._consecutive_errors[key_id] == 0:
                    metrics.is_healthy = True

    def _build_layout(self) -> Layout:
        """Constructs the dashboard layout."""
        layout = Layout()

        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="body"),
            Layout(name="footer", size=3),
        )

        return layout

    def _render_header(self) -> Panel:
        """Renders the dashboard header."""
        stats = self.balancer.get_statistics()
        header_text = Text()

        header_text.append("API Key Balancer Dashboard", style="bold cyan")
        header_text.append(f" | Total Requests: {stats['total_requests']}")
        header_text.append(f" | Workers: {len(stats['workers'])}")
        header_text.append(f" | Pending: {stats['pending_requests']}")

        return Panel(header_text, style="bold white on blue")

    def _sort_metrics(self) -> list[tuple[str, KeyMetrics]]:
        """Sort key metrics based on the configured sort order.

        Returns:
            List of (key_id, metrics) tuples sorted according to sort_by.
        """
        items = list(self.key_metrics.items())

        if self.sort_by == "total":
            # Sort by total requests (descending)
            items.sort(key=lambda x: x[1].total_requests, reverse=True)
        elif self.sort_by == "success":
            # Sort by successful requests (descending)
            items.sort(key=lambda x: x[1].successful_requests, reverse=True)
        elif self.sort_by == "failed":
            # Sort by failed requests (descending)
            items.sort(key=lambda x: x[1].failed_requests, reverse=True)
        elif self.sort_by == "success_rate":
            # Sort by success rate (descending)
            def get_success_rate(item):
                metrics = item[1]
                if metrics.total_requests > 0:
                    return metrics.successful_requests / metrics.total_requests
                return 0.0
            items.sort(key=get_success_rate, reverse=True)
        else:  # default
            # Sort by original key order (key_0, key_1, key_2, ...)
            items.sort(key=lambda x: int(x[0].split("_")[1]))

        return items

    def _render_body(self) -> Panel:
        """Renders the main metrics table."""
        table = Table(title="API Key Metrics", expand=True)

        # Define columns
        table.add_column("Key ID", style="cyan", no_wrap=True)
        table.add_column("Status", justify="center")
        table.add_column("Total", justify="right")
        table.add_column("Success", justify="right", style="green")
        table.add_column("Failed", justify="right", style="red")
        table.add_column("Success Rate", justify="right")
        table.add_column("Tokens", justify="right", style="magenta")
        table.add_column("Last Error", style="yellow")

        # Get warning threshold from balancer
        warning_threshold = self.balancer.warning_success_rate * 100

        # Add rows for each key (sorted)
        for key_id, metrics in self._sort_metrics():
            # Calculate success rate first (needed for status determination)
            if metrics.total_requests > 0:
                success_rate = (
                    metrics.successful_requests / metrics.total_requests * 100
                )
                rate_str = f"{success_rate:.1f}%"
            else:
                success_rate = 100.0
                rate_str = "N/A"

            # Determine status - excluded takes priority
            if metrics.is_excluded:
                status = Text("🚫 EXCLUDED", style="bold white on red")
            elif success_rate < warning_threshold:
                status = Text("⚠ WARNING", style="bold yellow")
            else:
                status = Text("✓ OK", style="bold green")

            # Format last error
            if metrics.last_error and metrics.last_error_time:
                time_diff = datetime.now() - metrics.last_error_time
                seconds_ago = int(time_diff.total_seconds())
                error_str = f"{metrics.last_error} ({seconds_ago}s ago)"
            else:
                error_str = "-"

            # Format token count with thousands separator
            token_str = f"{metrics.total_tokens:,}" if metrics.total_tokens > 0 else "-"

            table.add_row(
                metrics.key_id,
                status,
                str(metrics.total_requests),
                str(metrics.successful_requests),
                str(metrics.failed_requests),
                rate_str,
                token_str,
                error_str,
            )

        return Panel(table, title="Key Status", border_style="green")

    def _render_footer(self) -> Panel:
        """Renders the dashboard footer with warnings."""
        footer_text = Text()

        # Check for excluded keys (highest priority)
        excluded_keys = [
            m.key_id for m in self.key_metrics.values() if m.is_excluded
        ]

        # Check for unhealthy keys
        unhealthy_keys = [
            m.key_id for m in self.key_metrics.values()
            if not m.is_healthy and not m.is_excluded
        ]

        if excluded_keys:
            footer_text.append("🚫 EXCLUDED: ", style="bold white on red")
            footer_text.append(
                f"{', '.join(excluded_keys)} (auto-excluded due to high failure rate)",
                style="red",
            )
        elif unhealthy_keys:
            footer_text.append("⚠ WARNING: ", style="bold red")
            footer_text.append(
                f"Keys with errors: {', '.join(unhealthy_keys)}",
                style="yellow",
            )
        else:
            footer_text.append("✓ All keys operational", style="bold green")

        footer_text.append(
            f" | Last update: {datetime.now().strftime('%H:%M:%S')}",
            style="dim",
        )

        return Panel(footer_text, style="bold white on blue")

    def _render_dashboard(self) -> Layout:
        """Renders the complete dashboard."""
        self._update_metrics()

        layout = self._build_layout()
        layout["header"].update(self._render_header())
        layout["body"].update(self._render_body())
        layout["footer"].update(self._render_footer())

        return layout

    def _display_loop(self) -> None:
        """Runs the dashboard display loop."""
        with Live(
            self._render_dashboard(),
            console=self.console,
            refresh_per_second=1 / self.refresh_rate,
            screen=True,
        ) as live:
            self._live = live
            while self.running:
                live.update(self._render_dashboard())
                time.sleep(self.refresh_rate)

    def start(self) -> None:
        """Starts the dashboard in a background thread."""
        if self.running:
            return

        self.running = True
        self._display_thread = threading.Thread(
            target=self._display_loop, daemon=True
        )
        self._display_thread.start()

    def stop(self) -> None:
        """Stops the dashboard and cleans up resources."""
        if not self.running:
            return

        self.running = False

        if self._display_thread:
            self._display_thread.join(timeout=2)

        if self._live:
            self._live.stop()

        self.console.clear()
