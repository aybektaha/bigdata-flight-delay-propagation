<#
.SYNOPSIS
Run the Dataproc benchmark matrix unattended, one cluster after another.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File scripts\run_cluster_pipeline.ps1 -Terminal A -Clusters bench-n2-single,bench-n2-w2

.EXAMPLE
powershell -ExecutionPolicy Bypass -File scripts\run_cluster_pipeline.ps1 -Terminal SSD -Clusters bench-n2-w4-ssd,bench-n2-single-ssd -Partitions 8,16

.EXAMPLE
powershell -ExecutionPolicy Bypass -File scripts\run_cluster_pipeline.ps1 -Terminal B -Clusters bench-n2-w2,bench-n2-single -Scales 1,4,16 -Partitions 8 -Cache off
#>
param(
    [Parameter(Mandatory = $true)][string[]]$Clusters,
    [Parameter(Mandatory = $true)][string]$Terminal,
    [int]$Trials = 3,
    [string[]]$Partitions = @('8', '16', '32', '64'),
    [string[]]$Cache = @('off', 'on'),
    [string[]]$Scales = @('1'),
    # Settings for one cluster and scale on top of the matrix, as cluster:scale:partitions without the cache.
    [string[]]$Extra = @(),
    [int]$CheckBuckets = 1,
    [switch]$CheckOnly,
    [string]$DiskType = 'pd-standard',
    [int]$DiskSize = 50,
    [string]$Project = 'yzv411e-osmancan-2026',
    [string]$Region = 'europe-west1',
    [string]$Bucket = 'gs://yzv411e-osmancan-data',
    [string]$Image = '3.0-debian13',
    [string]$Gcloud = 'gcloud',
    [string]$LogDir,
    [int]$PollSeconds = 30,
    [int]$RetrySeconds = 120,
    [int]$MaxPollErrors = 10,
    # Scale 1 gets JobTimeoutMinutes, every further copy of the data adds MinutesPerScale.
    [int]$JobTimeoutMinutes = 45,
    [int]$MinutesPerScale = 8,
    # Shorter than the idle limit, because the other cluster may sit idle while it waits for the build.
    [int]$BuildTimeoutMinutes = 50,
    # 0 takes the sum of the job timeouts that are still ahead.
    [int]$MaxAgeHours = 0,
    [int]$QuotaWaitHours = 14,
    [int]$MaxCpus = 32,
    [int]$MaxE2Cpus = 24,
    [int]$MaxAddresses = 8,
    [int]$MaxSsdGb = 500
)

# gcloud writes progress to stderr, so success is read from exit codes and job states.
$ErrorActionPreference = 'Continue'
$Work = "$Bucket/cluster_benchmark"
$Code = "$Work/code_scale"
$Reports = "$Work/runs_scale"
$Table = @{
    'bench-n2-single' = @{ Machine = 'n2-standard-4'; Workers = 0; Executors = 2 }
    'bench-n2-w2'     = @{ Machine = 'n2-standard-4'; Workers = 2; Executors = 4 }
    'bench-n2-w4'     = @{ Machine = 'n2-standard-4'; Workers = 4; Executors = 8 }
    'bench-n2-w6'     = @{ Machine = 'n2-standard-4'; Workers = 6; Executors = 12 }
    'bench-e2-w4'     = @{ Machine = 'e2-standard-4'; Workers = 4; Executors = 8 }
    # A row with its own disk keeps it. The other rows take -DiskType and -DiskSize.
    'bench-n2-single-ssd' = @{ Machine = 'n2-standard-4'; Workers = 0; Executors = 2; DiskType = 'pd-ssd'; DiskSize = 100 }
    'bench-n2-w4-ssd'     = @{ Machine = 'n2-standard-4'; Workers = 4; Executors = 8; DiskType = 'pd-ssd'; DiskSize = 100 }
}
$DiskTypes = 'pd-standard', 'pd-balanced', 'pd-ssd'
$Broken = 'ERROR', 'ERROR_DUE_TO_UPDATE', 'STOPPED', 'STOPPING', 'DELETING'
$QuotaError = '[Qq]uota|QUOTA|IN_USE_ADDRESSES|RESOURCE_EXHAUSTED|[Ii]nsufficient|exceeded'
$Rejected = 'INVALID_ARGUMENT|PERMISSION_DENIED|NOT_FOUND'
$Missing = 'matched no objects|No URLs matched|NotFound|404'
$Invariant = [Globalization.CultureInfo]::InvariantCulture
$Utf8 = New-Object Text.UTF8Encoding($false)

# powershell -File passes "a,b" as one string.
$Clusters = @($Clusters | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$Partitions = @($Partitions | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ } | Select-Object -Unique)
$Cache = @($Cache | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ } | Select-Object -Unique)
$Extra = @($Extra | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$Scales = @($Scales | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ } | Select-Object -Unique)
if (-not $LogDir) { $LogDir = Join-Path (Split-Path $PSScriptRoot -Parent) 'logs' }
New-Item -ItemType Directory -Force $LogDir | Out-Null
$LogFile = Join-Path $LogDir ("{0}.log" -f ($Terminal -replace '[^A-Za-z0-9_.-]', '_'))


function Write-Log([string]$Message) {
    $line = '{0} {1}{2}' -f (Get-Date).ToString('yyyy-MM-dd HH:mm:ss'), $Message, [Environment]::NewLine
    # OneDrive or a virus scanner can hold the file for a moment. Logging must not stop the run.
    foreach ($try in 1..5) {
        try { [IO.File]::AppendAllText($LogFile, $line, $Utf8); return }
        catch { Start-Sleep -Milliseconds 200 }
    }
}

function Write-Summary([string]$Message) {
    Write-Log $Message
    Write-Host ('{0} {1}' -f (Get-Date).ToString('HH:mm:ss'), $Message)
}

function Invoke-Gcloud([string[]]$Arguments) {
    $global:LASTEXITCODE = -1
    $all = & $Gcloud @Arguments 2>&1
    $code = $global:LASTEXITCODE
    $out = @($all | Where-Object { $_ -isnot [Management.Automation.ErrorRecord] } | ForEach-Object { "$_" })
    $err = @($all | Where-Object { $_ -is [Management.Automation.ErrorRecord] } | ForEach-Object { $_.Exception.Message })
    $shown = ($Arguments | Where-Object { $_ -notlike '--project=*' -and $_ -notlike '--region=*' }) -join ' '
    if ($shown.Length -gt 160) { $shown = $shown.Substring(0, 160) + ' ...' }
    Write-Log ("gcloud {0} -> exit {1}" -f $shown, $code)
    if ($code -ne 0) {
        foreach ($line in ($err | Select-Object -Last 8)) { Write-Log "    stderr: $line" }
    }
    return [pscustomobject]@{ Code = $code; Out = ($out -join "`n"); Err = ($err -join "`n") }
}

function ConvertFrom-GcloudJson([string]$Text) {
    if (-not $Text.Trim()) { return [pscustomobject]@{ Ok = $true; Items = @() } }
    try { $parsed = $Text | ConvertFrom-Json -ErrorAction Stop }
    catch { return [pscustomobject]@{ Ok = $false; Items = @() } }
    return [pscustomobject]@{ Ok = $true; Items = @($parsed | Where-Object { $null -ne $_ }) }
}

function Get-Disk([string]$Name) {
    $spec = $Table[$Name]
    if ($spec.DiskType) { return [pscustomobject]@{ Type = $spec.DiskType; Size = [int]$spec.DiskSize } }
    return [pscustomobject]@{ Type = $DiskType; Size = $DiskSize }
}

function Get-Footprint($Config) {
    $cpus = 0; $e2 = 0; $nodes = 0; $ssd = 0
    foreach ($group in @($Config.masterConfig, $Config.workerConfig, $Config.secondaryWorkerConfig)) {
        if ($null -eq $group -or -not $group.numInstances) { continue }
        $type = ("$($group.machineTypeUri)" -split '/')[-1]
        $each = 0
        if ($type -cmatch '-(\d+)$') { $each = [int]$Matches[1] }
        $nodes += [int]$group.numInstances
        $cpus += $each * [int]$group.numInstances
        if ($type -like 'e2-*') { $e2 += $each * [int]$group.numInstances }
        # pd-balanced counts against the SSD quota as well.
        $disk = $group.diskConfig
        if ($disk -and $disk.bootDiskType -and "$($disk.bootDiskType)" -ne 'pd-standard') {
            $ssd += [int]$disk.bootDiskSizeGb * [int]$group.numInstances
        }
    }
    return [pscustomobject]@{ Cpus = $cpus; E2Cpus = $e2; Addresses = $nodes; SsdGb = $ssd }
}

function Get-Clusters {
    foreach ($try in 1..3) {
        $r = Invoke-Gcloud @('dataproc', 'clusters', 'list', "--project=$Project", "--region=$Region", '--format=json')
        if ($r.Code -eq 0) {
            $json = ConvertFrom-GcloudJson $r.Out
            if ($json.Ok) {
                $items = @($json.Items | ForEach-Object {
                    $size = Get-Footprint $_.config
                    [pscustomobject]@{ Name = $_.clusterName; State = $_.status.state; Cpus = $size.Cpus
                                       E2Cpus = $size.E2Cpus; Addresses = $size.Addresses; SsdGb = $size.SsdGb }
                })
                return [pscustomobject]@{ Ok = $true; Items = $items }
            }
        }
        Start-Sleep -Seconds ([Math]::Min($PollSeconds, 10))
    }
    return [pscustomobject]@{ Ok = $false; Items = @() }
}

function Get-ClusterState([string]$Name) {
    $list = Get-Clusters
    if (-not $list.Ok) { return 'UNKNOWN' }
    $found = @($list.Items | Where-Object { $_.Name -eq $Name })
    if (-not $found) { return 'ABSENT' }
    return $found[0].State
}

# Both terminals share one project quota.
function Test-Quota([string]$Name) {
    $list = Get-Clusters
    if (-not $list.Ok) { return 'the cluster list is not available' }
    $spec = $Table[$Name]
    $nodes = 1 + $spec.Workers
    $each = [int](($spec.Machine -split '-')[-1])
    $cpus = $each * $nodes; $e2 = 0; $addresses = $nodes; $ssd = 0
    if ($spec.Machine -like 'e2-*') { $e2 = $cpus }
    $disk = Get-Disk $Name
    if ($disk.Type -ne 'pd-standard') { $ssd = $disk.Size * $nodes }
    foreach ($other in @($list.Items | Where-Object { $_.Name -ne $Name })) {
        $cpus += $other.Cpus; $e2 += $other.E2Cpus; $addresses += $other.Addresses; $ssd += $other.SsdGb
    }
    Write-Log ("quota check for {0}: {1}/{2} vCPUs, {3}/{4} E2 vCPUs, {5}/{6} addresses, {7}/{8} GB SSD" -f $Name, $cpus, $MaxCpus, $e2, $MaxE2Cpus, $addresses, $MaxAddresses, $ssd, $MaxSsdGb)
    if ($cpus -gt $MaxCpus) { return "$cpus vCPUs would exceed the limit of $MaxCpus" }
    if ($e2 -gt $MaxE2Cpus) { return "$e2 E2 vCPUs would exceed the limit of $MaxE2Cpus" }
    if ($addresses -gt $MaxAddresses) { return "$addresses addresses would exceed the limit of $MaxAddresses" }
    if ($ssd -gt $MaxSsdGb) { return "$ssd GB of SSD disk would exceed the limit of $MaxSsdGb" }
    return ''
}

function Remove-Cluster([string]$Name) {
    $deadline = (Get-Date).AddMinutes(20)
    $existed = $false
    while ((Get-Date) -lt $deadline) {
        $state = Get-ClusterState $Name
        if ($state -eq 'ABSENT') {
            if ($existed) { Write-Summary ("{0}: deleted, no longer in the cluster list" -f $Name) }
            else { Write-Summary ("{0}: nothing to delete, not in the cluster list" -f $Name) }
            return $true
        }
        if ($state -ne 'UNKNOWN') {
            $existed = $true
            if ($state -ne 'DELETING') {
                Invoke-Gcloud @('dataproc', 'clusters', 'delete', $Name, "--project=$Project", "--region=$Region", '--quiet', '--async') | Out-Null
            }
        }
        Start-Sleep -Seconds $PollSeconds
    }
    Write-Summary ("!!! {0}: STILL IN THE CLUSTER LIST AFTER 20 MINUTES. DELETE IT BY HAND." -f $Name)
    return $false
}

function Wait-Cluster([string]$Name) {
    $deadline = (Get-Date).AddMinutes(20)
    $absent = 0
    while ((Get-Date) -lt $deadline) {
        $state = Get-ClusterState $Name
        if ($state -eq 'RUNNING' -or $Broken -contains $state) { return $state }
        if ($state -eq 'ABSENT') { $absent++; if ($absent -ge 2) { return $state } } else { $absent = 0 }
        Start-Sleep -Seconds $PollSeconds
    }
    return 'TIMEOUT'
}

# The other terminal may hold the quota for hours. Nothing is billed here while this one waits.
function Wait-Quota([string]$Name) {
    $limit = (Get-Date).AddHours($QuotaWaitHours)
    $shown = ''
    while ($true) {
        $blocked = Test-Quota $Name
        if (-not $blocked) { return $true }
        if ((Get-Date) -gt $limit) {
            Write-Summary ("{0}: not created, {1} after {2} hours" -f $Name, $blocked, $QuotaWaitHours)
            return $false
        }
        if ($blocked -ne $shown) { Write-Summary ("{0}: waiting, {1}" -f $Name, $blocked); $shown = $blocked }
        Start-Sleep -Seconds $RetrySeconds
    }
}

function Get-Timeout([int]$Scale) { return $JobTimeoutMinutes + $MinutesPerScale * ($Scale - 1) }

# Dataproc deletes the cluster at this time even if a job is running.
function Get-DeleteTime([string]$Name) {
    foreach ($try in 1..3) {
        $r = Invoke-Gcloud @('dataproc', 'clusters', 'describe', $Name, "--project=$Project", "--region=$Region",
            '--format=value(config.lifecycleConfig.autoDeleteTime)')
        if ($r.Code -eq 0) {
            if (-not $r.Out.Trim()) { return [DateTime]::MaxValue }
            return [DateTimeOffset]::Parse($r.Out.Trim(), $Invariant, [Globalization.DateTimeStyles]::AssumeUniversal).LocalDateTime
        }
        Start-Sleep -Seconds ([Math]::Min($PollSeconds, 10))
    }
    return $null
}

function Start-Cluster([string]$Name, [int]$AgeHours) {
    $spec = $Table[$Name]
    $disk = Get-Disk $Name
    foreach ($attempt in 1..3) {
        if ($attempt -gt 1) {
            Write-Log ("{0}: waiting {1}s before attempt {2}/3" -f $Name, $RetrySeconds, $attempt)
            Start-Sleep -Seconds $RetrySeconds
        }
        $state = Get-ClusterState $Name
        if ($state -eq 'UNKNOWN') { Write-Summary ("{0}: cluster list failed (attempt {1}/3)" -f $Name, $attempt); continue }
        if ($state -eq 'RUNNING') { Write-Summary ("{0}: already RUNNING, reusing it" -f $Name); return $true }
        if ($Broken -contains $state) {
            Write-Summary ("{0}: found in state {1}, waiting for its deletion" -f $Name, $state)
            if (-not (Remove-Cluster $Name)) { continue }
            $state = 'ABSENT'
        }
        if ($state -eq 'ABSENT') {
            if (-not (Wait-Quota $Name)) { return $false }
            $create = @('dataproc', 'clusters', 'create', $Name, "--project=$Project", "--region=$Region",
                "--image-version=$Image", "--master-machine-type=$($spec.Machine)",
                "--master-boot-disk-type=$($disk.Type)", "--master-boot-disk-size=$($disk.Size)GB",
                '--public-ip-address', '--delete-max-idle=60m', "--delete-max-age=${AgeHours}h",
                '--async', '--format=json')
            if ($spec.Workers) {
                $create += "--num-workers=$($spec.Workers)", "--worker-machine-type=$($spec.Machine)",
                    "--worker-boot-disk-type=$($disk.Type)", "--worker-boot-disk-size=$($disk.Size)GB"
            } else { $create += '--single-node' }
            $r = Invoke-Gcloud $create
            if ($r.Code -ne 0 -and $r.Err -cnotmatch 'ALREADY_EXISTS') {
                if ($r.Err -cmatch $QuotaError) { Write-Summary ("{0}: quota or address error on create (attempt {1}/3)" -f $Name, $attempt); continue }
                if ($r.Err -cmatch $Rejected) { Write-Summary ("{0}: create request rejected, see the log" -f $Name); return $false }
                Write-Summary ("{0}: create failed (attempt {1}/3)" -f $Name, $attempt)
                continue
            }
            Write-Summary ("{0}: creating ({1}, {2} workers, {3} {4} GB, deleted after {5} h at the latest)" -f $Name, $spec.Machine, $spec.Workers, $disk.Type, $disk.Size, $AgeHours)
        }
        $state = Wait-Cluster $Name
        if ($state -eq 'RUNNING') { Write-Summary ("{0}: RUNNING" -f $Name); return $true }
        Write-Summary ("{0}: ended in state {1} (attempt {2}/3)" -f $Name, $state, $attempt)
    }
    return $false
}

function Get-Report([string]$RunName) {
    foreach ($try in 1..3) {
        $r = Invoke-Gcloud @('storage', 'cat', "$Reports/$RunName.json")
        if ($r.Code -eq 0) {
            $state = 'unknown'
            if ($r.Out -cmatch '"matches_reference":\s*true') { $state = 'true' }
            elseif ($r.Out -cmatch '"matches_reference":\s*false') { $state = 'false' }
            $seconds = $null
            $found = [regex]::Match($r.Out, '(?m)^  "seconds": ([0-9.eE+-]+)')
            if ($found.Success) { $seconds = [double]::Parse($found.Groups[1].Value, $Invariant) }
            return [pscustomobject]@{ State = $state; Seconds = $seconds }
        }
        if ($r.Err -cmatch $Missing) { return [pscustomobject]@{ State = 'missing'; Seconds = $null } }
        Start-Sleep -Seconds ([Math]::Min($PollSeconds, 10))
    }
    return [pscustomobject]@{ State = 'unknown'; Seconds = $null }
}

function Wait-Job([string]$JobId, [int]$Minutes) {
    $deadline = (Get-Date).AddMinutes($Minutes)
    $errors = 0
    while ($true) {
        $r = Invoke-Gcloud @('dataproc', 'jobs', 'describe', $JobId, "--project=$Project", "--region=$Region", '--format=json')
        $json = ConvertFrom-GcloudJson $r.Out
        if ($r.Code -eq 0 -and $json.Ok -and $json.Items) {
            $errors = 0
            $state = $json.Items[0].status.state
            if ('DONE', 'ERROR', 'CANCELLED' -contains $state) {
                if ($state -ne 'DONE') { Write-Log ("job {0} {1}: {2}" -f $JobId, $state, $json.Items[0].status.details) }
                return $state
            }
        } else {
            $errors++
            Write-Log ("job {0}: status query failed ({1}/{2})" -f $JobId, $errors, $MaxPollErrors)
            if ($errors -ge $MaxPollErrors) { return 'UNKNOWN' }
        }
        if ((Get-Date) -gt $deadline) {
            Write-Log ("job {0}: no result after {1} minutes, cancelling it" -f $JobId, $Minutes)
            Invoke-Gcloud @('dataproc', 'jobs', 'kill', $JobId, "--project=$Project", "--region=$Region", '--quiet') | Out-Null
            return 'TIMEOUT'
        }
        Start-Sleep -Seconds $PollSeconds
    }
}

# A cluster never gets a second job while an earlier one may still be running.
function Wait-ActiveJobs([string]$Cluster, [int]$Minutes) {
    foreach ($try in 1..3) {
        $r = Invoke-Gcloud @('dataproc', 'jobs', 'list', "--project=$Project", "--region=$Region",
            "--cluster=$Cluster", '--state-filter=active', '--format=json')
        $json = ConvertFrom-GcloudJson $r.Out
        if ($r.Code -eq 0 -and $json.Ok) {
            foreach ($job in $json.Items) {
                Write-Log ("{0}: waiting for earlier job {1}" -f $Cluster, $job.reference.jobId)
                $state = Wait-Job $job.reference.jobId $Minutes
                if ($state -eq 'UNKNOWN') { return $false }
            }
            return $true
        }
        Start-Sleep -Seconds ([Math]::Min($PollSeconds, 10))
    }
    return $false
}

function Get-ScaledRoot([int]$Scale) { return "$Bucket/scaled_v1/s$Scale" }

function Submit-PySpark([string]$Cluster, [string]$Script, [string]$Label, [string[]]$Arguments) {
    $properties = "spark.executor.instances=$($Table[$Cluster].Executors),spark.executor.cores=2," +
        'spark.executor.memory=4g,spark.dynamicAllocation.enabled=false'
    $r = Invoke-Gcloud (@('dataproc', 'jobs', 'submit', 'pyspark', "$Code/$Script",
        "--project=$Project", "--region=$Region", "--cluster=$Cluster", "--properties=$properties",
        "--labels=$Label", '--async', '--format=json', '--') + $Arguments)
    if ($r.Code -ne 0) { return $null }
    $json = ConvertFrom-GcloudJson $r.Out
    if ($json.Ok -and $json.Items -and $json.Items[0].reference.jobId) { return $json.Items[0].reference.jobId }
    $found = [regex]::Match($r.Err, 'Job \[([^\]]+)\] submitted')
    if ($found.Success) { return $found.Groups[1].Value }
    return $null
}

function Submit-Job($Run) {
    $root = $Bucket; $reference = "$Work/reference.json"
    if ($Run.Scale -gt 1) { $root = Get-ScaledRoot $Run.Scale; $reference = "$Work/reference_s$($Run.Scale).json" }
    return Submit-PySpark $Run.Cluster 'cluster_benchmark.py' "bench-run=$($Run.Name)" @(
        '--input', $root, '--query', "$Code/multiyear_pairs.sql",
        '--reference', $reference, '--output', $Reports, '--scale', "$($Run.Scale)",
        '--shuffle-partitions', "$($Run.Partitions)", '--cache', $Run.Cache,
        '--trial', "$($Run.Trial)", '--buckets', "$($Run.Buckets)")
}

function Test-ScaledData([int]$Scale) {
    foreach ($try in 1..3) {
        $r = Invoke-Gcloud @('storage', 'cat', "$(Get-ScaledRoot $Scale)/manifest.json")
        if ($r.Code -eq 0) {
            $json = ConvertFrom-GcloudJson $r.Out
            if ($json.Ok -and $json.Items -and $json.Items[0].scale -eq $Scale -and $json.Items[0].buckets -eq 16) { return 'ready' }
            return 'wrong'
        }
        if ($r.Err -cmatch $Missing) { return 'missing' }
        Start-Sleep -Seconds ([Math]::Min($PollSeconds, 10))
    }
    return 'unknown'
}

# Both terminals may need the same scale. The second one waits for the job of the first.
function Initialize-ScaledData([string]$Cluster, [int]$Scale) {
    if ($Scale -eq 1) { return $true }
    $submitted = $false
    foreach ($round in 1..4) {
        $state = Test-ScaledData $Scale
        if ($state -eq 'ready') { Write-Summary ("{0}: data for scale {1} is in the bucket" -f $Cluster, $Scale); return $true }
        if ($state -eq 'wrong') { break }
        $r = Invoke-Gcloud @('dataproc', 'jobs', 'list', "--project=$Project", "--region=$Region",
            '--state-filter=active', "--filter=labels.scale-build=$Scale", '--format=json')
        $json = ConvertFrom-GcloudJson $r.Out
        if ($r.Code -ne 0 -or -not $json.Ok) { Start-Sleep -Seconds ([Math]::Min($PollSeconds, 10)); continue }
        if ($json.Items) {
            Write-Summary ("{0}: waiting for the build of scale {1} on another cluster" -f $Cluster, $Scale)
            Wait-Job $json.Items[0].reference.jobId $BuildTimeoutMinutes | Out-Null
            continue
        }
        if ($submitted) { break }
        $submitted = $true
        Write-Summary ("{0}: building the data for scale {1}" -f $Cluster, $Scale)
        $job = Submit-PySpark $Cluster 'scale_data.py' "scale-build=$Scale" @($Bucket, (Get-ScaledRoot $Scale), '--scale', "$Scale")
        if ($job) { Write-Summary ("{0}: build of scale {1}: job {2} {3}" -f $Cluster, $Scale, $job, (Wait-Job $job $BuildTimeoutMinutes)) }
    }
    Write-Summary ("!!! {0}: NO COMPLETE DATA FOR SCALE {1}. CHECK {2}, REMOVE AN UNFINISHED BUILD AND START AGAIN." -f $Cluster, $Scale, (Get-ScaledRoot $Scale))
    return $false
}

function Invoke-Attempt($Run) {
    $started = Get-Date
    $result = [pscustomobject]@{ Status = 'failed'; Skipped = $false; Job = ''; JobState = ''; Seconds = $null; Minutes = 0.0 }
    if (-not (Wait-ActiveJobs $Run.Cluster (Get-Timeout $Run.Scale))) { $result.JobState = 'ACTIVE_JOBS_UNKNOWN'; return $result }
    $report = Get-Report $Run.Name
    if ($report.State -eq 'true') { $result.Status = 'ok'; $result.Skipped = $true; $result.Seconds = $report.Seconds; return $result }
    if ($report.State -eq 'false') { $result.Status = 'mismatch'; return $result }
    $job = Submit-Job $Run
    if ($job) {
        $result.Job = $job
        $result.JobState = Wait-Job $job (Get-Timeout $Run.Scale)
    } else {
        # The request may have reached the service before the connection failed.
        $result.JobState = 'SUBMIT_FAILED'
        if (-not (Wait-ActiveJobs $Run.Cluster (Get-Timeout $Run.Scale))) { return $result }
    }
    $report = Get-Report $Run.Name
    $result.Seconds = $report.Seconds
    $result.Minutes = ((Get-Date) - $started).TotalMinutes
    if ($report.State -eq 'true') { $result.Status = 'ok' }
    elseif ($report.State -eq 'false') { $result.Status = 'mismatch' }
    return $result
}

function New-Run([string]$Cluster, [int]$Scale, [int]$Partitions, [string]$Caching, [int]$Trial, [int]$Buckets) {
    $kind = 'nocache'
    if ($Caching -eq 'on') { $kind = 'cache' }
    return [pscustomobject]@{ Cluster = $Cluster; Scale = $Scale; Partitions = $Partitions
                              Cache = $Caching; Trial = $Trial; Buckets = $Buckets
                              Name = ('{0}_s{1}_p{2}_{3}_{4}' -f $Cluster, $Scale, $Partitions, $kind, $Trial) }
}

# Small scales come first, so a stopped night leaves them complete.
function Get-Runs([string]$Cluster) {
    $runs = @()
    foreach ($scale in ($Scales | ForEach-Object { [int]$_ } | Sort-Object)) {
        $runs += New-Run $Cluster $scale 16 'off' 0 $CheckBuckets
        if ($CheckOnly) { continue }
        $settings = @(foreach ($p in $Partitions) { foreach ($c in $Cache) { "$p $c" } })
        foreach ($item in $Extra) {
            $name, $size, $p = $item -split ':'
            if ($name -eq $Cluster -and [int]$size -eq $scale -and $settings -notcontains "$p off") { $settings += "$p off" }
        }
        foreach ($trial in 1..$Trials) {
            # Same seed and order as Start-BenchMatrix in docs/CLUSTER_BENCHMARK.md.
            foreach ($setting in @($settings | Get-Random -Count $settings.Count -SetSeed (411 + $trial))) {
                $p, $c = $setting -split ' '
                $runs += New-Run $Cluster $scale ([int]$p) $c $trial 16
            }
        }
    }
    return $runs
}

# Long enough for every job ahead to run into its timeout, including the builds.
function Get-AgeHours($Pending) {
    if ($MaxAgeHours) { return $MaxAgeHours }
    $minutes = 60
    foreach ($run in $Pending) { $minutes += Get-Timeout $run.Scale }
    foreach ($scale in @($Pending | ForEach-Object { $_.Scale } | Where-Object { $_ -gt 1 } | Select-Object -Unique)) { $minutes += $BuildTimeoutMinutes }
    return [Math]::Min([int][Math]::Ceiling($minutes / 60), 336)
}

function Format-Number($Value, [string]$Format) {
    if ($null -eq $Value) { return '?' }
    return ([double]$Value).ToString($Format, $Invariant)
}

function Invoke-Cluster([string]$Name) {
    $runs = @(Get-Runs $Name)
    $target = @($runs | Where-Object { $_.Trial -gt 0 }).Count
    $script:Targets[$Name] = $target
    $script:Verified[$Name] = 0
    $pending = @()
    foreach ($run in $runs) {
        $report = Get-Report $run.Name
        if ($report.State -eq 'true') { if ($run.Trial -gt 0) { $script:Verified[$Name]++ }; continue }
        if ($report.State -eq 'false') {
            Write-Summary ("!!! {0}: MATCHES_REFERENCE IS FALSE IN THE EXISTING REPORT {1}. CLUSTER STOPPED." -f $Name, $run.Name)
            return 'reference mismatch'
        }
        $pending += $run
    }
    Write-Summary ("{0}: {1}/{2} matrix runs already verified, {3} runs to do" -f $Name, $script:Verified[$Name], $target, $pending.Count)
    if (-not $pending) { return 'complete' }
    $age = Get-AgeHours $pending
    if (-not (Start-Cluster $Name $age)) { return 'cluster not available' }
    $deadline = Get-DeleteTime $Name
    $ready = @{}

    $failures = 0
    foreach ($run in $pending) {
        $label = 's{0} p{1} {2} trial {3}' -f $run.Scale, $run.Partitions, $run.Name.Split('_')[-2], $run.Trial
        if ($run.Trial -eq 0) { $label = 's{0} smoke run (p16, nocache, groups: {1})' -f $run.Scale, $run.Buckets }
        $ok = $false
        foreach ($attempt in 1..2) {
            $state = Get-ClusterState $Name
            if ($state -ne 'RUNNING' -and $state -ne 'UNKNOWN') {
                Write-Summary ("{0}: cluster is {1} before {2}" -f $Name, $state, $label)
                if (-not (Start-Cluster $Name $age)) { return 'cluster not available' }
                $deadline = Get-DeleteTime $Name
            }
            # A job starts only if it can run into its timeout before the cluster is deleted.
            $needed = (Get-Timeout $run.Scale) + 10
            if (-not $ready[$run.Scale] -and $run.Scale -gt 1) { $needed += $BuildTimeoutMinutes }
            if ($null -eq $deadline -or (Get-Date).AddMinutes($needed) -gt $deadline) {
                Write-Summary ("{0}: {1} needs up to {2} minutes, the cluster is deleted at {3}. Stopping" -f $Name, $label, $needed, $deadline)
                return 'time limit'
            }
            if (-not $ready[$run.Scale]) {
                if (-not (Initialize-ScaledData $Name $run.Scale)) { return 'scaled data not available' }
                $ready[$run.Scale] = $true
            }
            $result = Invoke-Attempt $run
            if ($result.Status -eq 'ok') {
                $failures = 0
                $ok = $true
                if ($run.Trial -gt 0) { $script:Verified[$Name]++ }
                $note = 'job {0} min' -f (Format-Number $result.Minutes '0.0')
                if ($result.Skipped) { $note = 'report already there' }
                Write-Summary ("{0}: {1}: OK, {2} s measured, {3} [{4}/{5}]" -f $Name, $label, (Format-Number $result.Seconds '0.00'), $note, $script:Verified[$Name], $target)
                break
            }
            if ($result.Status -eq 'mismatch') {
                Write-Summary ("!!! {0}: MATCHES_REFERENCE IS FALSE FOR {1} (JOB {2}). CLUSTER STOPPED." -f $Name, $run.Name, $result.Job)
                return 'reference mismatch'
            }
            $failures++
            Write-Summary ("{0}: {1}: FAILED, job {2} {3}, attempt {4}/2, {5} failed in a row" -f $Name, $label, $result.Job, $result.JobState, $attempt, $failures)
            if ($failures -ge 3) {
                Write-Summary ("{0}: three failed jobs in a row, giving up on this cluster" -f $Name)
                return 'three failures in a row'
            }
        }
        if (-not $ok -and $run.Trial -eq 0) {
            Write-Summary ("{0}: the smoke run failed twice, skipping the matrix" -f $Name)
            return 'smoke run failed'
        }
    }
    if ($script:Verified[$Name] -eq $target) { return 'complete' }
    return 'incomplete'
}


foreach ($name in $Clusters) {
    if (-not $Table.ContainsKey($name)) { Write-Host "Unknown cluster: $name"; exit 2 }
    $spec = $Table[$name]
    if ($spec.DiskType -and (($PSBoundParameters.ContainsKey('DiskType') -and $DiskType -ne $spec.DiskType) -or
            ($PSBoundParameters.ContainsKey('DiskSize') -and $DiskSize -ne $spec.DiskSize))) {
        Write-Host ("{0} is defined with {1} and {2} GB. Leave out -DiskType and -DiskSize for it." -f $name, $spec.DiskType, $spec.DiskSize)
        exit 2
    }
}
if (-not $Partitions -or @($Partitions | Where-Object { $_ -notmatch '^[1-9][0-9]*$' })) {
    Write-Host "Shuffle partitions must be whole numbers: $($Partitions -join ' ')"; exit 2
}
if ($DiskTypes -notcontains $DiskType) { Write-Host "Unknown disk type: $DiskType"; exit 2 }
if ($DiskSize -lt 10) { Write-Host 'A boot disk needs at least 10 GB'; exit 2 }
if (-not $Scales -or @($Scales | Where-Object { $_ -notmatch '^[1-9][0-9]*$' })) {
    Write-Host "Scales must be whole numbers: $($Scales -join ' ')"; exit 2
}
if (-not $Cache -or @($Cache | Where-Object { 'off', 'on' -notcontains $_ })) { Write-Host '-Cache takes off and on'; exit 2 }
foreach ($item in $Extra) {
    $name, $size, $p = $item -split ':'
    if ($item -notmatch '^[^:]+:[1-9][0-9]*:[1-9][0-9]*$' -or $Clusters -notcontains $name -or $Scales -notcontains $size) {
        Write-Host "-Extra takes cluster:scale:partitions for a listed cluster and scale: $item"; exit 2
    }
}
if (-not (Get-Command $Gcloud -ErrorAction SilentlyContinue)) { Write-Host "Cannot find $Gcloud"; exit 2 }

$Verified = @{}
$Targets = @{}
$rows = @()
Write-Summary ("=== terminal {0}: clusters {1}, scales {2}, partitions {3}, cache {4}, {5} rounds, log {6}" -f $Terminal, ($Clusters -join ', '), ($Scales -join ' '), ($Partitions -join ' '), ($Cache -join ' '), $Trials, $LogFile)
foreach ($name in $Clusters) {
    Write-Summary ("=== {0}: start" -f $name)
    $outcome = 'script error'
    $deleted = $false
    try {
        $outcome = @(Invoke-Cluster $name)[-1]
    } catch {
        Write-Summary ("!!! {0}: SCRIPT ERROR: {1}" -f $name, $_.Exception.Message)
    } finally {
        $deleted = @(Remove-Cluster $name)[-1]
    }
    $rows += [pscustomobject]@{ Cluster = $name; Verified = ('{0}/{1}' -f $Verified[$name], $Targets[$name]); Outcome = $outcome; Deleted = $deleted }
    Write-Summary ("=== {0}: {1}, {2}/{3} matrix runs verified, cluster deleted: {4}" -f $name, $outcome, $Verified[$name], $Targets[$name], $deleted)
}
Write-Summary ("=== terminal {0}: finished" -f $Terminal)
$rows | Format-Table -AutoSize | Out-String | Write-Host
if (@($rows | Where-Object { $_.Outcome -ne 'complete' -or -not $_.Deleted })) { exit 1 }
exit 0
