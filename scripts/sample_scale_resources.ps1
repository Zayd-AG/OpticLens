param(
    [Parameter(Mandatory=$true)][string]$Summary,
    [Parameter(Mandatory=$true)][string]$HostOutput,
    [Parameter(Mandatory=$true)][string]$ContainerOutput,
    [int]$IntervalSeconds = 15
)

$ErrorActionPreference = 'Stop'
if ($IntervalSeconds -lt 1) { throw 'IntervalSeconds must be positive' }
foreach ($path in @($HostOutput, $ContainerOutput)) {
    $parent = Split-Path -Parent $path
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
}
while ($true) {
    if (-not (Test-Path -LiteralPath $Summary)) {
        Start-Sleep -Seconds $IntervalSeconds
        continue
    }
    $state = Get-Content -LiteralPath $Summary -Raw | ConvertFrom-Json
    $stage = $state.stages.PSObject.Properties.Name | Select-Object -Last 1
    $at = (Get-Date).ToUniversalTime().ToString('o')
    $cpu = Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'"
    $os = Get-CimInstance Win32_OperatingSystem
    [pscustomobject]@{
        at = $at
        cpu_percent = [int]$cpu.PercentProcessorTime
        free_physical_kib = [long]$os.FreePhysicalMemory
        stage = $stage
    } | ConvertTo-Json -Compress | Add-Content -LiteralPath $HostOutput
    docker stats --no-stream --format '{{json .}}' 2>$null | ForEach-Object {
        try {
            $item = $_ | ConvertFrom-Json
            if ($item.Name -like 'optitrace-*') {
                [pscustomobject]@{
                    at = $at
                    stage = $stage
                    container = $item.Name
                    cpu = $item.CPUPerc
                    memory = $item.MemUsage
                    block_io = $item.BlockIO
                    net_io = $item.NetIO
                } | ConvertTo-Json -Compress | Add-Content -LiteralPath $ContainerOutput
            }
        } catch {
            # Keep host samples if one container's stats line is unavailable.
        }
    }
    if ($state.status -ne 'running') { break }
    Start-Sleep -Seconds $IntervalSeconds
}
