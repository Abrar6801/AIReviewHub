# GitHub Upload Assistant for AIReviewHub
# Run this script to prepare your repository for GitHub

Write-Host "`n================================================================" -ForegroundColor Cyan
Write-Host "      AIREVIEWHUB - GITHUB UPLOAD ASSISTANT" -ForegroundColor Cyan
Write-Host "================================================================`n" -ForegroundColor Cyan

# Check Git installation
Write-Host "[1/7] Checking Git installation..." -ForegroundColor Yellow
$gitInstalled = Get-Command git -ErrorAction SilentlyContinue
if ($gitInstalled) {
    $gitVersion = git --version
    Write-Host "[OK] Git is installed: $gitVersion`n" -ForegroundColor Green
} else {
    Write-Host "[ERROR] Git is not installed!`n" -ForegroundColor Red
    Write-Host "Please install Git from: https://git-scm.com/`n" -ForegroundColor White
    exit
}

# Show current directory
Write-Host "[2/7] Current directory:" -ForegroundColor Yellow
Write-Host "  $(Get-Location)`n" -ForegroundColor White

# Initialize Git repository
Write-Host "[3/7] Initializing Git repository..." -ForegroundColor Yellow
if (Test-Path ".git") {
    Write-Host "[OK] Git repository already initialized`n" -ForegroundColor Green
} else {
    git init
    Write-Host "[OK] Git repository initialized`n" -ForegroundColor Green
}

# Check Git configuration
Write-Host "[4/7] Checking Git configuration..." -ForegroundColor Yellow
$userName = git config user.name
$userEmail = git config user.email

if ($userName -and $userEmail) {
    Write-Host "[OK] Git identity configured:" -ForegroundColor Green
    Write-Host "  Name:  $userName" -ForegroundColor White
    Write-Host "  Email: $userEmail`n" -ForegroundColor White
} else {
    Write-Host "[WARNING] Git identity not configured`n" -ForegroundColor Yellow
    Write-Host "Configure with these commands:" -ForegroundColor White
    Write-Host '  git config --global user.name "Your Name"' -ForegroundColor Cyan
    Write-Host '  git config --global user.email "your.email@example.com"`n' -ForegroundColor Cyan
}

# Show repository status
Write-Host "[5/7] Checking repository status..." -ForegroundColor Yellow
$status = git status --short
if ($status) {
    Write-Host "Files to be committed (showing first 15):`n" -ForegroundColor White
    $status | Select-Object -First 15 | ForEach-Object { Write-Host "  $_" }
    $totalFiles = ($status | Measure-Object).Count
    if ($totalFiles -gt 15) {
        Write-Host "  ... and $($totalFiles - 15) more files" -ForegroundColor Gray
    }
    Write-Host ""
} else {
    Write-Host "[OK] Working directory clean`n" -ForegroundColor Green
}

# Add all files
Write-Host "[6/7] Adding files to staging area..." -ForegroundColor Yellow
git add .
Write-Host "[OK] Files staged for commit`n" -ForegroundColor Green

# Create initial commit
Write-Host "[7/7] Creating initial commit..." -ForegroundColor Yellow
$commitExists = git log --oneline -1 2>$null
if ($commitExists) {
    Write-Host "[INFO] Commits already exist in this repository" -ForegroundColor Cyan
    Write-Host "Latest commit: $commitExists`n" -ForegroundColor White
} else {
    $commitMessage = "Initial commit: AIReviewHub - Automated Code Defect Detection System"
    git commit -m $commitMessage
    Write-Host "[OK] Initial commit created`n" -ForegroundColor Green
}

# Display next steps
Write-Host "================================================================" -ForegroundColor Cyan
Write-Host "      NEXT STEPS - PUSH TO GITHUB" -ForegroundColor Cyan
Write-Host "================================================================`n" -ForegroundColor Cyan

Write-Host "Step 1: Create a new repository on GitHub" -ForegroundColor Yellow
Write-Host "  Go to: https://github.com/new" -ForegroundColor Cyan
Write-Host "  Repository name: AIReviewHub" -ForegroundColor White
Write-Host "  Choose Public or Private" -ForegroundColor White
Write-Host "  Do NOT initialize with README or .gitignore`n" -ForegroundColor Red

Write-Host "Step 2: Link your local repository to GitHub" -ForegroundColor Yellow
Write-Host "  Replace YOUR-USERNAME with your GitHub username:`n" -ForegroundColor White
Write-Host '  git remote add origin https://github.com/YOUR-USERNAME/AIReviewHub.git' -ForegroundColor Cyan
Write-Host '  git branch -M main' -ForegroundColor Cyan
Write-Host '  git push -u origin main' -ForegroundColor Cyan

Write-Host "`nAlternatively, use SSH (if configured):`n" -ForegroundColor Yellow
Write-Host '  git remote add origin git@github.com:YOUR-USERNAME/AIReviewHub.git' -ForegroundColor Cyan
Write-Host '  git branch -M main' -ForegroundColor Cyan
Write-Host '  git push -u origin main' -ForegroundColor Cyan

Write-Host "`n================================================================" -ForegroundColor Cyan
Write-Host "      IMPORTANT NOTES" -ForegroundColor Cyan
Write-Host "================================================================`n" -ForegroundColor Cyan

Write-Host "Files EXCLUDED from Git (via .gitignore):" -ForegroundColor Yellow
Write-Host "  - Large model files (*.pt, *.pth, *.bin)" -ForegroundColor Gray
Write-Host "  - Data directories (data/, datasets/, models/)" -ForegroundColor Gray
Write-Host "  - Virtual environments and caches" -ForegroundColor Gray
Write-Host "  - node_modules and frontend build files`n" -ForegroundColor Gray

Write-Host "Files INCLUDED in Git:" -ForegroundColor Yellow
Write-Host "  + Source code (Python and JavaScript)" -ForegroundColor Green
Write-Host "  + Configuration files" -ForegroundColor Green
Write-Host "  + Documentation (README, PRESENTATION_GUIDE)" -ForegroundColor Green
Write-Host "  + Training and evaluation scripts`n" -ForegroundColor Green

Write-Host "[OK] Your repository is ready to push to GitHub!`n" -ForegroundColor Green
