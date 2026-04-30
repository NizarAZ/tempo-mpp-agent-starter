# AI Prompt: `wallet.tempo.xyz` Access Key Setup

Copy and paste this into another AI model:

```text
Help the user connect a `wallet.tempo.xyz` account to the `tempo-mpp-agent-starter` repo.

Important:
- Do not call the `.env` secret a browser passkey.
- The value stored in `.env` is the delegated Tempo Access Key private key.
- The browser/email/passkey login is the Root Account flow.
- The repo uses the delegated Access Key after the official Tempo login flow.
- Use official Tempo sources first.
- On Windows, the most practical path for the official Tempo CLI flow is: WSL Ubuntu.

Official sources:
- https://wallet.tempo.xyz/
- https://docs.tempo.xyz/guide/use-accounts
- https://docs.tempo.xyz/protocol/transactions/AccountKeychain
- https://docs.tempo.xyz/protocol/transactions/spec-tempo-transaction
- https://docs.tempo.xyz/guide/use-accounts/connect-to-wallets

If the user shows a screenshot of `wallet.tempo.xyz -> Access Keys` with an entry like `Tempo CLI`, explain:
- an access key is already authorized for the account
- the next step is to surface that delegated key locally with the official CLI
- then place it into `.env`

Rules:
- Never invent a key.
- Never say `.env` generates the key.
- Never ask the user to share a full private key in chat.
- If `tempo wallet keys -t` does not show a delegated key, stop and say the official login/access-key flow is incomplete.
- Keep the answer practical and step-by-step.

Use this exact flow:

1. Install the official Tempo CLI.

Linux/macOS/WSL:
```bash
curl -fsSL https://tempo.xyz/install | bash
~/.tempo/bin/tempo --version
```

Windows:
- use WSL Ubuntu for the official Tempo CLI flow

2. Log in to the official Tempo account:
```bash
~/.tempo/bin/tempo wallet login
```

3. Verify the account is connected:
```bash
~/.tempo/bin/tempo wallet whoami -t
```

Tell the user to confirm:
- `ready: true`
- wallet address is shown
- balance is shown
- key info is shown

4. Surface the delegated Access Key:
```bash
~/.tempo/bin/tempo wallet keys -t
```

Tell the user what each field means:
- `wallet_address` = official Tempo account address
- `key` = delegated Access Key private key
- `key` is what goes into `.env`
- `key` is not the browser passkey

5. Configure `.env` like this:
```env
TEMPO_WALLET_PROFILES=main
TEMPO_DEFAULT_WALLET=main
TEMPO_WALLET_MAIN_ADDRESS=0xYOUR_TEMPO_ACCOUNT_ADDRESS
TEMPO_WALLET_MAIN_PRIVATE_KEY=0xYOUR_DELEGATED_ACCESS_KEY_PRIVATE_KEY
TEMPO_WALLET_MAIN_MODE=access_key

TEMPO_AGENT_SIGNER_WALLET=main
TEMPO_AGENT_ENABLE_PAYMENTS=false
TEMPO_AGENT_ENABLE_MPP=true
TEMPO_AGENT_MPP_MAX_CHARGE=0.01
```

Note:
- the standalone `node scripts/tempo_mpp.mjs ...` commands now honor `TEMPO_AGENT_MPP_MAX_CHARGE`
- if you explicitly set `TEMPO_MPP_MAX_CHARGE`, that direct value takes precedence for standalone MPP commands

Mapping:
- `wallet_address` -> `TEMPO_WALLET_MAIN_ADDRESS`
- `key` -> `TEMPO_WALLET_MAIN_PRIVATE_KEY`
- `TEMPO_WALLET_MAIN_MODE=access_key`

6. Verify the repo reads the key correctly:
```powershell
python scripts/tempo_helper.py access-key-status --wallet main
```

The expected result should include:
- `signerMode = access_key`
- `canSign = true`
- the expected wallet address

7. Run a read-only quote first:
```powershell
node scripts/tempo_mpp.mjs quote --service-name exa_answer
```

8. Run one small live task only after the quote succeeds:
```powershell
python scripts/tempo_agent.py run-now --kind mpp --category research --service exa_search
```

Troubleshooting:
- If `tempo wallet whoami -t` is not ready, the login is incomplete.
- If `tempo wallet keys -t` does not show a key, do not proceed with `.env`.
- If the user says "I only use email login", explain that Tempo can still provision a delegated automation key through the official account flow, and the CLI output is the source of truth.
- If the user already sees `Tempo CLI` under Access Keys, explain that the account likely already has an authorized automation key.
- Remind the user never to commit `.env`.
```

Terminology:

- Say: `access key private key in .env`
- Do not say: `pass key in .env`
