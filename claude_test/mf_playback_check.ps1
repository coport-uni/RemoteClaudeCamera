# Stage 1 check: decode a frame of each probe clip through Windows Media Foundation (the stack the Windows player uses).
param([string[]]$Paths)

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Editing.MediaClip, Windows.Media.Editing, ContentType = WindowsRuntime]
$null = [Windows.Media.Editing.MediaComposition, Windows.Media.Editing, ContentType = WindowsRuntime]

$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1

function Wait-Async($operation, [Type]$resultType) {
    $task = $asTask.MakeGenericMethod($resultType).Invoke($null, @($operation))
    $task.Wait() | Out-Null
    $task.Result
}

foreach ($path in $Paths) {
    $full = (Resolve-Path $path).Path
    try {
        $file = Wait-Async ([Windows.Storage.StorageFile]::GetFileFromPathAsync($full)) ([Windows.Storage.StorageFile])
        $clip = Wait-Async ([Windows.Media.Editing.MediaClip]::CreateFromFileAsync($file)) ([Windows.Media.Editing.MediaClip])
        $composition = New-Object Windows.Media.Editing.MediaComposition
        # Windows PowerShell 5.1 hides Add on the projected WinRT list; call it through the interface.
        [System.Collections.Generic.ICollection[Windows.Media.Editing.MediaClip]].GetMethod('Add').Invoke($composition.Clips, @($clip))
        $middle = [TimeSpan]::FromTicks($clip.OriginalDuration.Ticks / 2)
        $stream = Wait-Async ($composition.GetThumbnailAsync($middle, 320, 180, [Windows.Media.Editing.VideoFramePrecision]::NearestFrame)) ([Windows.Graphics.Imaging.ImageStream])
        "{0}: OK, duration {1:N3} s, thumbnail {2} bytes" -f $path, $clip.OriginalDuration.TotalSeconds, $stream.Size
    } catch {
        $detail = $_.Exception
        while ($detail.InnerException) { $detail = $detail.InnerException }
        "{0}: FAILED, {1}: {2}" -f $path, $detail.GetType().Name, $detail.Message
    }
}
