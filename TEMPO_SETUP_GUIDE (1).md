# Tempo MPP Starter Setup Guide

This guide explains what to install from the beginning and how to connect a Tempo wallet to this repository.

## 1. What You Need to Install

If you are on Windows, the recommended path is:

1. WSL Ubuntu
2. Node.js and npm
3. Python 3
4. Tempo CLI

## 2. Install WSL Ubuntu on Windows

Use WSL because the official Tempo CLI flow works best there.

After installing WSL Ubuntu, open your Ubuntu terminal and check that it works:

```bash
uname -a
```

## 3. Install Node.js and npm

Check if Node.js is already installed:

```bash
node -v
npm -v
```

If those commands do not work, install Node.js first.

## 4. Install Python 3

Check Python:

```bash
python3 --version
```

If it is missing, install Python 3.

## 5. Install the Official Tempo CLI

Run:

```bash
curl -fsSL https://tempo.xyz/install | bash
~/.tempo/bin/tempo --version
```

## 6. Install Repo Dependencies

Inside this repository, run:

```bash
npm ci
```

## 7. Log In to Your Official Tempo Wallet

Run:

```bash
~/.tempo/bin/tempo wallet login
```

This connects your machine to your official Tempo wallet account.

## 8. Verify the Wallet

Run:

```bash
~/.tempo/bin/tempo wallet whoami -t
```

You should confirm:

- `ready: true`
- your wallet address is shown
- balance information is shown
- key information is shown

## 9. Show the Delegated Access Key

Run:

```bash
~/.tempo/bin/tempo wallet keys -t
```

You should see values such as:

- `wallet_address`
- `address`
- `key`
- `spending_limit`
- `expires_at`

Important:

- `wallet_address` is your Tempo account address
- `key` is the delegated access key private key
- this `key` is what goes into `.env`
- this is not the browser login itself

## 10. Configure `.env`

Use the values from `tempo wallet whoami -t` or `tempo wallet keys -t` and configure:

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

Mapping:

- `wallet_address` -> `TEMPO_WALLET_MAIN_ADDRESS`
- `key` -> `TEMPO_WALLET_MAIN_PRIVATE_KEY`
- `TEMPO_WALLET_MAIN_MODE=access_key`

## 11. Verify the Repo Reads the Key Correctly

Run:

```bash
python3 scripts/tempo_helper.py access-key-status --wallet main
```

You want to see:

- `signerMode: access_key`
- `canSign: true`

## 12. Run a Read-Only Check First

Run:

```bash
node scripts/tempo_mpp.mjs quote --service-name exa_search
```

This does not spend funds. It only checks the quote/challenge flow.

## 13. Run One Small Live Task

Only after the checks succeed:

```bash
python3 scripts/tempo_agent.py run-now --kind mpp --category research --service exa_search
```

## 14. Start and Stop the Agent Loop

Start:

```bash
python3 scripts/tempo_agent.py run-loop
```

Stop:

```bash
python3 scripts/tempo_agent.py stop
```

## 15. Important Troubleshooting Note

If the delegated access key shown by:

```bash
~/.tempo/bin/tempo wallet whoami -t
```

is different from the key stored in `.env`, update `.env` with the current delegated access key.

If the keys do not match, read-only quote commands may still work, but live transactions can fail with:

```text
AccountKeychainError(KeyNotFound)
```

## 16. Safety Notes

- Never commit your real `.env`
- Never share your delegated access key private key publicly
- Treat the delegated access key private key as sensitive
- Test with read-only quote commands before any live task
