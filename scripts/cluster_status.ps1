<#
.SYNOPSIS
Show how many verified benchmark runs each cluster has and which clusters still exist.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File scripts\cluster_status.ps1
#>
param(
    [int]$Target = 0,
    [string]$Project = 'yzv411e-osmancan-2026',
    [string]$Region = 'europe-west1',
    [string]$Bucket = 'gs://yzv411e-osmancan-data',
    [string]$Gcloud = 'gcloud',
    [string]$Reports
)

$ErrorActionPreference = 'Continue'
$Work = "$Bucket/cluster_benchmark"
# Matrix runs expected from each cluster. -Target replaces them all.
$Names = [ordered]@{ 'bench-n2-single' = 24; 'bench-n2-w2' = 24; 'bench-n2-w4' = 24; 'bench-e2-w4' = 24
                     'bench-n2-single-ssd' = 12; 'bench-n2-w4-ssd' = 12 }
if (-not $Reports) { $Reports = Join-Path (Split-Path $PSScriptRoot -Parent) 'data\processed\multiyear_v1\cluster_runs' }
New-Item -ItemType Directory -Force $Reports | Out-Null

# Reports are never overwritten, so only new ones are downloaded.
$global:LASTEXITCODE = -1
$copied = & $Gcloud storage cp --no-clobber "$Work/runs/*.json" $Reports 2>&1
if ($global:LASTEXITCODE -ne 0) {
    Write-Host 'Could not copy new reports from the bucket. Counts below use the local copies.'
    $copied | Where-Object { $_ -is [Management.Automation.ErrorRecord] } | Select-Object -Last 3 | ForEach-Object { Write-Host "  $($_.Exception.Message)" }
}

$rows = foreach ($name in $Names.Keys) {
    $goal = $Names[$name]
    if ($Target) { $goal = $Target }
    $verified = 0; $mismatched = 0; $smoke = 'missing'
    foreach ($file in Get-ChildItem $Reports -Filter "${name}_p*.json") {
        if ($file.Name -cnotmatch '_p\d+_(cache|nocache)_(\d+)\.json$') { continue }
        $trial = [int]$Matches[2]
        $text = Get-Content $file.FullName -Raw
        $state = 'unreadable'
        if ($text -cmatch '"matches_reference":\s*true') { $state = 'true' }
        elseif ($text -cmatch '"matches_reference":\s*false') { $state = 'false' }
        if ($trial -eq 0) { if ($file.Name -like '*_p16_nocache_0.json') { $smoke = $state } }
        elseif ($state -eq 'true') { $verified++ }
        else { $mismatched++ }
    }
    [pscustomobject]@{ Cluster = $name; Verified = "$verified/$goal"; Remaining = [Math]::Max(0, $goal - $verified)
                       NotMatching = $mismatched; SmokeRun = $smoke }
}
Write-Host ('Reports with matches_reference true ({0})' -f (Get-Date).ToString('yyyy-MM-dd HH:mm:ss'))
$rows | Format-Table -AutoSize | Out-String | Write-Host

$global:LASTEXITCODE = -1
$listed = & $Gcloud dataproc clusters list "--project=$Project" "--region=$Region" --format=json 2>&1
if ($global:LASTEXITCODE -ne 0) { Write-Host 'Could not read the cluster list.'; exit 1 }
$text = (@($listed | Where-Object { $_ -isnot [Management.Automation.ErrorRecord] }) -join "`n")
$clusters = @()
if ($text.Trim()) { $parsed = $text | ConvertFrom-Json; $clusters = @($parsed | Where-Object { $null -ne $_ }) }
if ($clusters) {
    Write-Host 'Clusters that exist now:'
    foreach ($cluster in $clusters) { Write-Host ('  {0}  {1}' -f $cluster.clusterName, $cluster.status.state) }
} else {
    Write-Host 'No cluster exists in the region.'
}
