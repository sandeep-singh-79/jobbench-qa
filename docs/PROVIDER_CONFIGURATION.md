# Hermes + 9router Provider Configuration Guide

## Overview

Your setup has the following components configured:
- **9router**: Running locally on `http://localhost:20128/v1` ✓
- **Hermes CLI**: Ready to integrate ✓
- **Providers in 9router**: 
  - OpenRouter ✓
  - OrcaRouter ✓
  - NVIDIA NIM ✓
  - Ollama (local) ✓
  - Job_Ops (combo router) ✓

---

## Provider-by-Provider Setup

### 1. 🎯 Combo Router (Job_Ops) - RECOMMENDED

**What it does**: Intelligently routes requests across all configured providers based on cost, speed, or latency.

**Setup**:
```bash
hermes config set model.default "Job_Ops"
hermes config set model.provider custom
hermes config set model.base_url "http://localhost:20128/v1"
hermes config set model.api_mode chat_completions
```

**Test**:
```bash
hermes chat -m "Hello from combo router" --model Job_Ops
```

**Pros**: 
- Automatic failover
- Intelligent routing
- Best cost/speed balance

**Cons**: 
- Slight latency for routing decision
- Requires all sub-providers to be configured

---

### 2. 🌐 OpenRouter (via 9router)

**What it does**: Routes through OpenRouter's platform (supports 200+ models)

**Prerequisites**:
```bash
# Set your OpenRouter API key
export OPENROUTER_API_KEY="sk-or-..."
# Persist it
echo 'export OPENROUTER_API_KEY="sk-or-..."' >> ~/.hermes/.env
```

**Setup**:
```bash
hermes config set model.default "openrouter/auto"
hermes config set model.provider custom
hermes config set model.base_url "http://localhost:20128/v1"
```

**Test**:
```bash
hermes chat -m "Test from OpenRouter" --model openrouter/auto
```

**Available Models** (examples):
```
openrouter/auto              # Auto-select best model
openrouter/anthropic/claude-opus
openrouter/google/gemini-pro
openrouter/meta-llama/llama-3-70b
openrouter/openai/gpt-4-turbo
```

**Provider Routing Control**:
```yaml
# Edit ~/.hermes/config.yaml and add:
provider_routing:
  sort: "throughput"      # price, throughput, or latency
  only: ["anthropic", "google"]  # Only these providers
  ignore: ["deepinfra"]   # Skip these
  require_parameters: true # Must support all params
  data_collection: "deny" # Don't use providers that log data
```

---

### 3. 🦑 OrcaRouter (via 9router)

**What it does**: OrcaRouter's intelligent model routing

**Prerequisites**:
```bash
# Set your OrcaRouter API key
export ORCAROUTER_API_KEY="your-key"
echo 'export ORCAROUTER_API_KEY="your-key"' >> ~/.hermes/.env
```

**Setup**:
```bash
hermes config set model.default "orcarouter/auto"
hermes config set model.provider custom
hermes config set model.base_url "http://localhost:20128/v1"
```

**Test**:
```bash
hermes chat -m "Test from OrcaRouter" --model orcarouter/auto
```

**Features**:
- Smart routing based on task type
- Cost optimization
- Fallback chains

---

### 4. 🔧 NVIDIA NIM (Direct)

**What it does**: Direct access to NVIDIA's NIM models

**Prerequisites**:
```bash
export NVIDIA_API_KEY="nvapi-..."
echo 'export NVIDIA_API_KEY="nvapi-..."' >> ~/.hermes/.env
```

**Setup**:
```bash
hermes config set model.default "nvidia/minimaxai/minimax-m3.1-flash"
hermes config set model.provider custom
hermes config set model.base_url "http://localhost:20128/v1"
```

**Available Models**:
```
nvidia/minimaxai/minimax-m3.1-flash
nvidia/nemotron-3.5-lightning-30b-a3b
nvidia/nemotron-3.5-bolt-e4b
nvidia/nemotron-3-nano-omni-30b-a3b-reasoning
nvidia/nemotron-3-ultra-550b-a55b
```

**Features**:
- Fast inference
- Optimized for edge/cloud
- Reasoning support

---

### 5. 🦙 Ollama (Local)

**What it does**: Use locally-running Ollama models

**Prerequisites**:
```bash
# Make sure Ollama is running
ollama serve  # In another terminal
```

**Setup**:
```bash
hermes config set model.default "ollama/qwen3.5"
hermes config set model.provider custom
hermes config set model.base_url "http://localhost:20128/v1"
```

**Available Local Models**:
```
ollama/gpt-oss:120b
ollama/kimi-k2.5
ollama/glm-5
ollama/minimax-m2.5
ollama/glm-4.7-flash
ollama/qwen3.5
ollama/minimax-m3
ollama/deepseek-v4.1-flash:cloud
```

**Benefits**:
- No API costs
- Runs entirely locally
- Complete privacy
- Instant inference

---

## Fallback Chain Setup

Configure fallback providers to handle failures:

```yaml
# Edit ~/.hermes/config.yaml

fallback:
  # Try combo router first
  - provider: custom
    base_url: "http://localhost:20128/v1"
    model: "Job_Ops"
  
  # Fall back to OpenRouter
  - provider: "openrouter"
    model: "openrouter/auto"
  
  # Finally try local Ollama
  - provider: custom
    base_url: "http://localhost:20128/v1"
    model: "ollama/qwen3.5"
```

**Test fallback chain**:
```bash
# Stop 9router and try - Hermes will fall back
9router --help  # Simulates failure
hermes chat -m "Testing fallback"
```

---

## Per-Provider Configuration

### Request Timeouts
```yaml
providers:
  custom:  # 9router
    request_timeout_seconds: 60
    stale_timeout_seconds: 120
  openrouter:
    request_timeout_seconds: 45
  local-ollama:
    request_timeout_seconds: 300  # Longer for local
```

### Extra Headers
```yaml
providers:
  custom:
    extra_headers:
      X-Custom-Header: "value"
      X-User-ID: "123"
```

### Rate Limiting
```yaml
providers:
  openrouter:
    extra_body:
      rate_limit_requests: 100
      rate_limit_tokens: 100000
```

---

## Switching Between Providers

### Via Command Line
```bash
# Use combo router
hermes chat -m "test" --model Job_Ops

# Use OpenRouter
hermes chat -m "test" --model openrouter/auto

# Use OrcaRouter
hermes chat -m "test" --model orcarouter/auto

# Use NVIDIA
hermes chat -m "test" --model nvidia/minimaxai/minimax-m3.1-flash

# Use local Ollama
hermes chat -m "test" --model ollama/qwen3.5
```

### Via Config (Permanent)
```bash
hermes config set model.default "openrouter/auto"
hermes chat -m "Now uses OpenRouter by default"
```

### Via Environment Variable (Session Override)
```bash
export HERMES_MODEL="Job_Ops"
hermes chat -m "Uses Job_Ops this session"
```

---

## Troubleshooting by Provider

### Combo Router (Job_Ops) Issues

**Symptom**: "Model not responding"
```bash
# Check 9router is running
ps aux | grep 9router

# Check port
lsof -i :20128

# Restart 9router
pkill 9router
9router > ~/.9router/router.log 2>&1 &
```

### OpenRouter Issues

**Symptom**: "Invalid API key"
```bash
# Verify API key
echo $OPENROUTER_API_KEY

# Test directly
curl -s https://api.openrouter.ai/api/v1/auth/key \
  -H "Authorization: Bearer $OPENROUTER_API_KEY"
```

### OrcaRouter Issues

**Symptom**: "Authentication failed"
```bash
# Verify OrcaRouter key
echo $ORCAROUTER_API_KEY

# Check OrcaRouter is reachable
# (contact OrcaRouter support for endpoint)
```

### NVIDIA NIM Issues

**Symptom**: "Unauthorized"
```bash
# Verify NVIDIA API key
echo $NVIDIA_API_KEY

# Test endpoint
curl -s https://api.nvidia.com/v1/models \
  -H "Authorization: Bearer $NVIDIA_API_KEY"
```

### Ollama Issues

**Symptom**: "Connection refused"
```bash
# Check Ollama is running
ps aux | grep ollama

# Start Ollama
ollama serve

# Verify local endpoint
curl http://localhost:11434/api/models
```

---

## Real-World Examples

### Example 1: Cost-Optimized Setup
```yaml
model:
  default: "openrouter/auto"  # Cheap models
fallback:
  - provider: custom
    base_url: "http://localhost:20128/v1"
    model: "Job_Ops"
  - provider: custom
    base_url: "http://localhost:20128/v1"
    model: "ollama/qwen3.5"
```

### Example 2: Speed-Optimized Setup
```yaml
model:
  default: "Job_Ops"  # Combo router with throughput
fallback:
  - provider: custom
    base_url: "http://localhost:20128/v1"
    model: "nvidia/nemotron-3.5-bolt-e4b"
```

### Example 3: Private-First Setup
```yaml
model:
  default: "ollama/qwen3.5"  # Local first
fallback:
  - provider: custom
    base_url: "http://localhost:20128/v1"
    model: "Job_Ops"
```

### Example 4: Resilient Setup
```yaml
model:
  default: "Job_Ops"
fallback:
  - provider: "openrouter"
    model: "openrouter/auto"
  - provider: custom
    base_url: "http://localhost:20128/v1"
    model: "ollama/qwen3.5"
  - provider: custom
    base_url: "http://localhost:20128/v1"
    model: "nvidia/nemotron-3.5-lightning-30b-a3b"
```

---

## Monitoring & Debugging

### View Current Config
```bash
hermes config show
```

### Check Model Response
```bash
# Direct API call
curl -s http://localhost:20128/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "Job_Ops",
    "messages": [{"role": "user", "content": "Hello"}],
    "max_tokens": 100
  }' | jq
```

### View Available Models
```bash
# List all models in 9router
curl -s http://localhost:20128/v1/models | jq '.data[] | {id, owned_by}'

# Count by provider
curl -s http://localhost:20128/v1/models | jq '.data[] | .owned_by' | sort | uniq -c
```

### Check Provider Status
```bash
9router status
```

---

## Tips & Best Practices

✅ **DO**:
- Use Job_Ops combo for best overall experience
- Set up fallbacks for reliability
- Monitor API usage and costs
- Keep 9router updated

❌ **DON'T**:
- Leave plain text API keys in config files
- Use untested providers in production
- Ignore error messages about connectivity
- Run multiple router instances

---

## Support & References

- 9router docs: `9router --help`
- OpenRouter API: https://openrouter.ai/docs
- OrcaRouter: Contact your provider
- NVIDIA NIM: https://build.nvidia.com/
- Hermes docs: `hermes --help`
- Ollama: https://ollama.ai

---

## Next Steps

1. Choose your preferred routing strategy
2. Configure `~/.hermes/config.yaml` or use `hermes config set`
3. Add API keys to `~/.hermes/.env`
4. Test with `hermes chat`
5. Set up fallbacks for production use

**Happy routing! 🚀**
