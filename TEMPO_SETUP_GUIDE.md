# TEMPO_SETUP_GUIDE.md

Last updated: March 31, 2026

This guide is the single source of truth for setting up and running the `tempo-mpp-agent-starter` repo on mainnet. Follow every step in order. Do not skip ahead.

---

## Risks First

- Every live MPP action spends real mainnet funds.
- Rewards, eligibility, and snapshot rules remain `unknown`.
- Never commit `.env`.
- Never share private keys or access keys in chat.
- Always run a read-only quote before any live execution.

---

## Part 1 — Prerequisites

### 1.1 Required tools

- Windows with WSL Ubuntu (recommended for Tempo CLI)
- Node.js >= 18
- Python >= 3.10
- Git

### 1.2 Install Node dependencies

In the repo root (PowerShell or WSL):

```bash
npm install
```

### 1.3 Install Python dependencies (if any scripts require them)

```bash
pip install requests
```

---

## Part 2 — Official Tempo CLI Setup (WSL)

All CLI steps must run inside WSL Ubuntu, not PowerShell directly.

### 2.1 Install the Tempo CLI

```bash
curl -fsSL https://tempo.xyz/install | bash
~/.tempo/bin/tempo --version
```

Confirm a version number is printed before continuing.

### 2.2 Log in to your Tempo account

```bash
~/.tempo/bin/tempo wallet login
```

This will open a browser authentication flow. Complete it fully. The CLI session must be established before any key surfacing will work.

### 2.3 Verify the account is connected

```bash
~/.tempo/bin/tempo wallet whoami -t
```

Expected output must include:
- `ready: true`
- Your wallet address
- A visible balance

Stop here if `ready` is not `true`.

### 2.4 Surface the delegated access key

```bash
~/.tempo/bin/tempo wallet keys -t
```

Expected output includes:
- `wallet_address` — your root Tempo account address
- `key` — the delegated access key private key (this goes into `.env`)
- `spending_limit` with a real `limit` and `remaining` value (not zero)
- `expires_at` — a future date

**If the output shows no keys or zero spending limit values, stop. Do not proceed to `.env` configuration. The key is not registered on-chain.**

Key field mapping:
- `wallet_address` → `TEMPO_WALLET_MAIN_ADDRESS`
- `key` → `TEMPO_WALLET_MAIN_PRIVATE_KEY`

---

## Part 3 — Environment Configuration

### 3.1 Copy the example file

```powershell
copy .env.example .env
```

Or in WSL:

```bash
cp .env.example .env
```

### 3.2 Fill in `.env`

Open `.env` and set the following values exactly:

```env
TEMPO_WALLET_PROFILES=main
TEMPO_DEFAULT_WALLET=main

TEMPO_WALLET_MAIN_ADDRESS=0xYOUR_WALLET_ADDRESS_FROM_WHOAMI
TEMPO_WALLET_MAIN_PRIVATE_KEY=0xYOUR_DELEGATED_KEY_FROM_KEYS_OUTPUT
TEMPO_WALLET_MAIN_MODE=access_key

TEMPO_AGENT_SIGNER_WALLET=main
TEMPO_AGENT_ENABLE_PAYMENTS=false
TEMPO_AGENT_ENABLE_MPP=true
TEMPO_AGENT_MPP_MAX_CHARGE=0.01
```

Rules:
- `TEMPO_WALLET_MAIN_ADDRESS` must match `wallet_address` from `tempo wallet keys -t` exactly.
- `TEMPO_WALLET_MAIN_PRIVATE_KEY` must match `key` from `tempo wallet keys -t` exactly.
- `TEMPO_WALLET_MAIN_MODE` must be `access_key`.
- Never use the root wallet private key here. Only the delegated access key.

### 3.3 Verify the key is being read correctly

```powershell
python scripts/tempo_helper.py access-key-status --wallet main
```

Expected output:
- `signerMode = access_key`
- `canSign = true`
- Signer address matches the delegated key address from `tempo wallet keys -t`

**If `canSign` is false or the address is `0x000...000`, stop. The `.env` key does not match the registered on-chain key.**

---

## Part 4 — Safe Verification Checks

Complete all three checks before any live execution.

### 4.1 Check agent status

```powershell
python scripts/tempo_agent.py status
```

Review the output. Confirm the wallet profile and signer are shown correctly.

### 4.2 Read-only quote

```powershell
node scripts/tempo_mpp.mjs quote --service-name exa_answer
```

This does not spend funds. Expected output includes a quoted amount in USDC.e and `maxCharge` within your configured cap.

**If the quote fails, do not proceed to live execution.**

### 4.3 Second quote for confirmation

```powershell
node scripts/tempo_mpp.mjs quote --service-name exa_search
```

Both quotes must succeed before moving to Part 5.

---

## Part 5 — Live Execution

Only proceed here after all Part 4 checks pass.

### 5.1 Single live test

```powershell
python scripts/tempo_agent.py run-now --kind mpp --category research --service exa_search
```

Expected: the action completes without a revert. A small USDC.e amount is spent.

If this reverts with `AccountKeychainError(KeyNotFound)`:
- Confirm `tempo wallet keys -t` still shows the key with a non-zero spending limit.
- Confirm `.env` `TEMPO_WALLET_MAIN_PRIVATE_KEY` matches the `key` field exactly.
- Confirm `access-key-status` returns `canSign: true` and a non-zero signer address.
- Do not change signer construction code. The repo's access_key signer model is correct.
- If all three match and the revert persists, report to Tempo support with the root wallet address, delegated key address, RPC endpoint, and exact revert message.

### 5.2 Start the randomized loop (optional, after 5.1 succeeds)

```powershell
.\scripts\start_tempo_agent_mpp_random_full.ps1
```

### 5.3 Stop the loop

```powershell
python scripts/tempo_agent.py stop
```

---

## Part 6 — Daily Spend Cap Configuration

The agent trims the daily plan automatically if estimated spend would exceed the cap.

Recommended safe starting values in `.env`:

```env
TEMPO_AGENT_MIN_DAILY_ACTIONS=2
TEMPO_AGENT_MAX_DAILY_ACTIONS=3
TEMPO_AGENT_DAILY_MAX_SPEND_USDC=0.10
TEMPO_AGENT_MPP_MAX_CHARGE=0.01
```

Full live pool values (only after stable operation confirmed):

```env
TEMPO_AGENT_MIN_DAILY_ACTIONS=8
TEMPO_AGENT_MAX_DAILY_ACTIONS=14
TEMPO_AGENT_DAILY_MAX_SPEND_USDC=1.00
TEMPO_AGENT_MPP_MAX_CHARGE=0.06
```

---

## Part 7 — Provider Reference

### Live-safe providers

| Provider | Services | Verified Quote |
|---|---|---|
| Exa | `exa_search`, `exa_contents`, `exa_answer` | 0.005 / 0.005 / 0.01 USDC.e |
| Parallel | `parallel_search`, `parallel_extract` | 0.01 / 0.01 USDC.e |
| Perplexity | `perplexity_embed`, `perplexity_search` | 0.001 / 0.00575 USDC.e |
| Fal | `fal_flux_schnell` | 0.003 USDC.e |
| StableEmail | `stableemail_send` | 0.02 USDC.e |
| StableTravel | `stabletravel_flights` | 0.054 USDC.e |
| StableEnrich | `stableenrich_search` | 0.02 USDC.e |

### Manual-only

- `openai_embeddings` — uses `session` deposit flow, not standard `charge`

### Blocked

- `browserbase_search` — non-standard challenge response
- `browserbase_fetch` — non-standard challenge response

---

## Part 8 — Safety Rules

- Never commit `.env`
- Never publish private keys, access keys, state files, logs, or CSV histories
- Never invent or hardcode a key value
- Never run live execution before the read-only quote succeeds
- Never change signer construction code to work around a `KeyNotFound` error — that is an on-chain registration issue, not a code bug
- Treat all spend caps as safety rails, not guarantees

---

## Part 9 — Key Files Reference

| File | Purpose |
|---|---|
| `.env` | Local secrets and agent config — never commit |
| `.env.example` | Public-safe config template |
| `TEMPO_AGENT.md` | Full operator guide and command reference |
| `playbook.md` | Provider catalog, capability matrix, live autopilot model |
| `ACCESS_KEY_SETUP.md` | AI prompt for the wallet.tempo.xyz → access key flow |
| `scripts/tempo_agent.py` | Main agent entrypoint |
| `scripts/tempo_mpp.mjs` | MPP quote and payment runner |
| `scripts/tempo_profiles.mjs` | Wallet profile and signer construction |
| `scripts/tempo_helper.py` | Access key status and RPC verification helpers |

---

## Appendix — Known Issues and Resolutions

### `AccountKeychainError(KeyNotFound)` on live execution

Symptoms:
- Read-only quotes succeed
- `access-key-status` shows `canSign: true` and a real signer address
- Live transfer reverts on-chain

Confirmed non-causes:
- RPC endpoint mismatch (both CLI and SDK use `https://rpc.presto.tempo.xyz`)
- Wrong signer construction (the repo's `access_key` mode is correct)
- Max charge config mismatch (fixed in `tempo_mpp.mjs`)

Most likely cause:
- The delegated key registration transaction landed on-chain but the keychain contract is returning zero metadata when queried by the SDK directly, while the CLI resolves it through a separate API path.

Resolution path:
- Confirm key appears in `tempo wallet keys -t` with non-zero spending limit and future expiry.
- Confirm `.env` key matches exactly.
- Confirm `access-key-status` returns non-zero signer address.
- If all match and revert persists, escalate to Tempo Discord with: root wallet address, delegated key address, RPC, and exact revert message.
