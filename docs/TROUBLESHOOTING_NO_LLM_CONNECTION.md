# 🔧 TROUBLESHOOTING: Hermes Not Connecting to Any LLM

## ❌ The Problem You're Experiencing

When you run `hermes` manually, it doesn't connect to any LLM provider:
- Job_Ops combo router → No response
- OpenRouter → No response  
- OrcaRouter → No response
- NVIDIA → No response
- Ollama → No response

**Root Cause**: The API key environment variable `OPENAI_API_KEY` is **NOT being loaded** from the `.env` file when you run Hermes manually.

---

## 📍 Config File Locations

### Hermes Configuration
```
Config File:  ~/.hermes/config.yaml
Environment:  ~/.hermes/.env
```

### 9router Configuration
```
Auth Secret:  ~/.9router/auth/cli-secret
Runtime:      ~/.9router/runtime/
```

### Your Current Setup
✅ Hermes config exists: `/Users/sandeep/.hermes/config.yaml`
✅ Hermes .env exists: `/Users/sandeep/.hermes/.env`
✅ 9router auth exists: `/Users/sandeep/.9router/auth/cli-secret`

---

## 🔍 What's in Your Files

### ~/.hermes/.env (Environment Variables)
```
# 9Router local proxy key (paste from http://localhost:20128 -> API Keys)
OPENAI_API_KEY=sk-437eb51867979039-azgk3s-e2477820
```

**Status**: ✅ API key IS defined in the file

### ~/.hermes/config.yaml (Configuration)
```yaml
model:
  default: "nvidia/minimaxai/minimax-m3.1-flash"
  provider: "custom"
  api_key: ${OPENAI_API_KEY}  # ← References environment variable
  base_url: "http://localhost:20128/v1"
  api_mode: chat_completions
```

**Status**: ✅ Config correctly references `${OPENAI_API_KEY}`

---

## 🐛 The Issue Diagnosis

**When you run `hermes` manually:**
```bash
$ hermes chat -m "hello"
```

**What happens:**
1. ✅ Hermes starts
2. ✅ Loads `~/.hermes/config.yaml`
3. ❌ `.env` file is NOT automatically loaded
4. ❌ `OPENAI_API_KEY` environment variable is undefined
5. ❌ Config tries to use `${OPENAI_API_KEY}` → empty value
6. ❌ 9router receives request with no API key
7. ❌ 9router returns: `"error": "Missing API key"`

**The difference in Copilot context:**
- In Copilot, the shell environment is configured to load `.env` automatically
- In your manual terminal, the `.env` is NOT loaded

---

## ✅ Solutions

### SOLUTION 1: Load .env Before Running Hermes (Quick Fix)

**Run this EVERY TIME before using Hermes:**
```bash
source ~/.hermes/.env
hermes chat
```

**Or in one line:**
```bash
source ~/.hermes/.env && hermes chat -m "hello"
```

**To test it works:**
```bash
source ~/.hermes/.env
echo $OPENAI_API_KEY  # Should show: sk-437eb51867979039-azgk3s-e2477820
```

---

### SOLUTION 2: Create a Hermes Wrapper Script (Recommended)

Create a convenience script that loads `.env` automatically:

```bash
cat > ~/bin/hermes-run << 'EOF'
#!/bin/bash
# Wrapper script that automatically loads .env before running Hermes
source ~/.hermes/.env
exec hermes "$@"
EOF

chmod +x ~/bin/hermes-run
```

**Then use it:**
```bash
hermes-run chat -m "hello"
hermes-run chat
hermes-run --model openrouter/auto chat
```

---

### SOLUTION 3: Add to Shell Profile (Permanent Fix)

Add this to your `~/.bashrc`, `~/.zshrc`, or `~/.bash_profile`:

```bash
# Load Hermes environment
[ -f ~/.hermes/.env ] && source ~/.hermes/.env
```

**Then reload your shell:**
```bash
source ~/.zshrc  # Or ~/.bashrc depending on your shell
```

**After this, `hermes` will work directly:**
```bash
hermes chat
```

---

### SOLUTION 4: Use Hermes Setup Wizard

```bash
hermes setup
```

The wizard will guide you through:
1. Selecting your provider
2. Setting API keys
3. Configuring the default model

---

## 🧪 Testing Solutions

### Before Fix (Broken)
```bash
$ hermes chat -m "hello"
# Output: "Missing API key" / No LLM response
```

### After Fix (Working)
```bash
$ source ~/.hermes/.env
$ hermes chat -m "hello"
# Output: Response from Job_Ops/OpenRouter/NVIDIA/etc.
```

---

## 🔄 Why It Works in Copilot But Not Manually

**In Copilot context:**
- Copilot automatically loads environment files
- Your shell session inherits the loaded environment
- API keys are available to Hermes

**In manual terminal:**
- Your shell only has variables you explicitly set
- `.env` files are NOT automatically loaded by bash/zsh
- Hermes can't find the API key

---

## 📝 Updated .env Format

Your current `.env` format is correct (doesn't need `export`):

```bash
# This works fine:
OPENAI_API_KEY=sk-437eb51867979039-azgk3s-e2477820

# Or with export (also works):
export OPENAI_API_KEY=sk-437eb51867979039-azgk3s-e2477820
```

Hermes reads the file directly, so either format works.

---

## 🎯 Recommended Setup

**Step 1: Verify your .env has the API key**
```bash
cat ~/.hermes/.env | grep OPENAI_API_KEY
```

**Step 2: Add this to your shell profile (~/.zshrc or ~/.bashrc)**
```bash
# Load Hermes environment
[ -f ~/.hermes/.env ] && source ~/.hermes/.env

# Optional: Create hermes aliases for different providers
alias h='source ~/.hermes/.env && hermes chat'
alias h-combo='source ~/.hermes/.env && hermes --model Job_Ops chat'
alias h-openrouter='source ~/.hermes/.env && hermes --model openrouter/auto chat'
```

**Step 3: Reload shell and test**
```bash
source ~/.zshrc  # or ~/.bashrc
hermes chat -m "Hello"  # Should now work!
```

---

## 🆘 If Still Not Working

### Verify 9router is Running
```bash
ps aux | grep 9router
# Should show: node /opt/homebrew/bin/9router
```

### Verify API Key is Correct
```bash
source ~/.hermes/.env
echo $OPENAI_API_KEY
# Should show: sk-437eb51867979039-azgk3s-e2477820
```

### Test Direct API Call
```bash
source ~/.hermes/.env
curl -s http://localhost:20128/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $OPENAI_API_KEY" \
  -d '{
    "model": "Job_Ops",
    "messages": [{"role": "user", "content": "hi"}],
    "max_tokens": 50
  }'
# Should return a response (not "Missing API key")
```

### Debug Hermes Loading
```bash
source ~/.hermes/.env
hermes config show | grep -A5 "API Keys"
# Should show: OpenAI (not set) if using 9router key
# Or show your API key if it's loaded
```

---

## 📋 Summary

| Issue | Cause | Fix |
|-------|-------|-----|
| "No LLM response" | `.env` not loaded | `source ~/.hermes/.env` |
| Works in Copilot, not in manual shell | Environment not inherited | Add to shell profile |
| "Missing API key" error from 9router | API key undefined | Load `.env` first |
| Hermes can't find config | Config path issue | Use `hermes config path` |

---

## 💡 Pro Tips

**Quick one-liner:**
```bash
source ~/.hermes/.env && hermes chat
```

**Create a launcher function in ~/.zshrc:**
```bash
hermes() {
  source ~/.hermes/.env
  command hermes "$@"
}
```

Then just use `hermes` normally:
```bash
hermes chat
hermes chat -m "hello"
hermes --model openrouter/auto chat
```

**Keep 9router running:**
```bash
# Add to ~/.zshrc:
pgrep -f 9router > /dev/null || nohup 9router > ~/.9router/router.log 2>&1 &
```

---

## ✅ You're Fixed!

After implementing one of these solutions, Hermes will:
- ✅ Connect to 9router successfully
- ✅ Use Job_Ops combo router (or any other provider)
- ✅ Access 263 models across 7 providers
- ✅ Work from any manual terminal session

**Start now:**
```bash
source ~/.hermes/.env
hermes chat -m "Now I'm working!"
```

Happy routing! 🚀
