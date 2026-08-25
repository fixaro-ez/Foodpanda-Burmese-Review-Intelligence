param(
    [switch]$Remove
)

$ErrorActionPreference = "Stop"

$hostsPath = Join-Path $env:SystemRoot "System32\drivers\etc\hosts"
$projectHost = "syatpftefackiarujypv.supabase.co"
$markerStart = "# BEGIN Burmese ABSA Supabase route"
$markerEnd = "# END Burmese ABSA Supabase route"
$routeBlock = @"
$markerStart
104.18.42.230 $projectHost
104.18.43.230 $projectHost
$markerEnd
"@

$content = [System.IO.File]::ReadAllText($hostsPath)
$escapedStart = [Regex]::Escape($markerStart)
$escapedEnd = [Regex]::Escape($markerEnd)
$blockPattern = "(?ms)\r?\n?$escapedStart.*?$escapedEnd\r?\n?"
$updated = [Regex]::Replace($content, $blockPattern, "")

if (-not $Remove) {
    $updated = $updated.TrimEnd() + "`r`n`r`n" + $routeBlock.Trim() + "`r`n"
}

if ($updated -ne $content) {
    $timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $backupPath = "$hostsPath.bak.codex-supabase-$timestamp"
    Copy-Item -LiteralPath $hostsPath -Destination $backupPath -ErrorAction Stop
    [System.IO.File]::WriteAllText(
        $hostsPath,
        $updated,
        [System.Text.UTF8Encoding]::new($false)
    )
    Write-Output "Updated hosts file. Backup: $backupPath"
} else {
    Write-Output "Hosts file already has the requested state."
}

Clear-DnsClientCache
