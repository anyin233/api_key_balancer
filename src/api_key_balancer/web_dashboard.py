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

                # Record current snapshot
                self._metrics_history[key_id].append(
                    (current_time, total_processed, total_failed)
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
            for timestamp, success, failed in history:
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

            # Calculate success rate
            success_rate = (
                (total_processed / total_requests * 100)
                if total_requests > 0
                else 0.0
            )

            # Determine status
            if total_failed > 0 and success_rate < 50:
                status = "error"
            elif total_failed > 0:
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

        .metrics-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 20px;
            margin-bottom: 20px;
        }

        .key-card {
            background: white;
            padding: 20px;
            border-radius: 10px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            position: relative;
            overflow: hidden;
        }

        .key-card::before {
            content: '';
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            height: 4px;
            background: #4CAF50;
        }

        .key-card.warning::before {
            background: #FF9800;
        }

        .key-card.error::before {
            background: #F44336;
        }

        .key-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 15px;
        }

        .key-id {
            font-family: 'Courier New', monospace;
            font-size: 16px;
            font-weight: bold;
            color: #333;
        }

        .status-badge {
            padding: 4px 12px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: bold;
            text-transform: uppercase;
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

        .metrics {
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 10px;
        }

        .metric {
            padding: 10px;
            background: #f5f5f5;
            border-radius: 5px;
        }

        .metric-label {
            font-size: 12px;
            color: #666;
            margin-bottom: 5px;
        }

        .metric-value {
            font-size: 20px;
            font-weight: bold;
            color: #333;
        }

        .metric-value.success {
            color: #4CAF50;
        }

        .metric-value.failed {
            color: #F44336;
        }

        .success-rate {
            grid-column: 1 / -1;
            margin-top: 10px;
        }

        .progress-bar {
            width: 100%;
            height: 8px;
            background: #e0e0e0;
            border-radius: 4px;
            overflow: hidden;
            margin-top: 5px;
        }

        .progress-fill {
            height: 100%;
            background: #4CAF50;
            transition: width 0.3s ease;
        }

        .progress-fill.warning {
            background: #FF9800;
        }

        .progress-fill.error {
            background: #F44336;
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
        }

        .alert.show {
            display: block;
        }

        .alert.error {
            background: #FFEBEE;
            border-left-color: #F44336;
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

        <div id="alert" class="alert">
            <strong>⚠️ Warning:</strong> <span id="alert-message"></span>
        </div>

        <div class="metrics-grid" id="metrics-grid">
            <!-- Key cards will be inserted here -->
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

            // Update timestamp
            const timestamp = new Date(data.timestamp);
            document.getElementById('last-update').textContent = timestamp.toLocaleTimeString();

            // Update key cards
            const grid = document.getElementById('metrics-grid');
            grid.innerHTML = '';

            const unhealthyKeys = [];

            Object.values(data.keys).forEach(key => {
                const card = createKeyCard(key);
                grid.appendChild(card);

                if (key.status === 'error') {
                    unhealthyKeys.push(key.key_id);
                }
            });

            // Update alert
            const alert = document.getElementById('alert');
            const alertMessage = document.getElementById('alert-message');

            if (unhealthyKeys.length > 0) {
                alertMessage.textContent = `Keys with high error rates: ${unhealthyKeys.join(', ')}`;
                alert.classList.add('show', 'error');
            } else {
                alert.classList.remove('show', 'error');
            }
        }

        function createKeyCard(key) {
            const card = document.createElement('div');
            card.className = `key-card ${key.status}`;

            const statusText = key.status === 'ok' ? '✓ OK' :
                             key.status === 'warning' ? '⚠ Warning' :
                             '⚠ Error';

            card.innerHTML = `
                <div class="key-header">
                    <div class="key-id">${key.key_id}</div>
                    <div class="status-badge ${key.status}">${statusText}</div>
                </div>
                <div class="metrics">
                    <div class="metric">
                        <div class="metric-label">Total Requests</div>
                        <div class="metric-value">${key.total_requests}</div>
                    </div>
                    <div class="metric">
                        <div class="metric-label">Success</div>
                        <div class="metric-value success">${key.successful_requests}</div>
                    </div>
                    <div class="metric">
                        <div class="metric-label">Failed</div>
                        <div class="metric-value failed">${key.failed_requests}</div>
                    </div>
                    <div class="metric">
                        <div class="metric-label">Success Rate</div>
                        <div class="metric-value">${key.success_rate}%</div>
                    </div>
                    <div class="success-rate">
                        <div class="progress-bar">
                            <div class="progress-fill ${key.status}" style="width: ${key.success_rate}%"></div>
                        </div>
                    </div>
                </div>
            `;

            return card;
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
