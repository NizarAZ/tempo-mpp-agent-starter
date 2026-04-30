$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$agentScript = Join-Path $PSScriptRoot "tempo_agent.py"
$pythonCommand = Get-Command python -ErrorAction SilentlyContinue

if (-not $pythonCommand) {
    $pythonCommand = Get-Command py -ErrorAction SilentlyContinue
}

if (-not $pythonCommand) {
    throw "Python launcher not found in PATH. Install Python or add it to PATH."
}

$pythonExe = $pythonCommand.Source

if (-not (Test-Path $pythonExe)) {
    throw "Python not found at $pythonExe"
}

if (-not (Test-Path $agentScript)) {
    throw "Agent script not found at $agentScript"
}

Set-Location $repoRoot
$env:PYTHONIOENCODING = "utf-8"

# Full random MPP preset with a hard 1 USDC daily budget guard.
$env:TEMPO_AGENT_ENABLE_PAYMENTS = "false"
$env:TEMPO_AGENT_ENABLE_MPP = "true"
$env:TEMPO_AGENT_MIN_DAILY_ACTIONS = "8"
$env:TEMPO_AGENT_MAX_DAILY_ACTIONS = "14"
$env:TEMPO_AGENT_DAILY_MAX_SPEND_USDC = "1"
$env:TEMPO_AGENT_MPP_CATEGORIES = "travel,email,research,shopping,creative"
$env:TEMPO_AGENT_MPP_WORKFLOWS = "wallet_email_report,wallet_travel_brief,wallet_shopping_brief,wallet_creative_brief,research_exa_search,research_exa_contents,research_exa_answer,research_parallel_search,research_parallel_extract,research_perplexity_embed,research_perplexity_search,email_exa_report,email_parallel_report,shopping_enrich_brief,shopping_enrich_email,creative_perplexity_flux,creative_exa_flux,travel_flights_brief,travel_flights_email"
$env:TEMPO_AGENT_WORKFLOW_STEP_GAP_SECONDS = "180"
$env:TEMPO_AGENT_MPP_ALLOWED_SERVICES = "stabletravel_flights,stableemail_send,perplexity_embed,exa_search,exa_contents,perplexity_search,parallel_search,parallel_extract,exa_answer,fal_flux_schnell,stableenrich_search"
$env:TEMPO_AGENT_MPP_MAX_CHARGE = "0.06"

& $pythonExe $agentScript run-loop
exit $LASTEXITCODE
