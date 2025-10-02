# API Key Balancer

A production-ready load balancer for OpenAI API keys with intelligent request distribution, automatic failover, and real-time monitoring.

[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

## ✨ Features

- 🔄 **Load Balancing** - Distribute requests across multiple API keys
- 🔁 **Auto Retry** - Automatic retry on failures with configurable limits
- 🚫 **Auto Exclusion** - Automatically exclude failing keys based on failure rate
- 📊 **Real-time Monitoring** - CLI and Web dashboards with live statistics
- 🔌 **OpenAI Compatible** - Drop-in replacement for OpenAI client
- 🌐 **Custom Endpoints** - Support for OpenRouter, Azure OpenAI, and local LLMs
- 🪙 **Token Tracking** - Track token usage per request and per API key
- 🧵 **Multi-threading** - Configurable worker threads per API key
- ⏱️ **Time Windows** - View metrics for specific time periods
- 📈 **Statistics API** - Comprehensive statistics for monitoring

## 🚀 Quick Start

### Installation

```bash
pip install api-key-balancer
```

With dashboard support:
```bash
pip install api-key-balancer[dashboard]  # CLI dashboard
pip install api-key-balancer[web]        # Web dashboard
pip install api-key-balancer[all]        # All features
```

### Basic Usage (OpenAI-Compatible API)

**The simplest way** - drop-in replacement for OpenAI client:

```python
from api_key_balancer import OpenAIAPIBalancer

# Initialize (just like OpenAI client, but with multiple keys)
client = OpenAIAPIBalancer(
    api_keys=["sk-key-1", "sk-key-2", "sk-key-3"]
)

# Use exactly like OpenAI client!
response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Hello!"}]
)

print(response.choices[0].message.content)
```

That's it! The balancer automatically:
- ✅ Distributes requests across your API keys
- ✅ Retries failed requests with another key
- ✅ Tracks token usage
- ✅ Monitors key health

### Migration from OpenAI

**Before:**
```python
from openai import OpenAI
client = OpenAI(api_key="sk-...")
```

**After:**
```python
from api_key_balancer import OpenAIAPIBalancer
client = OpenAIAPIBalancer(api_keys=["sk-1", "sk-2", "sk-3"])
```

Everything else stays the same! ✨

## 📚 Usage Examples

### 1. Basic Request

```python
from api_key_balancer import OpenAIAPIBalancer

balancer = OpenAIAPIBalancer(
    api_keys=["sk-key-1", "sk-key-2", "sk-key-3"]
)

response = balancer.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Explain quantum computing"}],
    temperature=0.7,
    max_tokens=200
)

print(response.choices[0].message.content)
print(f"Tokens used: {response.usage.total_tokens}")
```

### 2. Using OpenRouter or Custom Endpoints

```python
balancer = OpenAIAPIBalancer(
    api_keys=["sk-or-v1-...", "sk-or-v1-...", "sk-or-v1-..."],
    base_url="https://openrouter.ai/api/v1",  # Custom endpoint
)

response = balancer.chat.completions.create(
    model="deepseek/deepseek-v3.2-exp",  # OpenRouter model
    messages=[{"role": "user", "content": "Hello!"}]
)
```

**Supported Endpoints:**
- OpenRouter: `https://openrouter.ai/api/v1`
- Azure OpenAI: `https://{instance}.openai.azure.com/`
- Local LLMs: `http://localhost:8000/v1`

See [examples/README_OPENROUTER.md](examples/README_OPENROUTER.md) for detailed guide.

### 3. Enable Auto-Exclusion

Automatically exclude failing keys:

```python
balancer = OpenAIAPIBalancer(
    api_keys=["sk-key-1", "sk-key-2", "sk-key-3"],
    enable_auto_exclusion=True,
    failure_rate_threshold=0.75,      # Exclude if 75%+ requests fail
    exclusion_time_window=120,        # Within 120 seconds
    min_requests_for_exclusion=10,    # Need at least 10 requests
)

# Bad keys are automatically excluded after threshold is reached
# System continues working with remaining healthy keys
```

### 4. Real-time Monitoring

**CLI Dashboard:**
```python
balancer = OpenAIAPIBalancer(
    api_keys=["sk-key-1", "sk-key-2", "sk-key-3"],
    enable_dashboard=True,
    dashboard_refresh_rate=1.0,
)

# Terminal shows live statistics:
# - Requests per key (total, success, failed)
# - Success rate percentage
# - Status (OK / WARNING / ERROR / EXCLUDED)
# - Token usage per key
```

**Web Dashboard:**
```python
balancer = OpenAIAPIBalancer(
    api_keys=["sk-key-1", "sk-key-2", "sk-key-3"],
    enable_web_dashboard=True,
    web_dashboard_port=8000,
)

# Open http://127.0.0.1:8000 in browser
# Features:
# - Live updates via WebSocket
# - Time window filtering (5m/10m/30m/1h/etc.)
# - Sorting by total/success/failed/rate
# - Manual key restoration
# - Token usage tracking
```

### 5. Multi-turn Conversations

```python
conversation = [
    {"role": "system", "content": "You are a helpful assistant."},
    {"role": "user", "content": "What is 2+2?"}
]

response = balancer.chat.completions.create(
    model="gpt-4o-mini",
    messages=conversation
)

# Add assistant response to conversation
conversation.append({
    "role": "assistant",
    "content": response.choices[0].message.content
})

# Continue conversation
conversation.append({
    "role": "user",
    "content": "Now multiply that by 3"
})

response = balancer.chat.completions.create(
    model="gpt-4o-mini",
    messages=conversation
)
```

### 6. Queue-based API (Advanced)

For async workflows, use the queue-based API:

```python
# Submit requests asynchronously
request_ids = []
for i in range(10):
    req_id = balancer.submit_chat_completion(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": f"Request {i}"}]
    )
    request_ids.append(req_id)

# Retrieve results
for req_id in request_ids:
    result = balancer.get_result_by_id(req_id, timeout=30)
    if result and result.status.value == "success":
        print(result.result.choices[0].message.content)
```

## 🔧 Configuration

### OpenAIAPIBalancer Parameters

```python
OpenAIAPIBalancer(
    # Required
    api_keys: List[str],                    # Your API keys

    # Load balancing
    threads_per_key: int = 1,               # Worker threads per key
    max_queue_size: int = 1000,             # Request queue size

    # Custom endpoint
    base_url: Optional[str] = None,         # e.g., "https://openrouter.ai/api/v1"

    # Auto-exclusion
    enable_auto_exclusion: bool = False,    # Enable automatic key exclusion
    failure_rate_threshold: float = 0.8,    # Failure rate to trigger exclusion
    exclusion_time_window: int = 600,       # Time window in seconds
    min_requests_for_exclusion: int = 10,   # Minimum requests needed
    warning_success_rate: float = 0.9,      # Success rate for warning status

    # Monitoring
    enable_dashboard: bool = False,         # CLI dashboard
    enable_web_dashboard: bool = False,     # Web dashboard
    web_dashboard_host: str = "127.0.0.1",  # Web dashboard host
    web_dashboard_port: int = 8000,         # Web dashboard port
    dashboard_refresh_rate: float = 1.0,    # Refresh rate in seconds
)
```

### Threads Per Key

```python
# Same threads for all keys
balancer = OpenAIAPIBalancer(
    api_keys=["sk-1", "sk-2", "sk-3"],
    threads_per_key=2  # 2 threads per key = 6 total workers
)

# Different threads per key
balancer = OpenAIAPIBalancer(
    api_keys=["sk-1", "sk-2", "sk-3"],
    threads_per_key=[3, 2, 1]  # 3 for sk-1, 2 for sk-2, 1 for sk-3
)

# Dictionary configuration
balancer = OpenAIAPIBalancer(
    api_keys=["sk-1", "sk-2"],
    threads_per_key={
        "sk-1": 5,  # High priority key
        "sk-2": 1,  # Backup key
    }
)
```

## 📊 Statistics

```python
stats = balancer.get_statistics()

print(f"Total requests: {stats['total_requests']}")
print(f"Pending: {stats['pending_requests']}")
print(f"Completed: {stats['completed_results']}")

# Per-worker stats
for worker in stats['workers']:
    print(f"Worker {worker['thread_id']}:")
    print(f"  Processed: {worker['processed']}")
    print(f"  Failed: {worker['failed']}")
    print(f"  Tokens: {worker['total_tokens']}")

# Auto-exclusion stats
if 'auto_exclusion' in stats:
    print(f"Excluded keys: {len(stats['auto_exclusion']['excluded_keys'])}")
```

## 🎯 Demo & Examples

Try the demos without real API keys:

### CLI Dashboard Demo
```bash
uv add rich
uv run python examples/dashboard_demo.py
```

### Web Dashboard Demo
```bash
uv add fastapi uvicorn[standard] websockets
uv run python examples/web_dashboard_demo.py
# Open http://127.0.0.1:8000
```

### OpenRouter Real API Test
```bash
# Add your OpenRouter keys to api_keys.txt
echo "sk-or-v1-..." > api_keys.txt
uv run python examples/test_openrouter_with_logging.py
# Generates detailed log: openrouter_test_log.json
```

**More Examples:**
- `examples/compatible_api_demo.py` - OpenAI-compatible API demo
- `examples/migration_example.py` - Migration guide from OpenAI
- `examples/README_OPENROUTER.md` - OpenRouter integration guide

## 🧪 Testing

Run the test suite:

```bash
# Install dev dependencies
uv sync --all-extras --dev

# Run tests
uv run pytest

# With coverage
uv run pytest --cov=api_key_balancer
```

## 📖 Documentation

- [Auto-Exclusion Design](dev_notes/20251002_102803_auto_exclusion_design.md) - Auto-exclusion feature details
- [OpenAI Compatible API](dev_notes/20251002_openai_compatible_api.md) - Compatible API implementation
- [OpenRouter Guide](examples/README_OPENROUTER.md) - Using with OpenRouter
- [Test Results](TEST_RESULTS.md) - Real API test results with OpenRouter

## 🔍 Key Features in Detail

### Auto-Exclusion

Automatically exclude API keys that exceed failure thresholds:

```python
balancer = OpenAIAPIBalancer(
    api_keys=["sk-1", "sk-2", "sk-3"],
    enable_auto_exclusion=True,
    failure_rate_threshold=0.75,      # 75% failure rate
    exclusion_time_window=120,        # Within 120 seconds
    min_requests_for_exclusion=15,    # At least 15 requests
)

# If a key fails 75% of requests in a 120-second window,
# it's automatically excluded and removed from the pool
# System continues with remaining healthy keys
```

**Benefits:**
- Prevents cascade failures
- No manual intervention needed
- Automatic recovery when keys are manually restored

### Token Tracking

Track token usage at request and key level:

```python
response = balancer.chat.completions.create(...)

# Per-request tokens
print(f"Prompt tokens: {response.usage.prompt_tokens}")
print(f"Completion tokens: {response.usage.completion_tokens}")
print(f"Total tokens: {response.usage.total_tokens}")

# Per-key statistics
stats = balancer.get_statistics()
for worker in stats['workers']:
    print(f"Key {worker['thread_id']}: {worker['total_tokens']} tokens")
```

### Web Dashboard Features

The web dashboard provides:

- **Real-time Updates** - Live statistics via WebSocket
- **Time Window Filtering** - View metrics for 5m/10m/30m/1h/2h/5h/1d/all
- **Sorting** - Sort keys by total/success/failed/success_rate
- **Status Badges** - Visual status indicators (OK/Warning/Error/Excluded)
- **Manual Controls** - Restore excluded keys with one click
- **Token Display** - Shows input/output/total tokens per key
- **Auto-hiding Alerts** - Smart notifications for exclusions

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## 📝 License

MIT License - see [LICENSE](LICENSE) file for details.

## 🙋 FAQ

### How does load balancing work?

Requests are distributed round-robin across worker threads. Each API key has one or more worker threads processing requests from a shared queue.

### What happens when a key fails?

1. Request is retried with another key (up to max_retries)
2. If auto-exclusion is enabled and failure threshold is reached, the key is excluded
3. System continues with remaining healthy keys

### Can I use this with Azure OpenAI?

Yes! Set the `base_url` parameter:

```python
balancer = OpenAIAPIBalancer(
    api_keys=["your-azure-key"],
    base_url="https://your-instance.openai.azure.com/"
)
```

### How do I restore excluded keys?

**Programmatically:**
```python
balancer.restore_excluded_key("sk-key-1")
balancer.restore_all_excluded_keys()
```

**Via Web Dashboard:**
Click the "🔄 Restore" button next to the excluded key.

### Does it support streaming?

Not yet. Streaming support (`stream=True`) is planned for a future release.

### Can I use different models for different requests?

Yes! Each request can specify its own model:

```python
response1 = balancer.chat.completions.create(model="gpt-4o-mini", ...)
response2 = balancer.chat.completions.create(model="gpt-4o", ...)
```

---

**Made with ❤️ for developers managing multiple OpenAI API keys**
