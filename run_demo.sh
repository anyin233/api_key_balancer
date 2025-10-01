#!/usr/bin/env bash
# Quick launcher for the dashboard demo

set -e

echo "🚀 API Key Balancer - Dashboard Demo Launcher"
echo "=============================================="
echo ""

# Check if we're in the right directory
if [ ! -f "pyproject.toml" ]; then
    echo "❌ Error: Please run this script from the project root directory"
    exit 1
fi

# Check if rich is installed
echo "📦 Checking dependencies..."
if ! uv run python -c "import rich" 2>/dev/null; then
    echo "⚠️  'rich' library not found. Installing..."
    uv add rich
    echo "✅ Dependencies installed"
else
    echo "✅ Dependencies OK"
fi

echo ""
echo "🎯 Starting dashboard demo..."
echo "   (Press Ctrl+C to stop)"
echo ""

# Run the demo
uv run python examples/dashboard_demo.py
