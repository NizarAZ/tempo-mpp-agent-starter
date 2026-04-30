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

# Fixed daily payment + MPP rotation preset: one payment action plus Brave, Parallel, and Codex research calls.
$env:TEMPO_AGENT_ENABLE_PAYMENTS = "true"
$env:TEMPO_AGENT_ENABLE_MPP = "true"
$env:TEMPO_AGENT_MPP_CATEGORIES = "research"
$env:TEMPO_AGENT_MIN_DAILY_ACTIONS = "4"
$env:TEMPO_AGENT_MAX_DAILY_ACTIONS = "4"
$env:TEMPO_AGENT_DAILY_MAX_SPEND_USDC = "0.10"
$env:TEMPO_AGENT_MPP_DAILY_MAX_SPEND_USDC = "0.14"
$env:TEMPO_AGENT_RECIPIENT_ADDRESSES = "0x692b9e1697c77c968037f5224a26be447e1aaa2f"
$env:TEMPO_AGENT_MPP_ALLOWED_SERVICES = "brave_search,parallel_search,codex_wallet_stats"
$env:TEMPO_AGENT_MPP_SERVICE_ROTATION = "brave_search,parallel_search,codex_wallet_stats"
$env:TEMPO_MPP_TARGET_WALLET = "0x370bb4b5cc3b2f75aa97636ce9db9325b7177564"
$env:TEMPO_AGENT_MPP_MAX_CHARGE = "0.05"

& $pythonExe $agentScript run-loop
exit $LASTEXITCODE
