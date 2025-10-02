# OpenAI-Compatible API Interface

**Date**: 2025-10-02
**Status**: ✅ Implemented
**Related Files**:
- `src/api_key_balancer/balancer.py` (lines 986-1082, 425)
- `examples/compatible_api_demo.py`

---

## Overview

The balancer now provides an OpenAI-compatible API interface that matches the standard OpenAI client usage pattern:

```python
response = balancer.chat.completions.create(
    model="gpt-4",
    messages=[{"role": "user", "content": "Hello"}]
)
```

This allows users to replace their OpenAI client with the balancer without changing their code structure.

---

## Implementation Details

### Architecture

Two new classes provide the compatible interface:

1. **`CompatibleChatCompletions`** (lines 986-1066)
   - Implements the `create()` method
   - Accepts same parameters as OpenAI's API
   - Returns OpenAI-compatible response objects
   - Internally uses balancer's queue system

2. **`CompatibleChat`** (lines 1069-1082)
   - Container class for `completions` attribute
   - Provides `balancer.chat.completions` structure

3. **Integration** (line 425)
   - `self.chat = CompatibleChat(self)` in `OpenAIAPIBalancer.__init__()`
   - Initialized after dashboards, before final logging

### API Flow

```
User calls balancer.chat.completions.create(...)
    ↓
CompatibleChatCompletions.create()
    ↓
submit_chat_completion() → returns request_id
    ↓
get_result_by_id(request_id, timeout) → waits for result
    ↓
Returns result or raises exception
```

### Key Features

✅ **Synchronous Interface**: Blocks until response is ready
✅ **Backward Compatible**: Old `submit_chat_completion()` API still works
✅ **Error Handling**: Raises original OpenAI exceptions
✅ **Timeout Support**: Configurable timeout parameter (default: 60s)
✅ **Parameter Forwarding**: All OpenAI parameters pass through (temperature, max_tokens, etc.)

---

## Usage Examples

### Basic Usage

```python
from api_key_balancer import OpenAIAPIBalancer

# Initialize balancer
balancer = OpenAIAPIBalancer(api_keys=["sk-key1", "sk-key2", "sk-key3"])

# Use exactly like OpenAI client
response = balancer.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Hello, how are you?"}]
)

print(response.choices[0].message.content)
```

### With Parameters

```python
response = balancer.chat.completions.create(
    model="gpt-4",
    messages=[
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Explain quantum computing"}
    ],
    temperature=0.7,
    max_tokens=200,
    timeout=30  # Custom timeout
)
```

### Drop-in Replacement

```python
# Before (with OpenAI)
from openai import OpenAI
client = OpenAI(api_key="sk-...")

# After (with balancer)
from api_key_balancer import OpenAIAPIBalancer
client = OpenAIAPIBalancer(api_keys=["sk-key1", "sk-key2"])

# Rest of code unchanged!
response = client.chat.completions.create(...)
```

---

## Backward Compatibility

The old API still works for users who prefer the queue-based approach:

```python
# Old API (still supported)
request_id = balancer.submit_chat_completion(
    model="gpt-4",
    messages=[{"role": "user", "content": "Test"}]
)
result = balancer.get_result_by_id(request_id, timeout=10)
```

Both APIs use the same underlying worker pool and queue system.

---

## Limitations

### Not Yet Implemented

⚠️ **Streaming**: `stream=True` parameter raises `NotImplementedError`

```python
# This will raise NotImplementedError
response = balancer.chat.completions.create(
    model="gpt-4",
    messages=[...],
    stream=True  # Not supported yet
)
```

Future implementation will use Server-Sent Events (SSE) to stream responses.

---

## Testing

Comprehensive test suite in `examples/compatible_api_demo.py`:

1. ✅ Basic synchronous request
2. ✅ Additional parameters (temperature, max_tokens)
3. ✅ Multiple concurrent requests
4. ✅ Backward compatibility with old API
5. ✅ Stream parameter detection (raises NotImplementedError)
6. ✅ Response structure validation

Run tests:
```bash
uv run python examples/compatible_api_demo.py
```

---

## Benefits

1. **Familiar API**: Users don't need to learn new patterns
2. **Easy Migration**: Replace `OpenAI()` with `OpenAIAPIBalancer()`
3. **Load Balancing**: Automatic distribution across API keys
4. **Auto-Exclusion**: Failing keys are automatically excluded
5. **Monitoring**: Use dashboards to track all requests
6. **No Code Changes**: Existing OpenAI code works immediately

---

## Implementation Notes

### Why Not Use Inheritance?

We use composition (wrapper classes) instead of inheriting from OpenAI client because:
- Avoids tight coupling with OpenAI's internal implementation
- Easier to maintain as OpenAI updates their client
- Clear separation of concerns
- No risk of name collisions

### Thread Safety

The interface is thread-safe because:
- `submit_chat_completion()` is thread-safe (uses locks)
- `get_result_by_id()` polls the result queue safely
- Each request has a unique ID

### Performance

- No additional overhead compared to old API
- Same worker pool and queue system
- Just a thin wrapper around existing methods

---

## Future Enhancements

1. **Streaming Support**: Implement `stream=True` parameter
2. **Async Interface**: Add `await balancer.chat.completions.acreate()`
3. **Other Endpoints**: Add `embeddings`, `images`, `audio` interfaces
4. **Response Streaming**: Support partial response callbacks

---

## Related Documentation

- [Auto-Exclusion Design](./20251002_102803_auto_exclusion_design.md)
- Main README (Quick Start section)
- Examples directory

---

## Changelog

**2025-10-02**: Initial implementation
- Added `CompatibleChatCompletions` class
- Added `CompatibleChat` class
- Integrated into `OpenAIAPIBalancer.__init__()`
- Created comprehensive demo and tests
- Full backward compatibility maintained
