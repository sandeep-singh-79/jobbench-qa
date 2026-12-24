# Hermes + 9router Integration Guide

## Current Setup Status ✓

### What's Working
- **Hermes CLI**: v1.0.7 installed and operational
- **9router**: Running on `http://localhost:20128/v1` with combo router configured
- **Available Providers in 9router**:
  - `combo` (mixture of agents/orchestrated routing)
  - `ollama` (local models)
  - `nvidia` (NVIDIA NIM API)
  - `orcarouter` (via providers list)
  - `openrouter` (via providers list)

### Current Issue
Hermes is configured with a custom provider pointing to `http://localhost:20128/v1` but needs proper model/provider configuration to work with 9router's routing capabilities.

---

## Configuration Approaches

### Approach 1: Use 9router Combo Router (RECOMMENDED) ✓

The `Job_Ops` combo is already configured in 9router. This routes intelligently between all providers.

**Edit Hermes Config:**
```bash
hermes config edit
```

**Update the model section to:**
```yaml
model:
  default: "Job_Ops"  # Use the combo router
  provider: "custom"
  api_key: ${OPENAI_API_KEY}
  base_url: "http://localhost:20128/v1"
  api_mode: chat_completions
  streaming: true
```

**Then test:**
```bash
hermes chat -m "Hello, test from 9router combo"
```

---

### Approach 2: Use Specific 9router Providers

#### Option A: OpenRouter via 9router
```yaml
model:
  default: "openrouter/auto"  # OpenRouter model selection
  provider: "custom"
  api_key: ${OPENROUTER_API_KEY}
  base_url: "http://localhost:20128/v1"
  api_mode: chat_completions
```

#### Option B: OrcaRouter via 9router
```yaml
model:
  default: "orcarouter/auto"  # OrcaRouter intelligent routing
  provider: "custom"
  api_key: ${ORCAROUTER_API_KEY}  # Set in .env if needed
  base_url: "http://localhost:20128/v1"
  api_mode: chat_completions
```

#### Option C: NVIDIA NIM
```yaml
model:
  default: "nvidia/minimaxai/minimax-m3.1-flash"
  provider: "custom"
  api_key: ${NVIDIA_API_KEY}
  base_url: "http://localhost:20128/v1"
  api_mode: chat_completions
```

---

## Available Models in 9router

### Combo Router
```
Job_Ops (owned_by: combo) - Orchestrated multi-provider routing
```

### NVIDIA NIM
```
nvidia/nemotron-3.5-lightning-30b-a3b
nvidia/nemotron-3.5-bolt-e4b
nvidia/nemotron-3-nano-omni-30b-a3b-reasoning
nvidia/nemotron-3-ultra-550b-a55b
...and more
```

### Local Ollama Models
```
ollama/gpt-oss:120b
ollama/kimi-k2.5
ollama/glm-5
ollama/minimax-m2.5
ollama/glm-4.7-flash
ollama/qwen3.5
...and more
```

### Remote Providers (via 9router proxying)
```
openrouter/* (OpenRouter models)
orcarouter/* (OrcaRouter models)
```

---

## Troubleshooting

### Test 9router Connectivity
```bash
# Check if 9router is running
curl -s http://localhost:20128/v1/models | jq '.data[] | {id, owned_by}' | head -20

# Test a simple completion
curl -s http://localhost:20128/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "Job_Ops",
    "messages": [{"role": "user", "content": "Hello"}],
    "max_tokens": 100
  }' | jq
```

### Model Not Responding Issue
If Hermes says "Model not responding", try:

1. **Verify 9router is running:**
   ```bash
   ps aux | grep 9router
   ```

2. **Check port availability:**
   ```bash
   lsof -i :20128
   ```

3. **Test endpoint directly:**
   ```bash
   curl -v http://localhost:20128/v1/models
   ```

4. **Check Hermes logs:**
   ```bash
   hermes config show | grep -A5 "Model:"
   ```

5. **Try a simpler model first:**
   ```bash
   hermes chat -m "test" --model "ollama/qwen3.5"
   ```

---

## Per-Provider Configuration

### Add Fallback Providers
If the primary combo router fails, Hermes can fall back to others:

```yaml
model:
  default: "Job_Ops"
  provider: "custom"
  base_url: "http://localhost:20128/v1"
  
fallback:
  - provider: "custom"
    base_url: "http://localhost:20128/v1"
    model: "nvidia/nemotron-3.5-lightning-30b-a3b"
  - provider: "openrouter"
    model: "openrouter/auto"
```

### Per-Provider Timeouts
If certain providers are slow:

```yaml
providers:
  custom:
    request_timeout_seconds: 60
    stale_timeout_seconds: 120
```

---

## Environment Variables Setup

Create/update `~/.hermes/.env`:

```bash
# 9router (usually no key needed if running locally)
# OPENAI_API_KEY=sk-your-9router-key

# OpenRouter (if proxying through 9router)
OPENROUTER_API_KEY=sk-or-xxxxxxxxxxxxxxxxxxxxxxx

# OrcaRouter (if proxying through 9router)
ORCAROUTER_API_KEY=your-orcarouter-key

# NVIDIA API Key
NVIDIA_API_KEY=nvapi-xxxxxxxxxxxxxxxxxxxxxxx

# Combo router metadata (optional)
ROUTER_STRATEGY=cost  # or: speed, latency
```

---

## Quick Start Commands

### Test with Combo Router
```bash
hermes config set model.default "Job_Ops"
hermes chat -m "What's your favorite programming language?"
```

### Test with OpenRouter
```bash
hermes config set model.default "openrouter/auto"
hermes chat -m "Hello"
```

### Test with OrcaRouter
```bash
hermes config set model.default "orcarouter/auto"
hermes chat -m "Hello"
```

### Test with NVIDIA
```bash
hermes config set model.default "nvidia/minimaxai/minimax-m3.1-flash"
hermes chat -m "Hello"
```

### Test with Ollama (Local)
```bash
hermes config set model.default "ollama/qwen3.5"
hermes chat -m "Hello"
```

---

## Next Steps

1. **Choose your primary routing strategy** (Combo vs individual provider)
2. **Set the model in Hermes config**
3. **Verify 9router is accessible**
4. **Test with `hermes chat`**
5. **Configure fallbacks if needed**
6. **Set up your `.env` with any required API keys**

For long-running sessions, consider using Hermes automation:
```bash
hermes cron schedule --prompt "My task" --interval daily
```

---

## Reference Links

- 9router Docs: `9router --help`
- OpenRouter: https://openrouter.ai
- OrcaRouter: See your provider configuration
- NVIDIA NIM: https://build.nvidia.com/
- Hermes Docs: `hermes --help`
