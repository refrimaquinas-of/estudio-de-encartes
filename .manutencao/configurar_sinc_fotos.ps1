param([switch]$SomenteRegistrar)
$ErrorActionPreference="Stop"
$sourceDir=Split-Path -Parent $MyInvocation.MyCommand.Path
$scriptPath=Join-Path $sourceDir "sincronizar_fotos.py"
$pythonwPath=(Get-Command pythonw.exe).Source
$taskName="Refrimaquinas - Sincronizar fotos do Estudio de Encartes"
$action=New-ScheduledTaskAction -Execute $pythonwPath -Argument ('"'+$scriptPath+'"') -WorkingDirectory $sourceDir
$trigger=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(15) -RepetitionInterval (New-TimeSpan -Minutes 15)
$principal=New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$settings=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName $taskName -Description "Publica novas fotos e alterações do e-commerce para consulta por código no Estúdio. Executa enquanto a conta da estação está conectada." -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Select-Object TaskName,State
if(-not $SomenteRegistrar){Start-ScheduledTask -TaskName $taskName}


