$ErrorActionPreference = "Continue"

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$docker = Get-Command docker -ErrorAction SilentlyContinue

if ($null -eq $docker) {
    $dockerPath = Join-Path $env:LOCALAPPDATA "Programs\DockerDesktop\resources\bin\docker.exe"
    if (-not (Test-Path -LiteralPath $dockerPath)) {
        throw "Docker was not found. Start Docker Desktop first."
    }
    $docker = Get-Item -LiteralPath $dockerPath
}

$dockerCommand = $docker.Source
& $dockerCommand info *> $null

if ($LASTEXITCODE -ne 0) {
    $desktop = Join-Path $env:LOCALAPPDATA "Programs\DockerDesktop\Docker Desktop.exe"
    if (-not (Test-Path -LiteralPath $desktop)) {
        throw "Docker Desktop was not found."
    }

    Start-Process -FilePath $desktop
    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        Start-Sleep -Seconds 2
        & $dockerCommand info *> $null
        if ($LASTEXITCODE -eq 0) {
            $ready = $true
            break
        }
    }

    if (-not $ready) {
        throw "Docker engine did not start within 60 seconds."
    }
}

Push-Location $repoRoot
try {
    & $dockerCommand compose up -d lower-sim
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to start lower-sim."
    }

    # Keep only one app connected to the shared lower simulator.
    & $dockerCommand compose stop app *> $null

    $pythonCandidates = @(
        (Join-Path $repoRoot ".venv\Scripts\python.exe"),
        "C:\Users\cai'cai\Documents\Codex\2026-11-01\ban\.venv\Scripts\python.exe"
    )
    $python = $pythonCandidates |
        Where-Object { Test-Path -LiteralPath $_ } |
        Select-Object -First 1

    if ($null -eq $python) {
        $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
        if ($null -eq $pythonCommand) {
            throw "No usable Python environment was found."
        }
        $python = $pythonCommand.Source
    }

    Start-Process `
        -FilePath $python `
        -ArgumentList @(
            "-m", "app.main",
            "--auto-start",
            "--source", "camera",
            "--source-value", "0",
            "--sim-host", "127.0.0.1",
            "--sim-port", "9000"
        ) `
        -WorkingDirectory $repoRoot `
        -WindowStyle Hidden

    Write-Host "Camera UI started."
} finally {
    Pop-Location
}
