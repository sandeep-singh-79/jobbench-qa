# Hermes + 9router Complete Documentation

## 📂 Project Structure
```
~/Projects/hermes-job-ops/
├── docs/
│   ├── INDEX.md (this file)
│   ├── README.md
│   ├── SETUP_SUMMARY.md
│   ├── SETUP_COMPLETE_AND_FIXED.md
│   ├── HERMES_9ROUTER_INTEGRATION.md
│   ├── PROVIDER_CONFIGURATION.md
│   ├── QUICK_REFERENCE.md
│   ├── MCP_DISCOVERY_RUNBOOK.md
│   └── TROUBLESHOOTING_NO_LLM_CONNECTION.md
```

## 📚 Documentation Guide

### For Quick Start → [SETUP_SUMMARY.md](SETUP_SUMMARY.md)
- 30-second setup
- System status check
- 5 quick start options
- Recommended configurations

### For Setup Completion Info → [SETUP_COMPLETE_AND_FIXED.md](SETUP_COMPLETE_AND_FIXED.md)
- What was fixed
- Config file locations
- Complete feature list
- Verification checklist

### For Troubleshooting → [TROUBLESHOOTING_NO_LLM_CONNECTION.md](TROUBLESHOOTING_NO_LLM_CONNECTION.md)
- Why Hermes wasn't connecting
- Root cause explanation
- Solutions (4 different approaches)
- Testing steps

### For Navigation → [README.md](README.md)
- Documentation index
- System status
- Quick start guide
- Choose your path

### For Main Integration → [HERMES_9ROUTER_INTEGRATION.md](HERMES_9ROUTER_INTEGRATION.md)
- Complete setup overview
- Configuration approaches
- Available models list
- Troubleshooting guide

### For Provider Details → [PROVIDER_CONFIGURATION.md](PROVIDER_CONFIGURATION.md)
- Individual provider setup
- Combo Router (Job_Ops)
- OpenRouter
- OrcaRouter
- NVIDIA NIM
- Local Ollama
- Fallback chains
- Real-world examples

### For Quick Reference → [QUICK_REFERENCE.md](QUICK_REFERENCE.md)
- Command cheat sheet
- Configuration shortcuts
- Testing commands
- Troubleshooting steps
- Useful aliases
- Pro tips

### For MCP Pilot Operations → [MCP_DISCOVERY_RUNBOOK.md](MCP_DISCOVERY_RUNBOOK.md)
- Native-only rollback procedure
- Pilot KPI signoff gate
- Hardening regression matrix
- Tier promotion status (Tier 2 on, Tier 3 opt-in)

## 🚀 Quick Start

```bash
# Start Hermes (now fully configured)
hermes chat

# Or use aliases
h "Quick message"
h-combo "Use combo router"
h-local "Use local Ollama"
h-openrouter "Use OpenRouter"
```

## 🎯 Choose Your Path

**Just want to get started?**
→ [SETUP_SUMMARY.md](SETUP_SUMMARY.md)

**Want to understand what was fixed?**
→ [SETUP_COMPLETE_AND_FIXED.md](SETUP_COMPLETE_AND_FIXED.md)

**Had connection issues?**
→ [TROUBLESHOOTING_NO_LLM_CONNECTION.md](TROUBLESHOOTING_NO_LLM_CONNECTION.md)

**Need detailed provider info?**
→ [PROVIDER_CONFIGURATION.md](PROVIDER_CONFIGURATION.md)

**Need MCP pilot rollback/KPIs?**
→ [MCP_DISCOVERY_RUNBOOK.md](MCP_DISCOVERY_RUNBOOK.md)

**Looking for specific commands?**
→ [QUICK_REFERENCE.md](QUICK_REFERENCE.md)

**Want the full technical details?**
→ [HERMES_9ROUTER_INTEGRATION.md](HERMES_9ROUTER_INTEGRATION.md)

## ✅ System Status

✅ Hermes CLI v1.0.7
✅ 9router v0.6.3
✅ 263 models available
✅ 7 providers configured
✅ All providers connected ✅ FIXED

## 🔑 Key Configuration Files

```
~/.hermes/config.yaml      Main Hermes configuration
~/.hermes/.env             API keys (OPENAI_API_KEY=sk-...)
~/.9router/auth/cli-secret 9router authentication
~/.zshrc                   Shell config (auto-loads .env)
```

## 📞 Support

For specific issues, refer to the relevant documentation file:
- Connection issues → TROUBLESHOOTING_NO_LLM_CONNECTION.md
- Provider setup → PROVIDER_CONFIGURATION.md
- Commands → QUICK_REFERENCE.md
- Full setup info → SETUP_COMPLETE_AND_FIXED.md

---

**All documentation is in this folder. Start with README.md or SETUP_SUMMARY.md!**
