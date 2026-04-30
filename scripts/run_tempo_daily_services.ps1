param(
    [string]$ForceService = ""
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$drive = $repoRoot.Substring(0, 1).ToLowerInvariant()
$pathWithoutDrive = $repoRoot.Substring(2) -replace '\\', '/'
$repoRootWsl = "/mnt/$drive$pathWithoutDrive"
$scriptPath = "$repoRootWsl/scripts/tempo_daily_services.sh"
$forcePrefix = ""
if ($ForceService) {
    $forcePrefix = "TEMPO_DAILY_SERVICE_FORCE='$ForceService' "
}

wsl -d Ubuntu-24.04 bash -lc "chmod +x '$scriptPath' && ${forcePrefix}'$scriptPath'"
