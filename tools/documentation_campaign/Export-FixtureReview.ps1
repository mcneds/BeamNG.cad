# Capture the current compiled WinForms fixture editor against a saved generation.
param(
    [Parameter(Mandatory)][string]$BuildDirectory,
    [Parameter(Mandatory)][string]$Generation,
    [Parameter(Mandatory)][string]$Destination
)
$ErrorActionPreference = 'Stop'
if ([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') { throw 'Use Windows PowerShell -STA.' }
$reviewPath = Join-Path (Resolve-Path $Generation) 'review.json'
$review = Get-Content -LiteralPath $reviewPath -Raw | ConvertFrom-Json
$graphPath = Join-Path $Generation 'source/mochi_raw.jbeam'
$graphHash = (Get-FileHash -LiteralPath $graphPath).Hash.ToLowerInvariant()
if ($graphHash -ne $review.graph_sha256) { throw 'The generation and fixture review identify different physical graphs.' }
$out = New-Item -ItemType Directory -Path $Destination
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
$assembly = [Reflection.Assembly]::LoadFrom((Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')))
$type = $assembly.GetType('BeamNG.Cad.UI.FixtureReview',$true)
$form = $type.GetConstructor([type[]]@([string])).Invoke([object[]]@([string]$reviewPath))
$flags = [Reflection.BindingFlags]'Instance,NonPublic'
function Save-Control($control, $name) {
    $bmp = New-Object Drawing.Bitmap $control.Width,$control.Height
    try {
        $control.DrawToBitmap($bmp,$control.ClientRectangle)
        $bmp.Save((Join-Path $out.FullName $name),[Drawing.Imaging.ImageFormat]::Png)
    } finally { $bmp.Dispose() }
}
try {
    $form.StartPosition = 'Manual'
    $form.Location = New-Object Drawing.Point -3000,-3000
    $form.ShowInTaskbar = $false
    $form.Show()
    $mode = $form.Controls.Find('FixtureMode',$true)[0]
    $mode.SelectedItem = 'Flex loads'
    [Windows.Forms.Application]::DoEvents()
    $graph = $type.GetField('graph',$flags).GetValue($form)
    $state = $type.GetField('review',$flags).GetValue($form)
    $fixture = $graph.Fixture
    if ($mode.SelectedItem -ne 'Flex loads' -or $fixture -ne $state.fixtures['flex']) { throw 'Expected the active flex load case.' }
    Save-Control $form 'editor.png'
    Save-Control $graph 'graph.png'
    $data = [ordered]@{
        graphSha256=$graphHash; case=$mode.Text; nodes=$state.nodes; beams=$state.beams
        fixed=@($fixture.fixed_nodes); loads=$fixture.load_vectors
        yaw=$graph.GetType().GetField('yaw',$flags).GetValue($graph)
        pitch=$graph.GetType().GetField('pitch',$flags).GetValue($graph)
    }
    $points = $graph.GetType().GetField('screen',$flags).GetValue($graph)
    $projected = [ordered]@{}
    foreach ($id in @($fixture.fixed_nodes)+@($fixture.load_nodes)) {
        $point = $points[$id]
        $projected[$id] = @($point.X,$point.Y)
    }
    $info = @{size=@($graph.Width,$graph.Height); projected=$projected; reviewSha256=(Get-FileHash $reviewPath).Hash.ToLowerInvariant()}
    $utf8 = New-Object Text.UTF8Encoding($false)
    foreach ($entry in @{ 'fixture.json'=$data; 'native-state.json'=$info }.GetEnumerator()) {
        [IO.File]::WriteAllText((Join-Path $out.FullName $entry.Key),(ConvertTo-Json -InputObject $entry.Value -Depth 8 -Compress),$utf8)
    }
    Write-Output "$($mode.Text): $($state.nodes.Length) nodes, $($state.beams.Length) beams, $($fixture.fixed_nodes.Length) supports, $($fixture.load_nodes.Length) loads."
} finally { $form.Dispose() }
