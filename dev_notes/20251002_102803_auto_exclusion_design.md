# API Key Auto-Exclusion Feature Design

**Date:** 2025-10-02
**Version:** 1.0
**Status:** Implementation

## 1. Overview

This document describes the design and implementation of an automatic API key exclusion mechanism for the `api_key_balancer` project. The feature will automatically and permanently exclude API keys that exhibit high failure rates within a configurable time window.

### Goals

- Automatically detect and exclude unhealthy API keys based on failure rate
- Provide configurable thresholds for failure detection
- Display exclusion status in both CLI (TUI) and Web dashboards
- Allow users to configure exclusion parameters at initialization and runtime
- Maintain exclusion state across application restarts (optional future enhancement)

### Non-Goals (Future Enhancements)

- Automatic re-inclusion of excluded keys after a cooling-off period
- Persistent storage of exclusion state across restarts
- Manual exclusion/inclusion via UI controls

## 2. Core Design

### 2.1 Architecture

The auto-exclusion mechanism consists of three main components:

```
┌─────────────────────────────────────────────────────────────┐
│                   OpenAIAPIBalancer                         │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  Exclusion Manager                                   │  │
│  │  - Tracks failure metrics per key                    │  │
│  │  - Evaluates exclusion criteria                      │  │
│  │  - Maintains excluded_keys set                       │  │
│  └──────────────────────────────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  Worker Thread Pool                                  │  │
│  │  - Skips workers with excluded API keys              │  │
│  └──────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
         │                                   │
         ▼                                   ▼
┌─────────────────┐               ┌─────────────────┐
│  CLI Dashboard  │               │  Web Dashboard  │
│  - Show status  │               │  - Show status  │
│  - Mark excluded│               │  - Config panel │
└─────────────────┘               └─────────────────┘
```

### 2.2 Exclusion Criteria

An API key will be excluded when:

1. **Time Window Check**: Within the last `exclusion_time_window` seconds
2. **Minimum Requests**: At least `min_requests_for_exclusion` requests processed
3. **Failure Rate**: Failure rate ≥ `failure_rate_threshold`

**Formula:**
```
failure_rate = failed_requests / (successful_requests + failed_requests)
if failure_rate >= failure_rate_threshold:
    exclude_key()
```

### 2.3 Configuration Parameters

New parameters for `OpenAIAPIBalancer.__init__()`:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `enable_auto_exclusion` | `bool` | `False` | Enable/disable auto-exclusion |
| `failure_rate_threshold` | `float` | `0.8` | Failure rate threshold (0.0-1.0) |
| `exclusion_time_window` | `int` | `600` | Time window in seconds (default: 10 min) |
| `min_requests_for_exclusion` | `int` | `10` | Minimum requests before exclusion |

## 3. Implementation Details

### 3.1 Balancer Core (`balancer.py`)

#### New Attributes

```python
class OpenAIAPIBalancer:
    def __init__(self, ...):
        # Exclusion configuration
        self.enable_auto_exclusion = enable_auto_exclusion
        self.failure_rate_threshold = failure_rate_threshold
        self.exclusion_time_window = exclusion_time_window
        self.min_requests_for_exclusion = min_requests_for_exclusion

        # Exclusion state
        self.excluded_keys: Set[str] = set()
        self.exclusion_lock = threading.Lock()

        # Metrics history: {key: deque[(timestamp, success, failed)]}
        self._metrics_history: Dict[str, Deque[Tuple[datetime, int, int]]] = {}
```

#### New Methods

```python
def _update_exclusion_metrics(self) -> None:
    """Update metrics history for exclusion evaluation."""

def _evaluate_exclusions(self) -> None:
    """Check if any keys should be excluded based on criteria."""

def _exclude_key(self, api_key: str) -> None:
    """Mark an API key as excluded."""

def _calculate_windowed_failure_rate(self, api_key: str) -> Tuple[float, int, int]:
    """Calculate failure rate within the exclusion time window."""

def is_key_excluded(self, api_key: str) -> bool:
    """Check if an API key is excluded."""
```

#### Modified Methods

- `_create_workers()`: Skip creating workers for excluded keys (future)
- `submit_request()`: Check exclusion before dispatching
- `get_statistics()`: Include exclusion information

### 3.2 Exclusion Evaluation Loop

A background thread will periodically evaluate exclusion criteria:

```python
def _exclusion_evaluator_loop(self) -> None:
    """Periodically evaluate exclusion criteria."""
    while self.running:
        if self.enable_auto_exclusion:
            self._update_exclusion_metrics()
            self._evaluate_exclusions()
        time.sleep(5)  # Check every 5 seconds
```

### 3.3 CLI Dashboard (`dashboard.py`)

#### Updates

- Display excluded keys with a distinct marker (e.g., "🚫 EXCLUDED")
- Show exclusion count in header
- Add exclusion information to footer alerts

#### Modified Methods

```python
def _render_body(self) -> Panel:
    # Add exclusion status column
    # Mark excluded keys with special styling
```

### 3.4 Web Dashboard (`web_dashboard.py`)

#### New UI Section: Exclusion Configuration Panel

```html
<!-- Separate from visualization time window -->
<div class="exclusion-config-panel">
    <h3>Auto-Exclusion Settings</h3>
    <label>Enable Auto-Exclusion: <input type="checkbox" id="enable-exclusion"></label>
    <label>Failure Rate Threshold: <input type="number" id="threshold" min="0" max="1" step="0.05"></label>
    <label>Time Window (seconds): <input type="number" id="window" min="60" max="3600"></label>
    <label>Min Requests: <input type="number" id="min-requests" min="1" max="100"></label>
</div>

<div class="excluded-keys-list">
    <h3>Excluded Keys</h3>
    <ul id="excluded-keys"></ul>
</div>
```

#### New API Endpoints

- `GET /api/exclusion/config`: Get current exclusion configuration
- `POST /api/exclusion/config`: Update exclusion configuration (future)
- `GET /api/exclusion/status`: Get list of excluded keys

## 4. Data Flow

### Exclusion Decision Flow

```
1. Worker completes request (success or failure)
   ↓
2. Metrics updated in worker statistics
   ↓
3. Exclusion evaluator wakes up (every 5s)
   ↓
4. For each API key:
   a. Calculate windowed metrics
   b. Check: enough requests?
   c. Check: failure rate > threshold?
   d. If yes: add to excluded_keys set
   ↓
5. Excluded keys marked in dashboards
   ↓
6. Future requests skip excluded keys
```

### Metrics History Structure

```python
{
    "sk-key1...": deque([
        (datetime(2025, 10, 2, 10, 0, 0), 100, 5),   # (timestamp, success, failed)
        (datetime(2025, 10, 2, 10, 0, 5), 105, 8),
        (datetime(2025, 10, 2, 10, 0, 10), 110, 25),
        ...
    ]),
    "sk-key2...": deque([...]),
}
```

## 5. Example Usage

### Basic Usage

```python
balancer = OpenAIAPIBalancer(
    api_keys=["sk-key1", "sk-key2", "sk-key3"],
    enable_auto_exclusion=True,
    failure_rate_threshold=0.75,       # Exclude if ≥75% failure rate
    exclusion_time_window=300,         # Within last 5 minutes
    min_requests_for_exclusion=20,     # Need at least 20 requests
)
```

### Conservative Settings (fewer exclusions)

```python
balancer = OpenAIAPIBalancer(
    api_keys=[...],
    enable_auto_exclusion=True,
    failure_rate_threshold=0.90,       # Very high threshold
    exclusion_time_window=600,         # Longer observation window
    min_requests_for_exclusion=50,     # More requests required
)
```

### Aggressive Settings (more exclusions)

```python
balancer = OpenAIAPIBalancer(
    api_keys=[...],
    enable_auto_exclusion=True,
    failure_rate_threshold=0.50,       # Lower threshold
    exclusion_time_window=180,         # Shorter window (3 min)
    min_requests_for_exclusion=5,      # Fewer requests required
)
```

### Manual Restoration Example

```python
# Check excluded keys
excluded = balancer.get_excluded_keys_info()
print(f"Excluded keys: {[k['masked_key'] for k in excluded]}")

# Restore a specific key
api_key = "sk-proj-..."
success = balancer.restore_excluded_key(api_key)
if success:
    print(f"Key restored. Monitoring restarted with clean history.")

# Restore all excluded keys
count = balancer.restore_all_excluded_keys()
print(f"Restored {count} key(s)")
```

## 6. Testing Strategy

### Unit Tests

- Test exclusion criteria evaluation
- Test windowed failure rate calculation
- Test excluded key filtering in request submission
- Test metrics history management

### Integration Tests

- Test auto-exclusion with simulated high-failure keys
- Test dashboard display of excluded keys
- Verify excluded keys don't receive requests

### Demo Scenarios

Update `dashboard_demo.py` and `web_dashboard_demo.py` to showcase:
- One key with very high failure rate (>80%) → should be excluded
- Exclusion status visible in dashboards
- System continues working with remaining healthy keys

## 7. Manual Key Restoration (IMPLEMENTED)

### 7.1 Overview

Users can manually restore excluded API keys via the Web Dashboard. When a key is restored:
1. It is removed from the `excluded_keys` set
2. Its metrics history is completely cleared
3. Monitoring restarts from a clean slate

### 7.2 API Methods

```python
# Restore a specific key
balancer.restore_excluded_key(api_key: str) -> bool

# Restore all excluded keys
balancer.restore_all_excluded_keys() -> int

# Get excluded keys information
balancer.get_excluded_keys_info() -> list[dict]
```

### 7.3 Web Dashboard API Endpoints

- `POST /api/exclusion/restore/{key_index}`: Restore a specific key by index
- `POST /api/exclusion/restore-all`: Restore all excluded keys

### 7.4 Web Dashboard UI

**Individual Restore:**
- Each excluded key card shows a "🔄 Restore Key" button
- Clicking prompts for confirmation
- On success, the key is immediately re-enabled

**Bulk Restore:**
- "🔄 Restore All Excluded Keys" button in the Auto-Exclusion Configuration panel
- Only visible when there are excluded keys
- Prompts for confirmation before restoring all

### 7.5 User Workflow

```
1. Key gets auto-excluded due to high failure rate
   ↓
2. User investigates the issue (e.g., API quota restored, issue fixed)
   ↓
3. User clicks "Restore Key" button in Web Dashboard
   ↓
4. Confirmation dialog appears
   ↓
5. User confirms restoration
   ↓
6. Key is removed from excluded set
7. Metrics history cleared
8. Monitoring restarts with clean state
   ↓
9. Dashboard immediately updates to show key as active
```

### 7.6 Security Considerations

- Restoration requires explicit user confirmation
- Cannot restore a key that isn't excluded (returns false)
- Thread-safe operations with exclusion lock
- All operations logged for audit trail

## 8. Future Enhancements

### Phase 3 (Not yet implemented)

1. **Persistent Exclusion State**
   - Save excluded keys to JSON file
   - Restore on balancer restart

2. **Auto-Recovery**
   - Re-enable excluded keys after a cooling-off period
   - Gradual re-introduction with monitoring

3. **Advanced Metrics**
   - Track exclusion history
   - Statistics on exclusion events
   - Alerts/notifications when keys are excluded

5. **Dynamic Threshold Adjustment**
   - Automatically adjust thresholds based on overall system health
   - Prevent excluding all keys

## 8. Migration Path

This feature is **opt-in** via `enable_auto_exclusion=False` by default, ensuring backward compatibility:

- Existing code continues to work without changes
- Users must explicitly enable auto-exclusion
- No breaking changes to existing APIs

## 9. Implementation Checklist

- [x] Add configuration parameters to `OpenAIAPIBalancer.__init__()`
- [x] Implement metrics history tracking
- [x] Implement exclusion evaluation logic
- [x] Add exclusion evaluator background thread
- [x] Update `get_statistics()` to include exclusion info
- [x] Update CLI dashboard to show excluded keys
- [x] Update Web dashboard to show excluded keys
- [x] Add exclusion configuration panel to Web dashboard
- [x] Update demo files to showcase the feature
- [x] **Manual restoration: Implement `restore_excluded_key()` method**
- [x] **Manual restoration: Implement `restore_all_excluded_keys()` method**
- [x] **Manual restoration: Add Web Dashboard UI buttons**
- [x] **Manual restoration: Add API endpoints**
- [ ] Write unit tests for exclusion logic
- [ ] Update documentation (README.md)

## 10. References

- Original balancer implementation: `src/api_key_balancer/balancer.py`
- CLI dashboard: `src/api_key_balancer/dashboard.py`
- Web dashboard: `src/api_key_balancer/web_dashboard.py`
- Time-windowed metrics inspiration: `web_dashboard.py:156-204`

---

**Document Status:** Ready for implementation
**Next Steps:** Begin implementation with `balancer.py` core logic
