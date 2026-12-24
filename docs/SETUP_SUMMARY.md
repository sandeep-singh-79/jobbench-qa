# ✅ Hermes + 9router Setup - Complete!

## 🎉 Your System Status

```
✅ Hermes CLI              v1.0.7
✅ 9router                 v0.6.3
✅ 9router Running         YES (port 20128)
✅ Accessible from Hermes  YES
✅ Total Models            263
✅ Providers               6 (combo, orca, nvidia, oc, openrouter, ollama)
```

## 🚀 Get Started in 30 Seconds

### Option 1: Use Combo Router (Recommended)
```bash
hermes config set model.default "Job_Ops"
hermes chat -m "Hello from combo router!"
```

### Option 2: Use OpenRouter
```bash
export OPENROUTER_API_KEY="sk-or-..."  # Set your API key
hermes config set model.default "openrouter/auto"
hermes chat -m "Hello from OpenRouter!"
```

### Option 3: Use OrcaRouter
```bash
export ORCAROUTER_API_KEY="..."  # Set your API key
hermes config set model.default "orcarouter/auto"
hermes chat -m "Hello from OrcaRouter!"
```

### Option 4: Use NVIDIA NIM
```bash
export NVIDIA_API_KEY="nvapi-..."  # Set your API key
hermes config set model.default "nvidia/nemotron-3.5-lightning-30b-a3b"
hermes chat -m "Hello from NVIDIA!"
```

### Option 5: Use Local Ollama
```bash
hermes config set model.default "ollama/qwen3.5"
hermes chat -m "Hello from local Ollama!"
```

---

## 📚 Documentation Created

Three comprehensive guides have been created for you:

### 1. **HERMES_9ROUTER_INTEGRATION.md**
   - Overview of your setup
   - Configuration approaches
   - Available models list
   - Troubleshooting guide
   - Quick start commands

### 2. **PROVIDER_CONFIGURATION.md**
   - Detailed setup for each provider
   - Combo Router (Job_Ops)
   - OpenRouter
   - OrcaRouter
   - NVIDIA NIM
   - Local Ollama
   - Fallback chain setup
   - Per-provider configuration
   - Real-world examples

### 3. **QUICK_REFERENCE.md**
   - Command cheat sheet
   - Configuration shortcuts
   - Testing commands
   - Troubleshooting steps
   - Useful aliases
   - Pro tips

---

## 🔑 Available Models

### Combo Router
```
Job_Ops - Intelligent multi-provider routing
```

### NVIDIA NIM (17 models)
```
- nvidia/minimaxai/minimax-m3.1-flash
- nvidia/nemotron-3.5-lightning-30b-a3b
- nvidia/nemotron-3.5-bolt-e4b
- And 14 more...
```

### OrcaRouter (217 models)
```
Orca routing across all their providers
```

### OpenRouter (8 models)
```
- openrouter/auto
- openrouter/anthropic/claude-opus
- openrouter/google/gemini-pro
- And more...
```

### Local Ollama (8 models)
```
- ollama/qwen3.5
- ollama/glm-5
- ollama/minimax-m3
- And 5 more...
```

---

## ⚙️ Configuration Options

### View Current Config
```bash
hermes config show
```

### Change Default Model
```bash
hermes config set model.default "Job_Ops"
```

### Edit Full Config
```bash
hermes config edit
```

### Set API Keys
```bash
nano ~/.hermes/.env
# Add:
# export OPENROUTER_API_KEY="sk-or-..."
# export NVIDIA_API_KEY="nvapi-..."
# export ORCAROUTER_API_KEY="..."
```

---

## 🧪 Testing Your Setup

### Quick Test
```bash
hermes chat -m "Hello" --model Job_Ops
```

### Test All Providers
```bash
# Combo
hermes chat -m "hi" --model Job_Ops

# OpenRouter
hermes chat -m "hi" --model openrouter/auto

# OrcaRouter
hermes chat -m "hi" --model orcarouter/auto

# NVIDIA
hermes chat -m "hi" --model nvidia/nemotron-3.5-lightning-30b-a3b

# Local Ollama
hermes chat -m "hi" --model ollama/qwen3.5
```

### Check 9router Status
```bash
ps aux | grep 9router
curl -s http://localhost:20128/v1/models | jq '.data | length'
```

---

## 🔍 Troubleshooting Quick Links

If you encounter "Model not responding":

1. **Check 9router is running**
   ```bash
   ps aux | grep 9router
   ```

2. **Check port is open**
   ```bash
   lsof -i :20128
   ```

3. **Test endpoint directly**
   ```bash
   curl -s http://localhost:20128/v1/models | jq '.data | length'
   ```

4. **Review Hermes config**
   ```bash
   hermes config show | grep -A5 "Model:"
   ```

5. **Check API keys if using remote providers**
   ```bash
   echo $OPENROUTER_API_KEY
   echo $NVIDIA_API_KEY
   echo $ORCAROUTER_API_KEY
   ```

---

## 📋 Checklist for Full Setup

- [ ] Review HERMES_9ROUTER_INTEGRATION.md
- [ ] Review PROVIDER_CONFIGURATION.md  
- [ ] Review QUICK_REFERENCE.md
- [ ] Choose your preferred routing strategy
- [ ] Configure `~/.hermes/config.yaml` or use `hermes config set`
- [ ] Add API keys to `~/.hermes/.env` if using remote providers
- [ ] Test with `hermes chat -m "test"`
- [ ] (Optional) Set up fallback providers in config
- [ ] (Optional) Configure per-provider timeouts

---

## 🎯 Recommended Configurations

### For Most Users (Best Performance)
```bash
hermes config set model.default "Job_Ops"
```
**Why**: Automatic routing, no configuration needed, works out of box

### For Cost Optimization
```bash
hermes config set model.default "openrouter/auto"
export OPENROUTER_API_KEY="sk-or-..."
```
**Why**: OpenRouter has competitive pricing

### For Speed
```bash
hermes config set model.default "nvidia/nemotron-3.5-bolt-e4b"
export NVIDIA_API_KEY="nvapi-..."
```
**Why**: NVIDIA models are very fast

### For Privacy (Local Only)
```bash
hermes config set model.default "ollama/qwen3.5"
```
**Why**: Completely local, zero cost, no API calls

### For Reliability
```bash
# Configure fallback chain in ~/.hermes/config.yaml
# (see PROVIDER_CONFIGURATION.md for details)
```
**Why**: Multiple fallbacks ensure service continues

---

## 🔗 Resources

- **Hermes Help**: `hermes --help`
- **9router Help**: `9router --help`
- **OpenRouter Docs**: https://openrouter.ai/docs
- **NVIDIA NIM**: https://build.nvidia.com/
- **Ollama**: https://ollama.ai

---

## 💡 Pro Tips

✨ **Create aliases for quick switching**:
```bash
alias h-combo="hermes --model Job_Ops chat"
alias h-openrouter="hermes --model openrouter/auto chat"
alias h-nvidia="hermes --model nvidia/nemotron-3.5-lightning-30b-a3b chat"
alias h-local="hermes --model ollama/qwen3.5 chat"

# Usage:
h-combo -m "message"
h-openrouter -m "message"
h-nvidia -m "message"
h-local -m "message"
```

🔄 **Keep 9router running in the background**:
```bash
# Add to crontab: @reboot nohup 9router > ~/.9router/router.log 2>&1 &
# Or use: brew services start 9router (if installed via brew)
```

📊 **Monitor your usage**:
```bash
hermes status --full
```

---

## ✅ You're All Set!

Your Hermes + 9router integration is ready to use. All 263 models from 6 different providers are available through 9router's intelligent routing.

**Start now**:
```bash
hermes chat
```

**Questions or issues?** Check the detailed guides:
- 📖 HERMES_9ROUTER_INTEGRATION.md
- 📖 PROVIDER_CONFIGURATION.md
- 📖 QUICK_REFERENCE.md

Happy routing! 🚀
