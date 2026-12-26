# Instala o actualiza Torvis desde esta carpeta, en Windows. Enseña lo que va a hacer y pregunta antes.
#
#   .\instalar.ps1                   instalar, o poner al día tras un «git pull»
#   .\instalar.ps1 -Si               sin preguntas
#   .\instalar.ps1 -SinPaquetes      sin instalar programas (uv, Git, Claude Code)
#   .\instalar.ps1 -Desinstalar      quitar Torvis del menú y del inicio; tus datos se quedan
#
# No hace falta ser administrador: todo queda en tu usuario. Si Windows bloquea el guion,
# ejecuta una vez:  Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
param(
    [switch]$Si,
    [switch]$SinPaquetes,
    [switch]$Desinstalar
)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

function Pregunta([string]$texto) {
    if ($Si) { return $true }
    if (-not [Environment]::UserInteractive) { throw "No puedo preguntarte sin una ventana. Usa .\instalar.ps1 -Si" }
    $respuesta = Read-Host "$texto [S/n]"
    return ($respuesta -eq "" -or $respuesta -match "^[sSyY]")
}

function Tiene([string]$orden) { return [bool](Get-Command $orden -ErrorAction SilentlyContinue) }

# Las terminales abiertas antes no ven lo que se instala: añadimos las carpetas habituales.
function Actualiza-Ruta {
    $carpetas = @("$env:USERPROFILE\.local\bin", "$env:LOCALAPPDATA\Microsoft\WinGet\Links")
    $env:Path = (($carpetas + ($env:Path -split ";")) | Where-Object { $_ } | Select-Object -Unique) -join ";"
}

if ([Environment]::OSVersion.Version.Major -lt 10) { throw "Torvis necesita Windows 10 o 11." }
$entorno = Join-Path $PSScriptRoot ".venv"
$torvis = Join-Path $entorno "Scripts\torvis.exe"
$python = Join-Path $entorno "Scripts\python.exe"

if ($Desinstalar) {
    if (-not (Test-Path $python)) { Write-Host "Torvis no está instalado para tu usuario."; exit 0 }
    & $python -m torvis --desinstalar
    exit $LASTEXITCODE
}

$gitBash = @("$env:ProgramFiles\Git\bin\bash.exe", "$env:LOCALAPPDATA\Programs\Git\bin\bash.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
$faltaUv = -not (Tiene "uv")
$faltaGit = -not $gitBash
# Su instalador lo deja en ~\.local\bin y no lo añade al PATH: mirar ahí también.
$faltaClaude = -not ((Test-Path "$env:USERPROFILE\.local\bin\claude.exe") -or (Tiene "claude"))
$programas = @()
if (-not $SinPaquetes) {
    if ($faltaUv) { $programas += "uv (instala Python y las bibliotecas de Torvis)" }
    if ($faltaGit) { $programas += "Git para Windows (Claude lo usa para ejecutar órdenes)" }
    if ($faltaClaude) { $programas += "Claude Code, de claude.ai (para usar Torvis con tu cuenta de Claude)" }
}

Write-Host ""
Write-Host "Torvis se instalará en esta carpeta: $PSScriptRoot"
Write-Host "No la muevas ni la borres después: Torvis se ejecuta desde aquí."
Write-Host ""
Write-Host "Voy a:"
if ($programas.Count -gt 0) { Write-Host ("  · instalar: " + ($programas -join "; ")) }
Write-Host "  · descargar lo de Python, una voz en español y Whisper, que entiende lo que dices (cerca de 1,5 GB)"
if (Tiene "nvidia-smi") { Write-Host "  · y las bibliotecas de tu tarjeta NVIDIA para la GPU (varios GB más)" }
Write-Host "  · crear tu configuración y poner Torvis en el menú Inicio y al iniciar sesión"
Write-Host "  · añadir el comando «torvis» a tu PATH (solo tu usuario)"
Write-Host ""
if (-not (Pregunta "¿Seguimos?")) { Write-Host "No he cambiado nada."; exit 0 }

if (-not $SinPaquetes) {
    if ($faltaUv) {
        if (Tiene "winget") {
            winget install --id astral-sh.uv -e --source winget --silent --accept-package-agreements --accept-source-agreements
        }
        if (-not (Tiene "uv") -and -not (Test-Path "$env:USERPROFILE\.local\bin\uv.exe")) {
            # Sin winget (o si falló): el instalador oficial de uv, solo para tu usuario.
            powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
        }
        Actualiza-Ruta
    }
    if ($faltaGit) {
        if (Tiene "winget") {
            winget install --id Git.Git -e --source winget --silent --accept-package-agreements --accept-source-agreements
        } else {
            Write-Host "Instala Git para Windows desde https://git-scm.com/download/win y repite este guion."
        }
    }
    if ($faltaClaude) {
        # Su instalador oficial, solo para tu usuario. Si falla, Torvis lo instala al entrar con Claude.
        powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://claude.ai/install.ps1 | iex"
        if (-not (Test-Path "$env:USERPROFILE\.local\bin\claude.exe")) {
            Write-Host "Aviso: Claude Code no se instaló. Torvis lo instalará cuando entres con tu cuenta de Claude."
        }
    }
}
if (-not (Tiene "uv")) { throw "No encuentro uv. Instálalo desde https://docs.astral.sh/uv/ y repite." }

# Las partes de Torvis para Windows. La GPU (CUDA, varios GB) solo si hay una tarjeta NVIDIA.
$extras = @("--extra", "correo", "--extra", "huella", "--extra", "interfaz", "--extra", "pantalla",
            "--extra", "moodle")
if (Tiene "nvidia-smi") { $extras += @("--extra", "cuda") }
uv sync --no-dev --inexact @extras
if ($LASTEXITCODE -ne 0) { throw "No se pudo preparar Python con las bibliotecas de Torvis. Revisa la conexión y repite." }

& $python -m torvis --instalar
if ($LASTEXITCODE -ne 0) { throw "No terminé de instalar Torvis. Lee el mensaje de arriba y repite el guion." }
Write-Host ""
Write-Host "Listo. Busca «Torvis» en el menú Inicio, o escribe «torvis» en una terminal nueva."
