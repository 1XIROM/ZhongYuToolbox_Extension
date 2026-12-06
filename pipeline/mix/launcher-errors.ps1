param([ValidateSet('elevation', 'python')][string]$Reason)
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
if ($Reason -eq 'elevation') {
    [Console]::Error.WriteLine('[错误] 未获得 Windows 管理员权限，或启动失败。')
} else {
    [Console]::Error.WriteLine('[错误] 找不到 Python 3.10 或更新版本，请安装后重新打开。')
}
