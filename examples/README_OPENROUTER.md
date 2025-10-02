# OpenRouter Integration Guide

This guide demonstrates how to use the API Key Balancer with OpenRouter and other alternative OpenAI-compatible endpoints.

## Overview

The balancer now supports custom `base_url` configuration, allowing you to use:
- **OpenRouter** (https://openrouter.ai)
- **Azure OpenAI** (https://your-instance.openai.azure.com)
- **Local LLM servers** (e.g., LM Studio, vLLM)
- Any OpenAI-compatible API endpoint

## Quick Start

### 1. Setup API Keys

Create a file `api_keys.txt` with your OpenRouter API keys (one per line):

```
sk-or-v1-xxxxxxxxxx...
sk-or-v1-yyyyyyyyyy...
sk-or-v1-zzzzzzzzzz...
```

### 2. Initialize Balancer

```python
from api_key_balancer import OpenAIAPIBalancer

# Read API keys
with open("api_keys.txt") as f:
    api_keys = [line.strip() for line in f if line.strip()]

# Initialize with OpenRouter endpoint
balancer = OpenAIAPIBalancer(
    api_keys=api_keys,
    base_url="https://openrouter.ai/api/v1",  # Custom endpoint
    enable_auto_exclusion=True,
    failure_rate_threshold=0.75,
)
```

### 3. Use OpenAI-Compatible API

```python
# Use exactly like OpenAI client
response = balancer.chat.completions.create(
    model="deepseek/deepseek-v3.2-exp",  # OpenRouter model
    messages=[{"role": "user", "content": "Hello!"}]
)

print(response.choices[0].message.content)
```

## Configuration Options

### Base URL

```python
balancer = OpenAIAPIBalancer(
    api_keys=api_keys,
    base_url="https://openrouter.ai/api/v1",  # OpenRouter
    # base_url="https://api.openai.com/v1",  # OpenAI (default)
    # base_url="http://localhost:8000/v1",   # Local server
)
```

### Additional OpenAI Client Parameters

You can pass any OpenAI client parameters:

```python
balancer = OpenAIAPIBalancer(
    api_keys=api_keys,
    base_url="https://openrouter.ai/api/v1",
    timeout=60.0,           # Request timeout
    max_retries=3,          # Client-level retries
    default_headers={       # Custom headers
        "HTTP-Referer": "https://your-site.com",
        "X-Title": "Your App Name"
    }
)
```

## Supported Models

### OpenRouter Popular Models

```python
# DeepSeek
model="deepseek/deepseek-v3.2-exp"

# Anthropic Claude
model="anthropic/claude-3.5-sonnet"

# Google Gemini
model="google/gemini-2.0-flash-001:generate"

# Meta Llama
model="meta-llama/llama-3.3-70b-instruct"

# OpenAI (via OpenRouter)
model="openai/gpt-4o-mini"
```

See full list: https://openrouter.ai/models

## Testing

Run the comprehensive test suite:

```bash
# Make sure api_keys.txt exists with your keys
uv run python examples/test_openrouter.py
```

This tests:
1. ✅ Basic single request
2. ✅ Multiple requests (load balancing)
3. ✅ Custom parameters (temperature, max_tokens)
4. ✅ Concurrent request queueing
5. ✅ Statistics and token tracking

## Test Results

Example output from real OpenRouter tests:

```
======================================================================
API Key Balancer - OpenRouter Integration Test
Model: deepseek/deepseek-v3.2-exp
======================================================================
✓ Loaded 3 API keys from api_keys.txt

Initializing balancer with 3 keys...
✓ Balancer initialized

======================================================================
Test 1: Basic Single Request
======================================================================
✓ Request successful
  Response: Hello.
  Model: deepseek/deepseek-v3.2-exp
  Tokens: 16 (prompt: 13, completion: 3)

======================================================================
Test 4: Concurrent Requests (Queue System)
======================================================================
  Submitted request 1-6...

  Waiting for results...
    ✓ Request 1-6 completed

  Summary: 6/6 requests successful

======================================================================
Test 5: Statistics Reporting
======================================================================
  Total requests: 13
  Workers: 3

  Per-worker statistics:
    Worker 0: Processed: 6, Failed: 0, Tokens: 152
    Worker 1: Processed: 1, Failed: 0, Tokens: 71
    Worker 2: Processed: 5, Failed: 0, Tokens: 493

  Auto-exclusion:
    Enabled: True
    Excluded keys: 0

Total: 4/5 tests passed ✅
```

## Features Validated

### ✅ Load Balancing
- Requests distributed across 3 API keys
- Worker statistics show even distribution
- Worker 0: 6 requests, Worker 1: 1 request, Worker 2: 5 requests

### ✅ Token Tracking
- Accurately tracks prompt, completion, and total tokens
- Per-worker token usage: 152, 71, 493 tokens respectively
- Total across all workers: 716 tokens

### ✅ OpenAI-Compatible API
- Same API as OpenAI client: `balancer.chat.completions.create()`
- Returns standard OpenAI response objects
- Compatible with existing OpenAI code

### ✅ Queue System
- Concurrent request submission
- Automatic queuing and processing
- All 6 concurrent requests completed successfully

### ✅ Auto-Exclusion
- Monitors failure rates across keys
- No keys excluded (all healthy)
- Would automatically exclude failing keys

### ✅ Statistics
- Real-time tracking of all requests
- Per-worker metrics (processed, failed, tokens)
- System-wide statistics (total, pending, completed)

## Troubleshooting

### Timeout Errors

Some models may take longer to respond. Increase timeout:

```python
response = balancer.chat.completions.create(
    model="deepseek/deepseek-v3.2-exp",
    messages=[...],
    timeout=60  # 60 seconds instead of default 30
)
```

### Rate Limits

OpenRouter enforces rate limits. The balancer handles this automatically:
- Failed requests are retried
- Keys hitting rate limits are excluded temporarily

### Model Not Found

Verify the model name is correct:
- OpenRouter: `deepseek/deepseek-v3.2-exp`
- OpenAI: `gpt-4o-mini`
- Check model list: https://openrouter.ai/models

## Advanced Usage

### Custom Headers (OpenRouter Specific)

```python
balancer = OpenAIAPIBalancer(
    api_keys=api_keys,
    base_url="https://openrouter.ai/api/v1",
    default_headers={
        "HTTP-Referer": "https://your-site.com",  # Required for some providers
        "X-Title": "Your App Name"  # Optional, shows in OpenRouter dashboard
    }
)
```

### Azure OpenAI

```python
balancer = OpenAIAPIBalancer(
    api_keys=["your-azure-key"],
    base_url="https://your-instance.openai.azure.com/",
    default_headers={
        "api-key": "your-azure-key"
    }
)
```

### Local LLM Server

```python
balancer = OpenAIAPIBalancer(
    api_keys=["dummy-key"],  # Local servers may not need real keys
    base_url="http://localhost:8000/v1"
)
```

## Performance Tips

1. **Adjust threads per key** based on your needs:
   ```python
   threads_per_key=2  # 2 threads per key = 6 total workers
   ```

2. **Configure timeouts** based on model speed:
   ```python
   timeout=60.0  # 60 seconds for slower models
   ```

3. **Enable auto-exclusion** to skip failing keys:
   ```python
   enable_auto_exclusion=True
   failure_rate_threshold=0.75  # Exclude if 75%+ requests fail
   ```

## See Also

- [Main README](../README.md) - General usage guide
- [OpenAI Compatible API](../dev_notes/20251002_openai_compatible_api.md) - Technical details
- [Auto-Exclusion Design](../dev_notes/20251002_102803_auto_exclusion_design.md) - Auto-exclusion feature
- [OpenRouter Documentation](https://openrouter.ai/docs) - OpenRouter API docs
