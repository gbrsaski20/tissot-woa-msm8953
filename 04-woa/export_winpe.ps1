$ErrorActionPreference = 'Stop'
$dism = Join-Path $env:WINDIR 'System32\dism.exe'
$esd = 'C:\Users\Administrator\Downloads\22000.318.211104-1236.co_release_svc_refresh_CLIENTCONSUMER_RET_A64FRE_en-us.esd'
$out = 'C:\Users\Administrator\Desktop\tissot-uefi-backup\04-woa\winpe'
$media = Join-Path $out 'media'

New-Item -ItemType Directory -Force -Path $out | Out-Null

Write-Host '== Export setup media (index 1) =='
& $dism /Export-Image /SourceImageFile:"$esd" /SourceIndex:1 /DestinationImageFile:"$out\setup.wim" /Compress:max
if ($LASTEXITCODE -ne 0) { throw "export index 1 failed: $LASTEXITCODE" }

Write-Host '== Apply setup media =='
if (Test-Path $media) { Remove-Item -Recurse -Force $media }
New-Item -ItemType Directory -Force -Path $media | Out-Null
& $dism /Apply-Image /ImageFile:"$out\setup.wim" /index:1 /ApplyDir:"$media"
if ($LASTEXITCODE -ne 0) { throw "apply setup media failed: $LASTEXITCODE" }

Write-Host '== Export WinPE ARM64 (index 2) =='
& $dism /Export-Image /SourceImageFile:"$esd" /SourceIndex:2 /DestinationImageFile:"$out\boot.wim" /Compress:max
if ($LASTEXITCODE -ne 0) { throw "export index 2 failed: $LASTEXITCODE" }

Write-Host '== Replace sources\boot.wim =='
$src = Join-Path $media 'sources\boot.wim'
if (Test-Path $src) { Remove-Item -Force $src }
Copy-Item (Join-Path $out 'boot.wim') $src -Force

Write-Host '== Result =='
Get-ChildItem -Recurse $media | Where-Object { -not $_.PSIsContainer } |
    Sort-Object Length -Descending | Select-Object -First 12 FullName,@{n='MB';e={[math]::Round($_.Length/1MB,1)}} | Format-Table -AutoSize
$total = (Get-ChildItem -Recurse $media | Where-Object { -not $_.PSIsContainer } | Measure-Object Length -Sum).Sum
Write-Host ("Total: {0:N0} MB" -f ($total/1MB))
