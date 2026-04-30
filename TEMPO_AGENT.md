# Tempo Agent

Last updated: March 21, 2026

## Goal

Mainnet-only MPP agent with randomized execution across the full live-safe provider and capability pool, bounded by a hard daily spend cap.

## Important Setup Note

For this repository, the recommended mainnet path is the official Tempo account flow via `wallet.tempo.xyz`, followed by an access-key setup for automation.

- Use the official Tempo account as `main`
- Use a delegated access key if you want automated mainnet execution
- Do not present Rabby or MetaMask as the default setup path for this repo
- Tempo may support multiple account paths in general, but this project is documented around the `wallet.tempo.xyz` / passkey / access-key workflow

## Risks First

- Rewards, eligibility, and snapshot rules remain `unknown`
- The agent uses real mainnet funds
- `openai_embeddings` stays outside live autopilot because it uses a `session` deposit flow
- `browserbase_search` and `browserbase_fetch` remain blocked until their challenge flow is standardized
- Without `TEMPO_MPP_EMAIL_TO`, email tasks will not deliver to your own inbox
- `TEMPO_MPP_EMAIL_FALLBACK_TO` can be used as a backup inbox if the primary recipient is rejected

## Optional Manual Companion Actions

- `.tempo` domain purchase is a reasonable manual companion action next to MPP automation
- for this repository, document the domain-buy path around `wallet.tempo.xyz` plus InfinityName
- do not frame Rabby or MetaMask as the default purchase path for this repo's documented mainnet setup
- example referral link for InfinityName:
  - `https://infinityname.com?ref=0x62ecabc2a9e3987a96cb977fea7fc05c003f70bf`

## Active Operating Mode

- Payments: `false`
- MPP: `true`
- Categories: `travel,email,research,shopping,creative`
- Workflow pool: full live-safe random mix across single-step research, wallet-style tasks, and capability combinations
- Per-challenge MPP cap: `0.06 USDC.e`
- Planned daily budget cap: `1.00 USDC`
- Slot window: randomized between `09:00` and `22:00`
- Workflow step gap: `180s`

## Relevant Environment Options

```env
TEMPO_WALLET_PROFILES=main
TEMPO_DEFAULT_WALLET=main
TEMPO_WALLET_MAIN_ADDRESS=0xYOUR_TEMPO_ACCOUNT_ADDRESS
TEMPO_WALLET_MAIN_PRIVATE_KEY=0xYOUR_DELEGATED_ACCESS_KEY_PRIVATE_KEY
TEMPO_WALLET_MAIN_MODE=access_key
TEMPO_AGENT_SIGNER_WALLET=main
TEMPO_AGENT_ENABLE_PAYMENTS=false
TEMPO_AGENT_ENABLE_MPP=true
TEMPO_AGENT_FEE_TOKEN=USDC.e
TEMPO_AGENT_MIN_DAILY_ACTIONS=8
TEMPO_AGENT_MAX_DAILY_ACTIONS=14
TEMPO_AGENT_DAILY_MAX_SPEND_USDC=1
TEMPO_AGENT_ACTIVE_START_HOUR=9
TEMPO_AGENT_ACTIVE_END_HOUR=22
TEMPO_AGENT_MPP_CATEGORIES=travel,email,research,shopping,creative
TEMPO_AGENT_MPP_WORKFLOWS=wallet_email_report,wallet_travel_brief,wallet_shopping_brief,wallet_creative_brief,research_exa_search,research_exa_contents,research_exa_answer,research_parallel_search,research_parallel_extract,research_perplexity_embed,research_perplexity_search,email_exa_report,email_parallel_report,shopping_enrich_brief,shopping_enrich_email,creative_perplexity_flux,creative_exa_flux,travel_flights_brief,travel_flights_email
TEMPO_AGENT_WORKFLOW_STEP_GAP_SECONDS=180
TEMPO_AGENT_FAILURE_BACKOFF_SECONDS=900
TEMPO_AGENT_MAX_RETRIES_PER_ACTION=3
TEMPO_AGENT_MPP_ALLOWED_SERVICES=stabletravel_flights,stableemail_send,perplexity_embed,exa_search,exa_contents,perplexity_search,parallel_search,parallel_extract,exa_answer,fal_flux_schnell,stableenrich_search
TEMPO_AGENT_MPP_MAX_CHARGE=0.06
TEMPO_AGENT_HEARTBEAT_SECONDS=60
TEMPO_AGENT_STARTUP_DELAY_SECONDS=0
TEMPO_AGENT_TIMEZONE=UTC
```

Use your own IANA timezone if you want local-time scheduling behavior.

## Key Commands

```powershell
python scripts/tempo_agent.py status
python scripts/tempo_agent.py run-now --kind mpp --category research --service exa_search
python scripts/tempo_agent.py run-workflow --name travel_flights_email
python scripts/tempo_agent.py run-loop
python scripts/tempo_agent.py stop
powershell -ExecutionPolicy Bypass -File scripts/prepare_remaining_mpp_providers.ps1
.\scripts\start_tempo_agent_mpp_random_full.ps1
```

## Live-Safe Workflow Pool

- `wallet_email_report`
- `wallet_travel_brief`
- `wallet_shopping_brief`
- `wallet_creative_brief`
- `research_exa_search`
- `research_exa_contents`
- `research_exa_answer`
- `research_parallel_search`
- `research_parallel_extract`
- `research_perplexity_embed`
- `research_perplexity_search`
- `email_exa_report`
- `email_parallel_report`
- `shopping_enrich_brief`
- `shopping_enrich_email`
- `creative_perplexity_flux`
- `creative_exa_flux`
- `travel_flights_brief`
- `travel_flights_email`

## Provider Status

- Live-safe: `exa_search`, `exa_contents`, `exa_answer`, `parallel_search`, `parallel_extract`, `perplexity_embed`, `perplexity_search`, `fal_flux_schnell`, `stableemail_send`, `stabletravel_flights`, `stableenrich_search`
- If an MPP service fails with a clear provider quota error, the agent blocks that service for the rest of the local day and skips all remaining steps that depend on it
- The random workflow planner prefers healthier services with new coverage and avoids workflow combinations that are already blocked for the day
- Manual-only: `openai_embeddings`
- Blocked: `browserbase_search`, `browserbase_fetch`

## Notes

- `run-loop` builds a new randomized daily plan from the allowed workflow pool
- The agent automatically trims the daily plan if estimated total cost would exceed `TEMPO_AGENT_DAILY_MAX_SPEND_USDC`
- For temporary provider failures, the agent uses backoff and marks steps as failed after maximum retries so the rest of the plan can continue
- `node scripts/tempo_mpp.mjs quote --service-name <name>` is read-only and does not spend funds
- `scripts/prepare_remaining_mpp_providers.ps1` checks the currently inactive providers and writes a snapshot to `tmp_remaining_mpp_provider_prep.json`
