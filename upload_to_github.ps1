# ═══════════════════════════════════════════════════════════════════
# STEP-BY-STEP GITHUB UPLOAD GUIDE FOR AIREVIEWHUB
# ═══════════════════════════════════════════════════════════════════

Write-Host "`n═══════════════════════════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host "         AIREVIEWHUB - GITHUB UPLOAD ASSISTANT" -ForegroundColor Cyan
Write-Host "═══════════════════════════════════════════════════════════════════`n" -ForegroundColor Cyan

# Check if Git is installed
Write-Host "[1/7] Checking Git installation..." -ForegroundColor Yellow
$gitInstalled = Get-Command git -ErrorAction SilentlyContinue
if ($gitInstalled) {
    $gitVersion = git --version
    Write-Host "SUCCESS Git is installed: $gitVersion`n" -ForegroundColor Green
} else {
    Write-Host "ERROR Git is not installed. Please install Git from https://git-scm.com/`n" -ForegroundColor Red
    exit
}

# Check current directory
Write-Host "[2/7] Current directory:" -ForegroundColor Yellow
Write-Host "  $(Get-Location)`n" -ForegroundColor White

# Initialize Git (if not already initialized)
Write-Host "[3/7] Initializing Git repository..." -ForegroundColor Yellow
if (Test-Path ".git") {
    Write-Host "SUCCESS Git repository already initialized`n" -ForegroundColor Green
} else {
    git init
    Write-Host "SUCCESS Git repository initialized`n" -ForegroundColor Green
}

# Check Git configuration
Write-Host "[4/7] Checking Git configuration..." -ForegroundColor Yellow
$userName = git config user.name
$userEmail = git config user.email

if (-not $userName -or -not $userEmail) {
    Write-Host "WARNING Git identity not configured" -ForegroundColor Yellow
    Write-Host "`nPlease configure your Git identity with these commands:" -ForegroundColor White
    Write-Host '  git config --global user.name "Your Name"' -ForegroundColor Cyan
    Write-Host '  git config --global user.email "your.email@example.com"' -ForegroundColor Cyan
    Write-Host ""
} else {
    Write-Host "SUCCESS Git identity configured:" -ForegroundColor Green
    Write-Host "  Name:  $userName" -ForegroundColor White
    Write-Host "  Email: $userEmail`n" -ForegroundColor White
}

# Show files to be committed
Write-Host "[5/7] Files ready for commit:" -ForegroundColor Yellow
Write-Host "  Checking repository status...`n" -ForegroundColor White
git status --short | Select-Object -First 20
$fileCount = (git ls-files -o --exclude-standard | Measure-Object).Count
Write-Host "`n  Total new/modified files: $fileCount`n" -ForegroundColor White

# Add all files
Write-Host "[6/7] Adding files to Git..." -ForegroundColor Yellow
git add .
Write-Host "✓ Files staged for commit`n" -ForegroundColor Green

# Create initial commit
Write-Host "[7/7] Creating initial commit..." -ForegroundColor Yellow
$commitMessage = "Initial commit: AIReviewHub - Automated Code Defect Detection System with Transformer Models"
git commit -m "$commitMessage"
Write-Host "✓ Initial commit created`n" -ForegroundColor Green

Write-Host "═══════════════════════════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host "SUCCESS Files staged for commit`n" -ForegroundColor Green

# Create initial commit
Write-Host "[7/7] Creating initial commit..." -ForegroundColor Yellow
$commitMessage = "Initial commit: AIReviewHub - Automated Code Defect Detection System with Transformer Models"
git commit -m "$commitMessage"
Write-Host "SUCCESS  → Keep it Public or Private (your choice)" -ForegroundColor White
Write-Host "   → Do NOT initialize with README, .gitignore, or license`n" -ForegroundColor Red

Write-Host "2. After creating the repository, run these commands:" -ForegroundColor Yellow
Write-Host "   (Replace YOUR-USERNAME with your actual GitHub username)`n" -ForegroundColor White

Write-Host '   git remote add origin https://github.com/YOUR-USERNAME/AIReviewHub.git' -ForegroundColor Cyan
Write-Host '   git branch -M main' -ForegroundColor Cyan
Write-Host '   git push -u origin main' -ForegroundColor Cyan

Write-Host "`n3. Or use SSH (if you have SSH keys configured):`n" -ForegroundColor Yellow
Write-Host '   git remote add origin git@github.com:YOUR-USERNAME/AIReviewHub.git' -ForegroundColor Cyan
Write-Host '   git branch -M main' -ForegroundColor Cyan
Write-Host '   git push -u origin main' -ForegroundColor Cyan

Write-Host "`n═══════════════════════════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host "         IMPORTANT NOTES" -ForegroundColor Cyan
Write-Host "═══════════════════════════════════════════════════════════════════`n" -ForegroundColor Cyan

Write-Host "⚠ Large Files:" -ForegroundColor Yellow
Write-Host "  • Model files (*.pt, *.pth) are excluded via .gitignore" -ForegroundColor White
Write-Host "  • Data folders (data/, datasets/, models/) are excluded" -ForegroundColor White
Write-Host "  • If you need to include them and they're >100MB, use Git LFS" -ForegroundColor White

Write-Host "`n📦 What's Included:" -ForegroundColor Yellow
Write-Host "  • Source code (Python, JavaScript)" -ForegroundColor Green
Write-Host "  • Configuration files (requirements.txt, package.json)" -ForegroundColor Green
Write-Host "  • Documentation (README.md, PRESENTATION_GUIDE.md)" -ForegroundColor Green
Write-Host "WARNING Large Files:" -ForegroundColor Yellow
Write-Host "  - Model files (*.pt, *.pth) are excluded via .gitignore" -ForegroundColor White
Write-Host "  - Data folders (data/, datasets/, models/) are excluded" -ForegroundColor White
Write-Host "  - If you need to include them and they're >100MB, use Git LFS" -ForegroundColor White

Write-Host "`nINFO What's Included:" -ForegroundColor Yellow
Write-Host "  - Source code (Python, JavaScript)" -ForegroundColor Green
Write-Host "  - Configuration files (requirements.txt, package.json)" -ForegroundColor Green
Write-Host "  - Documentation (README.md, PRESENTATION_GUIDE.md)" -ForegroundColor Green
Write-Host "  - Scripts (training, evaluation, preprocessing)" -ForegroundColor Green

Write-Host "`nSUCCESS