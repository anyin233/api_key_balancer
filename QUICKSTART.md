# 🚀 快速体验看板功能

想快速了解看板功能？只需 3 步！

## Step 1: 安装依赖

```bash
uv add rich
```

## Step 2: 运行 Demo

```bash
./run_demo.sh
```

或者直接：

```bash
uv run python examples/dashboard_demo.py
```

## Step 3: 观察看板

Demo 会自动：
1. 显示欢迎界面
2. 启动实时看板
3. 持续提交模拟请求
4. 展示三种不同的 Key 状态

### 你会看到：

```
╔════════════════════════════════════════════════════════╗
║  API Key Balancer Dashboard | Total Requests: 42     ║
║                             | Workers: 3              ║
║                             | Pending: 5              ║
╠════════════════════════════════════════════════════════╣
║                                                        ║
║  ┌────────── API Key Metrics ──────────┐             ║
║  │ Key ID      │ Status │ Total │ ... │             ║
║  ├─────────────┼────────┼───────┼─────┤             ║
║  │ sk-de...hy  │ ✓ OK   │  100  │ ... │ 绿色健康     ║
║  │ sk-de...ng  │ ⚠ WARN │   80  │ ... │ 黄色警告     ║
║  │ sk-de...or  │ ⚠ ERR  │   50  │ ... │ 红色错误     ║
║  └─────────────┴────────┴───────┴─────┘             ║
║                                                        ║
╠════════════════════════════════════════════════════════╣
║  ⚠ WARNING: Keys with errors: sk-de...or             ║
╚════════════════════════════════════════════════════════╝
```

### 按 Ctrl+C 停止，查看统计

Demo 会显示最终的详细统计数据。

---

## 💡 下一步

### 在你的项目中使用

```python
from api_key_balancer import OpenAIAPIBalancer

balancer = OpenAIAPIBalancer(
    api_keys=["your-key-1", "your-key-2"],
    enable_dashboard=True,  # 就这么简单！
)

# 正常使用 balancer...
request_id = balancer.submit_chat_completion(
    messages=[{"role": "user", "content": "Hello"}],
    model="gpt-4o-mini",
)

balancer.shutdown()
```

### 查看详细文档

- **使用指南**: 查看主 [README.md](../README.md)
- **界面说明**: 查看 [examples/DASHBOARD_UI.md](examples/DASHBOARD_UI.md)
- **完整总结**: 查看 [DASHBOARD_SUMMARY.md](DASHBOARD_SUMMARY.md)

---

**就是这么简单！享受实时监控的乐趣！** 🎉
