# Publish the game to GitHub Pages (first run creates the repo; later runs push updates).
$ErrorActionPreference = 'Continue'  # native stderr must not abort (PS 5.1)
Set-Location $PSScriptRoot
$git = 'C:\Program Files\Git\cmd\git.exe'
$gh = 'C:\Program Files\GitHub CLI\gh.exe'
$repo = 'pitch-star'

# Regression checks first (user, 2026-12-08, relayed: "I prefer that performance not slide (get forgotten)"):
# nothing is published while a thing the user asked for, or a fixed bug, is broken. Report: tools\regress.log
$py = "$HOME\PitchScoreGameTools\venv\Scripts\python.exe"
& $py "$PSScriptRoot\tools\regress.py"
if ($LASTEXITCODE -ne 0) { Write-Host 'NOT published: regression checks failed (see above, or tools\regress.log).' -ForegroundColor Red; exit 1 }

& $gh auth status 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    $env:GH_CONFIG_DIR = "$HOME\PitchScoreGameTools\gh"
    & $gh auth status 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Not logged in to GitHub. Run: gh auth login' }
}
$login = & $gh api user --jq .login
$id = & $gh api user --jq .id
& $gh auth setup-git

# commit identity = GitHub no-reply address (keeps your real email private)
& $git config user.name $login
& $git config user.email "$id+$login@users.noreply.github.com"
# stamp a build id into asset URLs + cache name so phones/PCs never mix old and new files
$build = Get-Date -Format 'yyyyMMddHHmm'
$utf8 = New-Object System.Text.UTF8Encoding $false
foreach ($f in 'app\index.html', 'app\app.js', 'app\sw.js') {
    $p = Join-Path $PSScriptRoot $f
    $txt = [IO.File]::ReadAllText($p)
    $txt = [regex]::Replace($txt, '(\.(?:js|css))\?v=\w+', "`$1?v=$build")
    $txt = [regex]::Replace($txt, "psg-v\w+", "psg-v$build")
    [IO.File]::WriteAllText($p, $txt, $utf8)
}
Write-Host "Build $build"
& $git add -A
& $git diff --cached --quiet
if ($LASTEXITCODE -ne 0) { & $git commit -q -m "Update Pitch Star" }

& $git remote get-url origin 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    & $gh repo create $repo --public --source . --remote origin --push --description 'Pitch Star - karaoke pitch practice game'
    & $gh api -X POST "repos/$login/$repo/pages" -f 'source[branch]=main' -f 'source[path]=/' | Out-Null
} else {
    & $git push -q origin main
}
Write-Host ''
Write-Host "Published. Site (may take ~1 min to update): https://$login.github.io/$repo/app/" -ForegroundColor Green
