$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$mppScript = Join-Path $PSScriptRoot "tempo_mpp.mjs"
$outputPath = Join-Path $repoRoot "tmp_remaining_mpp_provider_prep.json"
$services = @(
    "browserbase_search",
    "browserbase_fetch",
    "openai_embeddings"
)

if (-not (Test-Path $mppScript)) {
    throw "MPP script not found at $mppScript"
}

Set-Location $repoRoot

$results = @()

foreach ($service in $services) {
    $checkedAtUtc = [DateTime]::UtcNow.ToString("o")
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $raw = & node $mppScript quote --service-name $service 2>&1
    $exitCode = $LASTEXITCODE
    $ErrorActionPreference = $previousPreference
    $text = (($raw | ForEach-Object { $_.ToString() }) -join "`n").Trim()

    if ($exitCode -eq 0) {
        $parsed = $text | ConvertFrom-Json
        $results += [PSCustomObject]@{
            service = $service
            status = "quoted"
            checked_at_utc = $checkedAtUtc
            amount_quoted = $parsed.amountQuoted
            currency = $parsed.currency
            intent = $parsed.intent
            service_url = $parsed.serviceUrl
            challenge_id = $parsed.challengeId
        }
        continue
    }

    $results += [PSCustomObject]@{
        service = $service
        status = "blocked"
        checked_at_utc = $checkedAtUtc
        error = $text
    }
}

$results | ConvertTo-Json -Depth 6 | Set-Content -Path $outputPath -Encoding UTF8
$results | ConvertTo-Json -Depth 6
