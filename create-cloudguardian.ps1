<#
create-cloudguardian.ps1
Initializes the workspace: creates a Python venv, installs Python requirements
for services that include a requirements.txt, builds the frontend, and
optionally builds Docker images if Docker is available.
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

Write-Host "Starting CloudGuardian project setup..."

function Ensure-Venv {
    param([string]$Path = ".venv")
    if (-not (Test-Path $Path)) {
        Write-Host "Creating virtual environment at $Path..."
        python -m venv $Path
    } else {
        Write-Host "Virtual environment already exists at $Path"
    }
    # Dot-source the activation script so the venv is activated in this session
    $activate = Join-Path $Path "Scripts\Activate.ps1"
    if (Test-Path $activate) {
        . "$activate"
    } else {
        Write-Host "Activation script not found at $activate; continuing without activation"
    }
}

function Install-Requirements-In-Folders {
    param([string[]]$Folders)
    foreach ($f in $Folders) {
        $req = Join-Path $f "requirements.txt"
        if (Test-Path $req) {
            Write-Host "Installing requirements from $req"
            python -m pip install --upgrade pip
            python -m pip install -r $req
        } else {
            Write-Host "No requirements.txt in $f"
        }
    }
}

function Build-Frontend {
    if (Test-Path "frontend/package.json") {
        $pkg = Get-Item "frontend/package.json"
        if ($pkg.Length -gt 10) {
            Write-Host "Building frontend..."
            Push-Location frontend
            npm install
            npm run build --if-present
            Pop-Location
        } else {
            Write-Host "frontend/package.json is empty; skipping frontend build"
        }
    } else {
        Write-Host "No frontend found to build"
    }
}

function Build-Docker-Images {
    try {
        & docker version > $null 2>&1
    } catch {
        Write-Host "Docker not available; skipping Docker image builds"
        return
    }
    if (Test-Path "docker-compose.yml") {
        Write-Host "Building images with docker-compose..."
        docker-compose build --pull
    } else {
        Write-Host "No docker-compose.yml found; skipping docker-compose build"
    }
}

try {
    Ensure-Venv -Path ".venv"

    # Find service folders that may have requirements.txt
    $serviceRoots = @(
        "api-gateway",
        "services/ai-agent-service",
        "services/anomaly-detection-service",
        "services/log-analytics-service",
        "services/notification-service",
        "services/rca-service",
        "services/remediation-service",
        "services/telemetry-service"
    )

    Install-Requirements-In-Folders -Folders $serviceRoots

    Build-Frontend

    Build-Docker-Images

    Write-Host "Setup complete. To activate the virtual environment in this shell run:`n. .\\.venv\\Scripts\\Activate.ps1"
} catch {
    Write-Error "Setup failed: $_"
    exit 1
}
