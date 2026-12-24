# Hermes + 9router Quick Reference

## Status & Testing

```bash
# Check 9router status
ps aux | grep 9router
lsof -i :20128

# Check Hermes status
hermes status

# List available models
curl -s http://localhost:20128/v1/models | jq '.data[] | {id, owned_by}' | head -20

# Test 9router connectivity
curl -s http://localhost:20128/v1/models | wc -l
```

## Configuration

```bash
# View current config
hermes config show

# Edit config
hermes config edit

# Set individual values
hermes config set model.default "Job_Ops"
hermes config set model.provider custom
hermes config set model.base_url "http://localhost:20128/v1"
hermes config set model.api_mode chat_completions

# View config paths
hermes config path          # Show config file location
hermes config env-path      # Show .env file location
```

## Running Hermes

```bash
# Interactive chat (default: Job_Ops combo)
hermes chat

# Send single message
hermes chat -m "Your message here"

# Use specific model
hermes chat -m "test" --model openrouter/auto
hermes chat -m "test" --model Job_Ops
hermes chat -m "test" --model ollama/qwen3.5
hermes chat -m "test" --model nvidia/nemotron-3.5-lightning-30b-a3b

# With reasoning enabled
hermes chat -m "test" --reasoning high

# Resume previous session
hermes --continue last-session-name
```

## Model Selection

### Via CLI
```bash
# Combo router (all providers, intelligent routing)
--model Job_Ops

# OpenRouter (200+ models)
--model openrouter/auto
--model openrouter/anthropic/claude-opus
--model openrouter/google/gemini-pro

# OrcaRouter (OrcaRouter's intelligent routing)
--model orcarouter/auto

# NVIDIA NIM
--model nvidia/minimaxai/minimax-m3.1-flash
--model nvidia/nemotron-3.5-lightning-30b-a3b
--model nvidia/nemotron-3.5-bolt-e4b

# Local Ollama
--model ollama/qwen3.5
--model ollama/glm-5
--model ollama/minimax-m3
```

### Via Config
```bash
# Set as default
hermes config set model.default "openrouter/auto"

# Then just run:
hermes chat -m "Uses OpenRouter by default"
```

## API Keys Setup

```bash
# Edit environment file
nano ~/.hermes/.env

# Add these lines:
export OPENROUTER_API_KEY="sk-or-..."
export ORCAROUTER_API_KEY="your-key"
export NVIDIA_API_KEY="nvapi-..."

# Reload shell
source ~/.hermes/.env
```

## Troubleshooting

```bash
# Check if 9router is running
pgrep -f 9router

# Start 9router
9router > ~/.9router/router.log 2>&1 &

# Stop 9router
pkill 9router

# View 9router logs
tail -f ~/.9router/router.log

# Test model directly
curl -X POST http://localhost:20128/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "Job_Ops",
    "messages": [{"role": "user", "content": "hi"}],
    "max_tokens": 50
  }' | jq
```

## Monitoring

```bash
# See hermes version
hermes --version

# Check all tools and skills
hermes chat -m "test" 2>&1 | grep -A 20 "Available Tools"

# View detailed status
hermes status --full

# Check configuration validity
hermes config check
```

## Common Recipes

### Setup combo router (best for most cases)
```bash
hermes config set model.default "Job_Ops"
hermes config set model.provider custom
hermes config set model.base_url "http://localhost:20128/v1"
hermes config set model.api_mode chat_completions
hermes chat -m "Hello from combo router!"
```

### Setup OpenRouter
```bash
export OPENROUTER_API_KEY="sk-or-..."
hermes config set model.default "openrouter/auto"
hermes config set model.provider custom
hermes config set model.base_url "http://localhost:20128/v1"
hermes chat -m "Hello from OpenRouter!"
```

### Setup local Ollama (zero cost)
```bash
# Start Ollama first
ollama serve

# Then in another terminal:
hermes config set model.default "ollama/qwen3.5"
hermes config set model.provider custom
hermes config set model.base_url "http://localhost:20128/v1"
hermes chat -m "Hello from local Ollama!"
```

### Test all providers
```bash
echo "Testing Combo Router..."
hermes chat -m "hi" --model Job_Ops 2>&1 | head -5

echo "Testing OpenRouter..."
hermes chat -m "hi" --model openrouter/auto 2>&1 | head -5

echo "Testing OrcaRouter..."
hermes chat -m "hi" --model orcarouter/auto 2>&1 | head -5

echo "Testing NVIDIA..."
hermes chat -m "hi" --model nvidia/nemotron-3.5-lightning-30b-a3b 2>&1 | head -5

echo "Testing Ollama..."
hermes chat -m "hi" --model ollama/qwen3.5 2>&1 | head -5
```

## Advanced Configurations

### Fallback chain (reliable setup)
```yaml
# In ~/.hermes/config.yaml
fallback:
  - provider: custom
    base_url: "http://localhost:20128/v1"
    model: "Job_Ops"
  - provider: "openrouter"
    model: "openrouter/auto"
  - provider: custom
    base_url: "http://localhost:20128/v1"
    model: "ollama/qwen3.5"
```

### Per-provider timeouts
```yaml
providers:
  custom:
    request_timeout_seconds: 60
    stale_timeout_seconds: 120
  openrouter:
    request_timeout_seconds: 45
  local-ollama:
    request_timeout_seconds: 300
```

### OpenRouter provider routing
```yaml
provider_routing:
  sort: "throughput"      # price, throughput, latency
  only: ["anthropic", "google"]
  ignore: ["deepinfra"]
  require_parameters: true
  data_collection: "deny"
```

## Performance Tuning

```bash
# Higher reasoning level
hermes chat -m "test" --reasoning high

# Faster responses (lower reasoning)
hermes chat -m "test" --reasoning off

# Specific turn limit
hermes chat -m "test" -t 5

# Session resume
hermes --continue session-name

# No context compression
hermes chat --ignore-rules
```

## Useful Environment Variables

```bash
# Override model for a session
export HERMES_MODEL="Job_Ops"

# Override provider
export HERMES_PROVIDER="custom"

# Override timeout
export HERMES_API_TIMEOUT=120

# Debug mode
export HERMES_DEBUG=1
```

## File Locations

```bash
# Config file
~/.hermes/config.yaml

# Environment variables
~/.hermes/.env

# Session data
~/.hermes/state.db

# 9router config
~/.9router/

# Hermes installation
~/.hermes/hermes-agent/

# Session logs
~/.hermes/*.log
```

## Useful Links

- Hermes CLI: `hermes --help`
- 9router: `9router --help`  
- OpenRouter: https://openrouter.ai
- Docs: `hermes setup` (interactive wizard)

## Still Having Issues?

1. **Check 9router is running**: `ps aux | grep 9router`
2. **Verify port is open**: `lsof -i :20128`
3. **Test endpoint directly**: `curl http://localhost:20128/v1/models`
4. **Check API keys**: `echo $OPENROUTER_API_KEY`, etc.
5. **Review config**: `hermes config show`
6. **Check logs**: `tail -f ~/.9router/router.log`

## Pro Tips

✨ **For best performance**:
- Use `Job_Ops` combo for automatic routing
- Keep 9router running in background
- Configure fallback providers
- Monitor API usage monthly

🔄 **For switching providers frequently**:
```bash
alias h-combo="hermes --model Job_Ops chat"
alias h-openrouter="hermes --model openrouter/auto chat"
alias h-ollama="hermes --model ollama/qwen3.5 chat"
alias h-nvidia="hermes --model nvidia/nemotron-3.5-lightning-30b-a3b chat"

# Then just use:
h-combo -m "message"
h-openrouter -m "message"
h-ollama -m "message"
h-nvidia -m "message"
```

Ready to go! 🚀
