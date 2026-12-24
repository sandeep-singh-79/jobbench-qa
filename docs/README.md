# Hermes + 9router Integration - Documentation Index

## ✅ All Systems Ready

Your Hermes CLI has been successfully integrated with 9router for access to:
- **263 models** across **7 providers**
- **OpenRouter** (200+ models)
- **OrcaRouter** (217 models)
- **NVIDIA NIM** (17 models)
- **Ollama** (8 local models)
- **Job_Ops** (Intelligent combo routing)
- Plus more via other integrations

---

## 📚 Documentation Guide

### For Quick Start → **[SETUP_SUMMARY.md](SETUP_SUMMARY.md)**
- 30-second setup
- System status check
- 5 quick start options
- Recommended configurations

### For Main Integration → **[HERMES_9ROUTER_INTEGRATION.md](HERMES_9ROUTER_INTEGRATION.md)**
- Complete setup overview
- Configuration approaches
- Available models list
- Troubleshooting guide
- Next steps

### For Provider Details → **[PROVIDER_CONFIGURATION.md](PROVIDER_CONFIGURATION.md)**
- Individual provider setup
- Combo Router (Job_Ops)
- OpenRouter
- OrcaRouter
- NVIDIA NIM
- Local Ollama
- Fallback chains
- Real-world examples

### For Quick Reference → **[QUICK_REFERENCE.md](QUICK_REFERENCE.md)**
- Command cheat sheet
- Configuration shortcuts
- Testing commands
- Troubleshooting steps
- Useful aliases
- Pro tips

### For MCP Pilot Operations → **[MCP_DISCOVERY_RUNBOOK.md](MCP_DISCOVERY_RUNBOOK.md)**
- Native-only rollback procedure
- Pilot KPI signoff gate
- Hardening regression matrix
- Tier promotion status (Tier 2 on, Tier 3 opt-in)

---

## 🚀 Quick Start

```bash
# Set combo router as default
hermes config set model.default "Job_Ops"

# Start chatting
hermes chat

# Or send a message
hermes chat -m "Hello from 9router!"
```

---

## 🎯 Choose Your Path

**Just want to get started?**
→ Read [SETUP_SUMMARY.md](SETUP_SUMMARY.md)

**Need detailed provider info?**
→ Read [PROVIDER_CONFIGURATION.md](PROVIDER_CONFIGURATION.md)

**Looking for specific commands?**
→ Read [QUICK_REFERENCE.md](QUICK_REFERENCE.md)

**Need MCP rollback/KPI controls?**
→ Read [MCP_DISCOVERY_RUNBOOK.md](MCP_DISCOVERY_RUNBOOK.md)

**Want the full technical details?**
→ Read [HERMES_9ROUTER_INTEGRATION.md](HERMES_9ROUTER_INTEGRATION.md)

---

## 📋 Setup Checklist

- [ ] Review **SETUP_SUMMARY.md**
- [ ] Choose routing strategy (Combo Router recommended)
- [ ] Run: `hermes config set model.default "Job_Ops"`
- [ ] Test: `hermes chat -m "Hello"`
- [ ] (Optional) Configure additional providers
- [ ] (Optional) Set up fallback chain

---

## 🔑 Available Models at a Glance

```
Job_Ops                                    # Intelligent combo routing
nvidia/nemotron-3.5-lightning-30b-a3b     # Fast NVIDIA model
openrouter/auto                            # OpenRouter auto-select
orcarouter/auto                            # OrcaRouter auto-select
ollama/qwen3.5                             # Local model (zero cost)
...and 258 more models
```

---

## 🧪 Testing

**Quick test:**
```bash
hermes chat -m "hi" --model Job_Ops
```

**Test all providers:**
```bash
hermes chat -m "hi" --model openrouter/auto
hermes chat -m "hi" --model orcarouter/auto
hermes chat -m "hi" --model nvidia/nemotron-3.5-lightning-30b-a3b
hermes chat -m "hi" --model ollama/qwen3.5
```

---

## 🔍 System Status

✅ Hermes CLI v1.0.7
✅ 9router v0.6.3 (running)
✅ Port 20128 (accessible)
✅ 263 models available
✅ 7 providers configured
✅ Job_Ops combo router ready

---

## 💡 Pro Tips

**Switch providers with aliases:**
```bash
alias h-combo="hermes --model Job_Ops chat"
alias h-openrouter="hermes --model openrouter/auto chat"
alias h-nvidia="hermes --model nvidia/nemotron-3.5-lightning-30b-a3b chat"
alias h-local="hermes --model ollama/qwen3.5 chat"

# Usage:
h-combo -m "message"
h-openrouter -m "message"
```

**Keep 9router running:**
```bash
# Add to ~/.zshrc or ~/.bashrc:
pgrep -f 9router > /dev/null || nohup 9router > ~/.9router/router.log 2>&1 &
```

---

## 🆘 Troubleshooting

**"Model not responding"**
1. Check 9router: `ps aux | grep 9router`
2. Check port: `lsof -i :20128`
3. Test endpoint: `curl -s http://localhost:20128/v1/models | jq '.data | length'`

**"Connection refused"**
1. Restart 9router: `pkill 9router; 9router > ~/.9router/router.log 2>&1 &`
2. Wait 2-3 seconds for startup
3. Test again: `hermes chat -m "test"`

**Other issues?**
→ See troubleshooting sections in the detailed guides

---

## 📞 Support Resources

- **Hermes Help**: `hermes --help`
- **9router Help**: `9router --help`
- **OpenRouter Docs**: https://openrouter.ai/docs
- **NVIDIA NIM**: https://build.nvidia.com/
- **Ollama**: https://ollama.ai

---

## 🎉 You're All Set!

Your integration is complete and tested. All 263 models from 7 providers are ready to use through 9router's intelligent routing.

**Start now:**
```bash
hermes chat
```

**Happy routing! 🚀**
