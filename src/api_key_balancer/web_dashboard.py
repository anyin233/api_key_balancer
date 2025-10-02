"""Web-based dashboard for monitoring API key balancer status.

Provides a real-time web interface to monitor API key metrics,
similar to the CLI dashboard but accessible via browser.
"""

from __future__ import annotations

import asyncio
import json
import threading
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Deque, Dict, List, Optional, Tuple

if TYPE_CHECKING:
    from .balancer import OpenAIAPIBalancer

try:
    from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
    from fastapi.responses import HTMLResponse
    from fastapi.staticfiles import StaticFiles
    import uvicorn
except ImportError:  # pragma: no cover
    # Web dashboard is an optional feature
    FastAPI = None  # type: ignore[misc,assignment]
    Query = None  # type: ignore[misc,assignment]
    WebSocket = None  # type: ignore[misc,assignment]
    WebSocketDisconnect = None  # type: ignore[misc,assignment]
    HTMLResponse = None  # type: ignore[misc,assignment]
    StaticFiles = None  # type: ignore[misc,assignment]
    uvicorn = None  # type: ignore[misc,assignment]


# Time window constants in seconds
TIME_WINDOWS = {
    "5m": 5 * 60,
    "10m": 10 * 60,
    "30m": 30 * 60,
    "1h": 60 * 60,
    "2h": 2 * 60 * 60,
    "5h": 5 * 60 * 60,
    "1d": 24 * 60 * 60,
}


class WebDashboard:
    """Web-based real-time dashboard for API key balancer monitoring."""

    def __init__(
        self,
        balancer: OpenAIAPIBalancer,
        host: str = "127.0.0.1",
        port: int = 8000,
        refresh_rate: float = 1.0,
    ) -> None:
        """Initializes the web dashboard for the given balancer.

        Args:
            balancer: The OpenAIAPIBalancer instance to monitor.
            host: Host address to bind the web server to.
            port: Port number for the web server.
            refresh_rate: Update frequency in seconds for WebSocket updates.

        Raises:
            ImportError: If FastAPI or uvicorn is not installed.
        """
        if FastAPI is None or uvicorn is None:
            raise ImportError(
                "Web dashboard requires 'fastapi' and 'uvicorn' libraries. "
                "Install with: uv add fastapi uvicorn[standard] websockets"
            )

        self.balancer = balancer
        self.host = host
        self.port = port
        self.refresh_rate = refresh_rate

        self.app = FastAPI(title="API Key Balancer Dashboard")
        self.active_connections: List[WebSocket] = []
        self.running = False
        self._server_thread: Optional[threading.Thread] = None
        self._broadcast_task: Optional[asyncio.Task] = None

        # Time-based metrics tracking: {key_id: deque[(timestamp, success, failed)]}
        self._metrics_history: Dict[str, Deque[Tuple[datetime, int, int]]] = {}
        self._history_lock = threading.Lock()

        self._setup_routes()

    def _setup_routes(self) -> None:
        """Configure FastAPI routes."""

        @self.app.get("/", response_class=HTMLResponse)
        async def get_dashboard() -> str:
            """Serve the dashboard HTML page."""
            return self._get_dashboard_html()

        @self.app.get("/api/stats")
        async def get_stats(
            time_window: str = Query(default="all", description="Time window for metrics"),
            sort_by: str = Query(default="default", description="Sort order for keys")
        ) -> Dict[str, Any]:
            """Get current balancer statistics with optional time window filtering and sorting."""
            return self._get_enhanced_stats(time_window=time_window, sort_by=sort_by)

        @self.app.post("/api/exclusion/restore/{key_index}")
        async def restore_key(key_index: int) -> Dict[str, Any]:
            """Restore a specific excluded API key by index."""
            if key_index < 0 or key_index >= len(self.balancer.api_keys):
                return {"success": False, "error": "Invalid key index"}

            api_key = self.balancer.api_keys[key_index]
            success = self.balancer.restore_excluded_key(api_key)

            if success:
                return {
                    "success": True,
                    "message": f"Key {key_index} restored successfully",
                    "key_index": key_index
                }
            else:
                return {
                    "success": False,
                    "error": "Key is not currently excluded"
                }

        @self.app.post("/api/exclusion/restore-all")
        async def restore_all_keys() -> Dict[str, Any]:
            """Restore all excluded API keys."""
            count = self.balancer.restore_all_excluded_keys()
            return {
                "success": True,
                "message": f"Restored {count} key(s)",
                "count": count
            }

        @self.app.websocket("/ws")
        async def websocket_endpoint(websocket: WebSocket) -> None:
            """WebSocket endpoint for real-time updates."""
            await websocket.accept()
            self.active_connections.append(websocket)
            try:
                while True:
                    # Keep connection alive and wait for client messages
                    await websocket.receive_text()
            except WebSocketDisconnect:
                self.active_connections.remove(websocket)

    def _mask_key(self, api_key: str) -> str:
        """Masks an API key for secure display."""
        if len(api_key) <= 8:
            return "***"
        return f"{api_key[:4]}...{api_key[-4:]}"

    def _update_metrics_history(self) -> None:
        """Update metrics history with current statistics."""
        stats = self.balancer.get_statistics()
        current_time = datetime.now()

        with self._history_lock:
            for idx, api_key in enumerate(self.balancer.api_keys):
                key_id = f"key_{idx}"

                # Initialize history for new keys
                if key_id not in self._metrics_history:
                    self._metrics_history[key_id] = deque(maxlen=10000)

                # Find workers for this key
                key_workers = [
                    w for w in stats["workers"]
                    if w.get("api_key") == api_key or
                       any(worker.api_key == api_key
                           for worker in self.balancer.workers
                           if worker.thread_id == w["thread_id"])
                ]

                total_processed = sum(w["processed"] for w in key_workers)
                total_failed = sum(w["failed"] for w in key_workers)
                prompt_tokens = sum(w.get("prompt_tokens", 0) for w in key_workers)
                completion_tokens = sum(w.get("completion_tokens", 0) for w in key_workers)
                total_tokens = sum(w.get("total_tokens", 0) for w in key_workers)

                # Record current snapshot (extended with tokens)
                self._metrics_history[key_id].append(
                    (current_time, total_processed, total_failed, prompt_tokens, completion_tokens, total_tokens)
                )

    def _calculate_windowed_metrics(
        self, key_id: str, window_seconds: Optional[float]
    ) -> Tuple[int, int, int]:
        """Calculate metrics within the specified time window.

        Args:
            key_id: The key identifier.
            window_seconds: Time window in seconds, or None for all time.

        Returns:
            Tuple of (total_requests, successful_requests, failed_requests)
        """
        with self._history_lock:
            if key_id not in self._metrics_history or not self._metrics_history[key_id]:
                return (0, 0, 0)

            history = self._metrics_history[key_id]

            if window_seconds is None:
                # Use latest snapshot for "all time"
                latest = history[-1]
                return (latest[1] + latest[2], latest[1], latest[2])

            # Find metrics within the time window
            cutoff_time = datetime.now() - timedelta(seconds=window_seconds)

            # Get the earliest point in the window (or first available)
            start_metrics = None
            for timestamp, success, failed, prompt_tok, completion_tok, total_tok in history:
                if timestamp >= cutoff_time:
                    start_metrics = (success, failed)
                    break

            if start_metrics is None:
                # All data is within window, use first point
                if history:
                    start_metrics = (history[0][1], history[0][2])
                else:
                    return (0, 0, 0)

            # Get latest metrics
            end_metrics = (history[-1][1], history[-1][2])

            # Calculate delta
            success_delta = max(0, end_metrics[0] - start_metrics[0])
            failed_delta = max(0, end_metrics[1] - start_metrics[1])
            total_delta = success_delta + failed_delta

            return (total_delta, success_delta, failed_delta)

    def _sort_key_metrics(
        self, key_metrics: Dict[str, Dict[str, Any]], sort_by: str
    ) -> Dict[str, Dict[str, Any]]:
        """Sort key metrics based on the specified criteria.

        Args:
            key_metrics: Dictionary of key metrics.
            sort_by: Sort order ("default", "total", "success", "failed", "success_rate").

        Returns:
            Sorted dictionary of key metrics.
        """
        items = list(key_metrics.items())

        if sort_by == "total":
            # Sort by total requests (descending)
            items.sort(key=lambda x: x[1]["total_requests"], reverse=True)
        elif sort_by == "success":
            # Sort by successful requests (descending)
            items.sort(key=lambda x: x[1]["successful_requests"], reverse=True)
        elif sort_by == "failed":
            # Sort by failed requests (descending)
            items.sort(key=lambda x: x[1]["failed_requests"], reverse=True)
        elif sort_by == "success_rate":
            # Sort by success rate (descending)
            items.sort(key=lambda x: x[1]["success_rate"], reverse=True)
        else:  # default
            # Sort by original key order (key_0, key_1, key_2, ...)
            items.sort(key=lambda x: int(x[0].split("_")[1]))

        # Return as ordered dictionary
        return dict(items)

    def _get_enhanced_stats(
        self, time_window: str = "all", sort_by: str = "default"
    ) -> Dict[str, Any]:
        """Get enhanced statistics with per-key metrics.

        Args:
            time_window: Time window for metrics ("5m", "10m", "30m", "1h", "2h", "5h", "1d", or "all")
            sort_by: Sort order for keys ("default", "total", "success", "failed", "success_rate")
        """
        # Update history before calculating stats
        self._update_metrics_history()

        stats = self.balancer.get_statistics()

        # Determine window in seconds
        window_seconds = TIME_WINDOWS.get(time_window) if time_window != "all" else None

        # Group workers by API key
        key_metrics: Dict[str, Dict[str, Any]] = {}
        for idx, api_key in enumerate(self.balancer.api_keys):
            masked_key = self._mask_key(api_key)
            key_id = f"key_{idx}"

            # Calculate metrics based on time window
            total_requests, total_processed, total_failed = self._calculate_windowed_metrics(
                key_id, window_seconds
            )

            # Get token statistics for this key
            key_workers = [
                w for w in stats["workers"]
                if any(worker.api_key == api_key
                       for worker in self.balancer.workers
                       if worker.thread_id == w["thread_id"])
            ]
            prompt_tokens = sum(w.get("prompt_tokens", 0) for w in key_workers)
            completion_tokens = sum(w.get("completion_tokens", 0) for w in key_workers)
            total_tokens_used = sum(w.get("total_tokens", 0) for w in key_workers)

            # Calculate success rate
            success_rate = (
                (total_processed / total_requests * 100)
                if total_requests > 0
                else 0.0
            )

            # Check if key is excluded
            is_excluded = api_key in stats.get("auto_exclusion", {}).get("excluded_keys", [])

            # Get warning threshold (default 90% if not configured)
            warning_threshold = stats.get("auto_exclusion", {}).get("warning_success_rate", 0.9) * 100

            # Determine status - excluded takes priority
            if is_excluded:
                status = "excluded"
            elif success_rate < warning_threshold:
                status = "warning"
            else:
                status = "ok"

            key_metrics[key_id] = {
                "key_id": masked_key,
                "status": status,
                "total_requests": total_requests,
                "successful_requests": total_processed,
                "failed_requests": total_failed,
                "success_rate": round(success_rate, 1),
                "is_excluded": is_excluded,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens_used,
            }

        # Sort key metrics
        key_metrics = self._sort_key_metrics(key_metrics, sort_by)

        return {
            "summary": {
                "total_requests": stats["total_requests"],
                "pending_requests": stats["pending_requests"],
                "completed_results": stats["completed_results"],
                "retry_requests": stats["retry_requests"],
                "worker_count": len(stats["workers"]),
            },
            "keys": key_metrics,
            "auto_exclusion": stats.get("auto_exclusion", {
                "enabled": False,
                "excluded_keys": [],
                "excluded_count": 0,
                "threshold": 0.8,
                "time_window": 600,
            }),
            "timestamp": datetime.now().isoformat(),
            "time_window": time_window,
            "sort_by": sort_by,
        }

    def _get_dashboard_html(self) -> str:
        """Generate the dashboard HTML page."""
        return """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>API Key Balancer Dashboard</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }

        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif;
            background: linear-gradient(135deg, #1e3c72 0%, #2a5298 100%);
            color: #333;
            padding: 20px;
            min-height: 100vh;
        }

        .container {
            max-width: 1200px;
            margin: 0 auto;
        }

        .header {
            background: white;
            padding: 20px 30px;
            border-radius: 10px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            margin-bottom: 20px;
        }

        .header h1 {
            color: #1e3c72;
            margin-bottom: 15px;
            font-size: 28px;
        }

        .header-controls {
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 20px;
            margin-bottom: 15px;
        }

        .time-window-selector,
        .sort-selector {
            display: flex;
            gap: 10px;
            align-items: center;
        }

        .time-window-selector label,
        .sort-selector label {
            font-weight: 500;
            color: #555;
        }

        .time-window-selector select,
        .sort-selector select {
            padding: 8px 12px;
            border: 2px solid #e0e0e0;
            border-radius: 5px;
            background: white;
            font-size: 14px;
            cursor: pointer;
            transition: border-color 0.3s;
        }

        .time-window-selector select:hover,
        .sort-selector select:hover {
            border-color: #1e3c72;
        }

        .time-window-selector select:focus,
        .sort-selector select:focus {
            outline: none;
            border-color: #1e3c72;
        }

        .header-stats {
            display: flex;
            gap: 30px;
            flex-wrap: wrap;
            font-size: 14px;
            color: #666;
        }

        .header-stats span {
            display: flex;
            align-items: center;
            gap: 5px;
        }

        .header-stats strong {
            color: #333;
            font-size: 18px;
        }

        .keys-table-container {
            background: white;
            padding: 20px;
            border-radius: 10px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            margin-bottom: 20px;
            overflow-x: auto;
        }

        .keys-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 14px;
        }

        .keys-table thead {
            background: #f5f5f5;
        }

        .keys-table th {
            padding: 12px 16px;
            text-align: left;
            font-weight: 600;
            color: #333;
            border-bottom: 2px solid #e0e0e0;
        }

        .keys-table th.text-center {
            text-align: center;
        }

        .keys-table th.text-right {
            text-align: right;
        }

        .keys-table td {
            padding: 12px 16px;
            border-bottom: 1px solid #f0f0f0;
        }

        .keys-table td.text-center {
            text-align: center;
        }

        .keys-table td.text-right {
            text-align: right;
        }

        .keys-table tbody tr:hover {
            background: #fafafa;
        }

        .keys-table tbody tr.excluded {
            opacity: 0.6;
            background: #f5f5f5;
        }

        .key-id {
            font-family: 'Courier New', monospace;
            font-weight: 600;
            color: #333;
        }

        .status-badge {
            display: inline-block;
            padding: 4px 12px;
            border-radius: 12px;
            font-size: 11px;
            font-weight: bold;
            text-transform: uppercase;
            white-space: nowrap;
        }

        .status-badge.ok {
            background: #E8F5E9;
            color: #4CAF50;
        }

        .status-badge.warning {
            background: #FFF3E0;
            color: #FF9800;
        }

        .status-badge.error {
            background: #FFEBEE;
            color: #F44336;
        }

        .status-badge.excluded {
            background: #F5F5F5;
            color: #616161;
        }

        .metric-value {
            font-weight: 500;
        }

        .metric-value.success {
            color: #4CAF50;
        }

        .metric-value.failed {
            color: #F44336;
        }

        .footer {
            background: white;
            padding: 15px 30px;
            border-radius: 10px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            text-align: center;
            font-size: 14px;
            color: #666;
        }

        .connection-status {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            margin-right: 20px;
        }

        .status-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #4CAF50;
            animation: pulse 2s infinite;
        }

        .status-dot.disconnected {
            background: #F44336;
            animation: none;
        }

        @keyframes pulse {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.5; }
        }

        .alert {
            background: #FFF3E0;
            border-left: 4px solid #FF9800;
            padding: 15px 20px;
            border-radius: 5px;
            margin-bottom: 20px;
            display: none;
            position: relative;
            animation: slideIn 0.3s ease-out;
        }

        .alert.show {
            display: block;
        }

        .alert.error {
            background: #FFEBEE;
            border-left-color: #F44336;
        }

        .alert-close {
            position: absolute;
            top: 50%;
            right: 15px;
            transform: translateY(-50%);
            background: none;
            border: none;
            font-size: 20px;
            color: #666;
            cursor: pointer;
            padding: 0;
            width: 24px;
            height: 24px;
            display: flex;
            align-items: center;
            justify-content: center;
            border-radius: 50%;
            transition: all 0.2s;
        }

        .alert-close:hover {
            background: rgba(0,0,0,0.1);
            color: #333;
        }

        @keyframes slideIn {
            from {
                opacity: 0;
                transform: translateY(-10px);
            }
            to {
                opacity: 1;
                transform: translateY(0);
            }
        }

        .exclusion-config {
            background: white;
            padding: 20px 30px;
            border-radius: 10px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            margin-bottom: 20px;
        }

        .exclusion-config h3 {
            color: #1e3c72;
            margin-bottom: 15px;
            font-size: 18px;
        }

        .exclusion-info {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 15px;
            padding: 15px;
            background: #f5f5f5;
            border-radius: 5px;
        }

        .exclusion-info-item {
            display: flex;
            flex-direction: column;
        }

        .exclusion-info-label {
            font-size: 12px;
            color: #666;
            margin-bottom: 5px;
        }

        .exclusion-info-value {
            font-size: 16px;
            font-weight: bold;
            color: #333;
        }

        .exclusion-info-value.enabled {
            color: #4CAF50;
        }

        .exclusion-info-value.disabled {
            color: #9E9E9E;
        }

        .btn {
            padding: 8px 16px;
            border: none;
            border-radius: 5px;
            font-size: 14px;
            font-weight: 500;
            cursor: pointer;
            transition: all 0.3s;
        }

        .btn:hover {
            transform: translateY(-1px);
            box-shadow: 0 2px 8px rgba(0,0,0,0.2);
        }

        .btn:active {
            transform: translateY(0);
        }

        .btn-primary {
            background: #1e3c72;
            color: white;
        }

        .btn-primary:hover {
            background: #2a5298;
        }

        .btn-success {
            background: #4CAF50;
            color: white;
        }

        .btn-success:hover {
            background: #45a049;
        }

        .btn-small {
            padding: 4px 12px;
            font-size: 12px;
        }

        .restore-all-button {
            margin-top: 10px;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🔑 API Key Balancer Dashboard</h1>
            <div class="header-controls">
                <div style="display: flex; gap: 20px; flex-wrap: wrap;">
                    <div class="time-window-selector">
                        <label for="time-window">⏱️ Time Window:</label>
                        <select id="time-window">
                            <option value="all">All Time</option>
                            <option value="5m">Last 5 Minutes</option>
                            <option value="10m">Last 10 Minutes</option>
                            <option value="30m">Last 30 Minutes</option>
                            <option value="1h" selected>Last 1 Hour</option>
                            <option value="2h">Last 2 Hours</option>
                            <option value="5h">Last 5 Hours</option>
                            <option value="1d">Last 1 Day</option>
                        </select>
                    </div>
                    <div class="sort-selector">
                        <label for="sort-by">🔀 Sort By:</label>
                        <select id="sort-by">
                            <option value="default" selected>Default Order</option>
                            <option value="total">Total Requests</option>
                            <option value="success">Successful Requests</option>
                            <option value="failed">Failed Requests</option>
                            <option value="success_rate">Success Rate</option>
                        </select>
                    </div>
                </div>
                <div class="header-stats">
                    <span>Total Requests: <strong id="total-requests">0</strong></span>
                    <span>Workers: <strong id="worker-count">0</strong></span>
                    <span>Pending: <strong id="pending-requests">0</strong></span>
                    <span>Completed: <strong id="completed-results">0</strong></span>
                </div>
            </div>
        </div>

        <div class="exclusion-config">
            <h3>⚙️ Auto-Exclusion Configuration</h3>
            <div class="exclusion-info">
                <div class="exclusion-info-item">
                    <span class="exclusion-info-label">Status</span>
                    <span class="exclusion-info-value" id="exclusion-enabled">Disabled</span>
                </div>
                <div class="exclusion-info-item">
                    <span class="exclusion-info-label">Warning Threshold</span>
                    <span class="exclusion-info-value" id="warning-threshold">90%</span>
                </div>
                <div class="exclusion-info-item">
                    <span class="exclusion-info-label">Exclusion Threshold</span>
                    <span class="exclusion-info-value" id="exclusion-threshold">-</span>
                </div>
                <div class="exclusion-info-item">
                    <span class="exclusion-info-label">Time Window</span>
                    <span class="exclusion-info-value" id="exclusion-window">-</span>
                </div>
                <div class="exclusion-info-item">
                    <span class="exclusion-info-label">Excluded Keys</span>
                    <span class="exclusion-info-value" id="exclusion-count">0</span>
                </div>
            </div>
            <button id="restore-all-btn" class="btn btn-success restore-all-button" style="display: none;" onclick="restoreAllKeys()">
                🔄 Restore All Excluded Keys
            </button>
        </div>

        <div id="alert" class="alert">
            <strong>⚠️ Warning:</strong> <span id="alert-message"></span>
            <button class="alert-close" onclick="closeAlert()" title="Close">&times;</button>
        </div>

        <div class="keys-table-container">
            <table class="keys-table">
                <thead>
                    <tr>
                        <th>API Key</th>
                        <th class="text-center">Status</th>
                        <th class="text-right">Total</th>
                        <th class="text-right">Success</th>
                        <th class="text-right">Failed</th>
                        <th class="text-right">Success Rate</th>
                        <th class="text-right">Tokens (In/Out/Total)</th>
                        <th class="text-center">Actions</th>
                    </tr>
                </thead>
                <tbody id="keys-table-body">
                    <!-- Key rows will be inserted here -->
                </tbody>
            </table>
        </div>

        <div class="footer">
            <span class="connection-status">
                <span class="status-dot" id="status-dot"></span>
                <span id="connection-status">Connected</span>
            </span>
            <span>Last update: <span id="last-update">-</span></span>
        </div>
    </div>

    <script>
        let ws = null;
        let reconnectInterval = null;
        let alertTimeout = null;
        let previousExcludedKeys = new Set();
        let previousUnhealthyKeys = new Set();

        function closeAlert() {
            const alert = document.getElementById('alert');
            alert.classList.remove('show', 'error');
            if (alertTimeout) {
                clearTimeout(alertTimeout);
                alertTimeout = null;
            }
        }

        function showAlert(message, isError = false) {
            const alert = document.getElementById('alert');
            const alertMessage = document.getElementById('alert-message');

            alertMessage.textContent = message;
            alert.classList.add('show');
            if (isError) {
                alert.classList.add('error');
            } else {
                alert.classList.remove('error');
            }

            // Clear existing timeout
            if (alertTimeout) {
                clearTimeout(alertTimeout);
            }

            // Auto-hide after 5 seconds
            alertTimeout = setTimeout(() => {
                alert.classList.remove('show', 'error');
                alertTimeout = null;
            }, 5000);
        }

        function connectWebSocket() {
            const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
            ws = new WebSocket(`${protocol}//${window.location.host}/ws`);

            ws.onopen = () => {
                console.log('WebSocket connected');
                updateConnectionStatus(true);
                if (reconnectInterval) {
                    clearInterval(reconnectInterval);
                    reconnectInterval = null;
                }
                startPolling();
            };

            ws.onclose = () => {
                console.log('WebSocket disconnected');
                updateConnectionStatus(false);
                if (!reconnectInterval) {
                    reconnectInterval = setInterval(() => {
                        console.log('Attempting to reconnect...');
                        connectWebSocket();
                    }, 3000);
                }
            };

            ws.onerror = (error) => {
                console.error('WebSocket error:', error);
            };
        }

        function updateConnectionStatus(connected) {
            const statusDot = document.getElementById('status-dot');
            const statusText = document.getElementById('connection-status');

            if (connected) {
                statusDot.classList.remove('disconnected');
                statusText.textContent = 'Connected';
            } else {
                statusDot.classList.add('disconnected');
                statusText.textContent = 'Disconnected';
            }
        }

        let currentTimeWindow = '1h';
        let currentSortBy = 'default';

        async function fetchStats() {
            try {
                const response = await fetch(`/api/stats?time_window=${currentTimeWindow}&sort_by=${currentSortBy}`);
                const data = await response.json();
                updateDashboard(data);
            } catch (error) {
                console.error('Failed to fetch stats:', error);
            }
        }

        function updateDashboard(data) {
            // Update header stats
            document.getElementById('total-requests').textContent = data.summary.total_requests;
            document.getElementById('worker-count').textContent = data.summary.worker_count;
            document.getElementById('pending-requests').textContent = data.summary.pending_requests;
            document.getElementById('completed-results').textContent = data.summary.completed_results;

            // Update exclusion configuration
            const exclusion = data.auto_exclusion || {};
            const enabledEl = document.getElementById('exclusion-enabled');
            enabledEl.textContent = exclusion.enabled ? 'Enabled' : 'Disabled';
            enabledEl.className = 'exclusion-info-value ' + (exclusion.enabled ? 'enabled' : 'disabled');

            // Update warning threshold (always shown)
            const warningRate = exclusion.warning_success_rate || 0.9;
            document.getElementById('warning-threshold').textContent = `${(warningRate * 100).toFixed(0)}%`;

            document.getElementById('exclusion-threshold').textContent =
                exclusion.enabled ? `${(exclusion.threshold * 100).toFixed(0)}%` : '-';
            document.getElementById('exclusion-window').textContent =
                exclusion.enabled ? `${exclusion.time_window}s` : '-';
            document.getElementById('exclusion-count').textContent = exclusion.excluded_count || 0;

            // Show/hide restore all button
            const restoreAllBtn = document.getElementById('restore-all-btn');
            if (exclusion.excluded_count > 0) {
                restoreAllBtn.style.display = 'block';
            } else {
                restoreAllBtn.style.display = 'none';
            }

            // Update timestamp
            const timestamp = new Date(data.timestamp);
            document.getElementById('last-update').textContent = timestamp.toLocaleTimeString();

            // Update key table
            const tbody = document.getElementById('keys-table-body');
            tbody.innerHTML = '';

            const unhealthyKeys = [];
            const excludedKeys = [];

            Object.values(data.keys).forEach(key => {
                const row = createKeyRow(key, data.keys);
                tbody.appendChild(row);

                if (key.status === 'excluded') {
                    excludedKeys.push(key.key_id);
                } else if (key.status === 'error') {
                    unhealthyKeys.push(key.key_id);
                }
            });

            // Update alert (only show when NEW issues appear)
            const currentExcludedSet = new Set(excludedKeys);
            const currentUnhealthySet = new Set(unhealthyKeys);

            // Check for newly excluded keys
            const newlyExcluded = excludedKeys.filter(key => !previousExcludedKeys.has(key));

            if (newlyExcluded.length > 0) {
                // New key(s) were just excluded
                const message = `Excluded keys (high failure rate): ${excludedKeys.join(', ')}`;
                showAlert(message, true);
            } else if (excludedKeys.length > 0 && previousExcludedKeys.size === 0) {
                // First time seeing excluded keys (on page load)
                const message = `Excluded keys (high failure rate): ${excludedKeys.join(', ')}`;
                showAlert(message, true);
            } else if (excludedKeys.length === 0 && previousExcludedKeys.size > 0) {
                // All excluded keys were restored, close alert
                closeAlert();
            }

            // Check for newly unhealthy keys (only if no excluded keys to show)
            if (excludedKeys.length === 0) {
                const newlyUnhealthy = unhealthyKeys.filter(key => !previousUnhealthyKeys.has(key));

                if (newlyUnhealthy.length > 0) {
                    const message = `Keys with high error rates: ${unhealthyKeys.join(', ')}`;
                    showAlert(message, false);
                } else if (unhealthyKeys.length > 0 && previousUnhealthyKeys.size === 0) {
                    // First time seeing unhealthy keys
                    const message = `Keys with high error rates: ${unhealthyKeys.join(', ')}`;
                    showAlert(message, false);
                } else if (unhealthyKeys.length === 0 && previousUnhealthyKeys.size > 0) {
                    // All unhealthy keys recovered
                    closeAlert();
                }
            }

            // Update previous state
            previousExcludedKeys = currentExcludedSet;
            previousUnhealthyKeys = currentUnhealthySet;
        }

        function createKeyRow(key, allKeys) {
            const row = document.createElement('tr');
            if (key.status === 'excluded') {
                row.className = 'excluded';
            }

            const statusText = key.status === 'excluded' ? '🚫 EXCLUDED' :
                             key.status === 'ok' ? '✓ OK' :
                             key.status === 'warning' ? '⚠ Warning' :
                             '⚠ Error';

            // Extract key index from key_id
            let keyIndex = -1;
            const keysArray = Object.keys(allKeys);
            for (let i = 0; i < keysArray.length; i++) {
                if (allKeys[keysArray[i]].key_id === key.key_id) {
                    keyIndex = parseInt(keysArray[i].split('_')[1]);
                    break;
                }
            }

            const restoreButton = key.status === 'excluded' && keyIndex >= 0 ?
                `<button class="btn btn-success btn-small" onclick="restoreKey(${keyIndex})">
                    🔄 Restore
                </button>` : '-';

            // Format token display
            const promptTokens = key.prompt_tokens || 0;
            const completionTokens = key.completion_tokens || 0;
            const totalTokens = key.total_tokens || 0;
            const tokenDisplay = `${promptTokens.toLocaleString()} / ${completionTokens.toLocaleString()} / ${totalTokens.toLocaleString()}`;

            row.innerHTML = `
                <td><span class="key-id">${key.key_id}</span></td>
                <td class="text-center">
                    <span class="status-badge ${key.status}">${statusText}</span>
                </td>
                <td class="text-right">${key.total_requests}</td>
                <td class="text-right">
                    <span class="metric-value success">${key.successful_requests}</span>
                </td>
                <td class="text-right">
                    <span class="metric-value failed">${key.failed_requests}</span>
                </td>
                <td class="text-right">${key.success_rate}%</td>
                <td class="text-right" style="font-family: monospace; font-size: 12px;">${tokenDisplay}</td>
                <td class="text-center">${restoreButton}</td>
            `;

            return row;
        }

        let pollingInterval = null;

        function startPolling() {
            if (pollingInterval) {
                clearInterval(pollingInterval);
            }
            fetchStats(); // Initial fetch
            pollingInterval = setInterval(fetchStats, 1000); // Poll every second
        }

        // Time window selector change handler
        document.getElementById('time-window').addEventListener('change', (event) => {
            currentTimeWindow = event.target.value;
            fetchStats(); // Immediately fetch with new window
        });

        // Sort by selector change handler
        document.getElementById('sort-by').addEventListener('change', (event) => {
            currentSortBy = event.target.value;
            fetchStats(); // Immediately fetch with new sort order
        });

        // Restore a specific key
        async function restoreKey(keyIndex) {
            if (!confirm(`Are you sure you want to restore key ${keyIndex}? This will clear its failure history and re-enable monitoring.`)) {
                return;
            }

            try {
                const response = await fetch(`/api/exclusion/restore/${keyIndex}`, {
                    method: 'POST',
                });
                const result = await response.json();

                if (result.success) {
                    console.log(`Key ${keyIndex} restored successfully`);
                    // Immediately refresh stats to show the change
                    fetchStats();
                } else {
                    alert(`Failed to restore key: ${result.error}`);
                }
            } catch (error) {
                console.error('Failed to restore key:', error);
                alert('Failed to restore key. See console for details.');
            }
        }

        // Restore all excluded keys
        async function restoreAllKeys() {
            if (!confirm('Are you sure you want to restore ALL excluded keys? This will clear their failure histories and re-enable monitoring.')) {
                return;
            }

            try {
                const response = await fetch('/api/exclusion/restore-all', {
                    method: 'POST',
                });
                const result = await response.json();

                if (result.success) {
                    console.log(`Restored ${result.count} key(s)`);
                    // Immediately refresh stats to show the change
                    fetchStats();
                } else {
                    alert('Failed to restore keys');
                }
            } catch (error) {
                console.error('Failed to restore keys:', error);
                alert('Failed to restore keys. See console for details.');
            }
        }

        // Initialize
        connectWebSocket();
    </script>
</body>
</html>
"""

    async def _broadcast_stats(self) -> None:
        """Broadcast statistics to all connected WebSocket clients."""
        while self.running:
            if self.active_connections:
                stats = self._get_enhanced_stats()
                message = json.dumps(stats)

                # Send to all connected clients
                disconnected = []
                for connection in self.active_connections:
                    try:
                        await connection.send_text(message)
                    except Exception:
                        disconnected.append(connection)

                # Remove disconnected clients
                for connection in disconnected:
                    self.active_connections.remove(connection)

            await asyncio.sleep(self.refresh_rate)

    def _run_server(self) -> None:
        """Run the FastAPI server in a separate thread."""
        uvicorn.run(
            self.app,
            host=self.host,
            port=self.port,
            log_level="warning",
            access_log=False,
        )

    def start(self) -> None:
        """Start the web dashboard server."""
        if self.running:
            return

        self.running = True
        self._server_thread = threading.Thread(
            target=self._run_server,
            daemon=True,
        )
        self._server_thread.start()

        print(f"\n🌐 Web dashboard started at http://{self.host}:{self.port}")
        print("   Press Ctrl+C to stop\n")

    def stop(self) -> None:
        """Stop the web dashboard server."""
        if not self.running:
            return

        self.running = False
        self.active_connections.clear()

        print("\n🛑 Web dashboard stopped")
