param([Parameter(Mandatory)][string]$BuildDirectory)
$ErrorActionPreference = 'Stop'
if ([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') { throw 'Use Windows PowerShell -STA.' }
Add-Type -AssemblyName System.Windows.Forms
Add-Type -ReferencedAssemblies System.Core,System.Windows.Forms,System.Drawing -TypeDefinition @'
using System;
using System.Reflection;
using System.Runtime.Remoting.Messaging;
using System.Runtime.Remoting.Proxies;
using System.Runtime.Serialization;
using System.Windows.Forms;

// Exercise the compiled button and its private route switch without opening
// a CAD document, a browser, the user's clipboard, or a job store.
public sealed class CommandProbe : RealProxy {
    public string Last;
    public int Count;
    public CommandProbe(Type contract) : base(contract) {}
    public override IMessage Invoke(IMessage message) {
        var call = (IMethodCallMessage)message;
        if (call.MethodBase.DeclaringType.IsInterface) { Last = call.MethodName; Count++; }
        return new ReturnMessage(null, null, 0, call.LogicalCallContext, call);
    }
    public static Button Factory(MethodInfo factory) {
        var parameters = factory.GetParameters();
        if (parameters.Length == 0) return (Button)factory.Invoke(null, null);
        var type = parameters[0].ParameterType;
        if (!type.IsSealed) throw new Exception("A factory must require its concrete view");
        try {
            factory.Invoke(null, new object[]{null});
            throw new Exception("Accepted null view");
        } catch (TargetInvocationException e) {
            if (!(e.InnerException is ArgumentNullException)) throw;
        }
        // Only bind the real delegate. Never execute an uninitialized view.
        var owner = FormatterServices.GetUninitializedObject(type);
        GC.SuppressFinalize(owner);
        var button = (Button)factory.Invoke(null, new[]{owner});
        var contract = type.Assembly.GetType(type.Namespace + ".I" + type.Name + "Commands", true);
        var map = type.GetInterfaceMap(contract);
        var method = map.TargetMethods[Array.IndexOf(map.InterfaceMethods,contract.GetMethod(factory.Name))];
        var action = (Action)button.GetType().GetField("execute",BindingFlags.Instance|BindingFlags.NonPublic).GetValue(button);
        if (action.Target != owner || action.Method != method || action.GetInvocationList().Length != 1)
            throw new Exception("Wrong production delegate for " + factory.Name);
        return button;
    }
    public static void Reject(ConstructorInfo ctor, object route, object owner) {
        try { ctor.Invoke(new[]{route,owner}); }
        catch (TargetInvocationException e) { if(e.InnerException is ArgumentException) return; throw; }
        throw new Exception("Accepted invalid command construction");
    }
    public static void CheckHelp(ButtonBase button, object binding, string link) {
        var field = binding.GetType().GetField("navigate", BindingFlags.Instance|BindingFlags.NonPublic);
        int count = 0;
        Action<string,bool> visit = (url,copy) => {
            if (url != link || copy != (count % 2 == 1)) throw new Exception("Wrong handbook dispatch " + url);
            count++;
        };
        field.SetValue(binding, visit);
        foreach (var key in new[]{Keys.F1,Keys.Control|Keys.F1}) {
            var args = new KeyEventArgs(key);
            typeof(Control).GetMethod("OnKeyDown", BindingFlags.Instance|BindingFlags.NonPublic).Invoke(button,new[]{args});
            if (!args.SuppressKeyPress) throw new Exception("Missing F1");
        }
        var menu = button.ContextMenuStrip;
        if (menu == null || menu.Items[0].Text != "Open handbook entry" || menu.Items[1].Text != "Copy handbook link")
            throw new Exception("Missing handbook menu");
        for(int i=0;i<2;i++) {
            menu.Show(button,0,0);
            try { menu.Items[i].PerformClick(); } finally { menu.Close(); }
        }
        if (count != 4) throw new Exception("Duplicate or missing handbook callback");
    }
}
'@
$assembly = [Reflection.Assembly]::LoadFrom((Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')))
$type = $assembly.GetType('BeamNG.Cad.UI.ButtonHandbook', $true)
$registered = $assembly.GetType('BeamNG.Cad.UI.RegisteredButton', $true)
$static = [Reflection.BindingFlags]'Static,NonPublic'
$instance = [Reflection.BindingFlags]'Instance,NonPublic'
$inventory = Get-Content "$PSScriptRoot/campaigns/areas/architecture/commands.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$catalog = @{}
Get-Content "$PSScriptRoot/../beamng.cad/UI/button_help.json" -Raw -Encoding UTF8 | ConvertFrom-Json | ForEach-Object {
    foreach ($row in $_) { $catalog[$row.id] = $row }
}
$hints = @{
    'capture'='mounting points'; 'status'='pinned identity'; 'results'='telemetry'
    'verify-package'='fastener and attachment checks'; 'new-from-cad'='native mates'
    'choose-project-location'='new CAD project'; 'show-in-solidworks'='Appearance CAD'
    'generate-component-preview'='current mounts'; 'estimate-from-cad'='spacing, alpha and offset'
    'refresh-tagged-cad'='resolve mount points'; 'verify-scenarios'='first failed scenario'
    'check-archive-spawn'='pinned ZIP'; 'choose-vehicle-calibration'='pin a calibration'
    'clear-calibration'='default vehicle build settings'
    'start-fresh-from-cad'='unassigned groups'
    'import-physics-template'='empty project'
    'reset-to-imported-template'='saves a backup'
    'package-saved-appearances'='selected physical package'
    'align-appearance'='absolute offset'
    'apply-alignment'='assembly origin'
    'save-visual-assignment'='visible mesh'
    'new-component'='empty component group'
    'create-new-group'='numbered suffix'
    'set-to-selected'='current CAD selection'
    'assign-whole-components'='whole occurrence'
    'add-to-component'='existing bodies'
    'clear-bodies'='remain in the CAD assembly'
    'frame-attachments'='saved fasteners'
    'save-all'='including filtered groups'
    'fastener-settings'='Show or hide'
    'use-saved-frame'='Calibrate the frame again'
    'show-saved-selection'='Reopen Frame'
    'load-frame-data'='Resolve lightweight components'
    'remove-selected'='copied bodies'
    'use-current-selection'='current frame ID'
    'remove-assignment'='separate project group'
    'reset-hull-defaults'='short delay'
    'move-selection-to-tabs'='at least one body'
    'move-selection-to-frame'='empty Tabs group'
    'remove-component'='incident fasteners'
    'remove'='unused automatic points'
    'recover-and-hide'='previous working copy'
    'remove-and-hide'='preserve native mates'
    'create-independent-mod-copy'='new package identity'
    'capture-solidworks-viewport'='1024 by 576'
    'show-cad'='saved endpoint group'
    'capture-input'='upstream port centre'
    'capture-output'='downstream port centre'
    'clear-axis-point'='optional axis point'
    'capture-reaction-axis-point'='halfshaft reaction axis'
    'capture-port-centre'='release its joint binding'
    'capture-port-centre-as-midpoint'='two assembly datums'
    'capture-port-axis-point'='approved joint'
    'measure-shaft'='saved torque route'
    'capture-shaft-axis'='shaft cylinder'
    'capture-input-cap'='circular input cap'
    'capture-output-cap'='recorded input cap'
    'save-shaft-measurement'='input to output'
    'cancel-measurement'='saved axis and caps'
    'moving-pieces-split-for-mates'='assigned CAD body'
    'zoom-to-selected-bodies'='owning occurrences'
    'save-classifications'='fresh mate scan'
    'open-suspension-setup'='captures no wheel datum'
    'assign-to-selected-bodies'='selected rows'
    'classify-steering-rack-parts'='active configuration'
    'set-up-coilover-parts-and-springs'='generated spring geometry'
    'apply-settings'='same field'
    'choose-build-directory'='Check write access'
}
function Assert-Help([Windows.Forms.ButtonBase]$button, [string]$anchor) {
    $entry = $type.GetMethod('ForControl',$static).Invoke($null,@($button))
    $link = 'https://beamng-cad.mcneds.dev/reference/add-in-buttons/#' + $anchor
    $hover = $tooltip.GetToolTip($button)
    if (!$entry -or $entry.id -cne $anchor -or $entry.GetType().GetProperty('id').CanWrite -or
        $entry.GetType().GetProperty('Link',$instance).GetValue($entry) -cne $link -or
        !$hover.Contains($catalog[$anchor].description) -or !$hover.Contains('Right-click') -or
        ($hints[$anchor] -and !$hover.Contains($hints[$anchor]))) { throw "Incorrect hover or identity for $anchor" }
    $ops = $entry.GetType().GetProperty('Operations',$instance).GetValue($entry)
    if (($ops -join ',') -cne ($catalog[$anchor].operations -join ',')) { throw "Wrong operations for $anchor" }
    [CommandProbe]::CheckHelp($button,$binding,$link)
}
$root = New-Object System.Windows.Forms.Panel
try {
    $binding = $type.GetMethod('Attach',$static).Invoke($null,@($root.PSObject.BaseObject))
    $again = $type.GetMethod('Attach',$static).Invoke($null,@($root.PSObject.BaseObject))
    if ($binding -ne $again) { throw 'Duplicate root binding' }
    $tooltip = $type.GetField('hover',$instance).GetValue($binding)
    $ctors = @($registered.GetConstructors([Reflection.BindingFlags]'Instance,Public,NonPublic'))
    if ($ctors.Count -ne 1 -or !$ctors[0].IsPrivate -or !$registered.IsSealed) { throw 'Unrestricted construction' }
    $ctor = $ctors[0]
    $routes = $registered.GetNestedType('Route',[Reflection.BindingFlags]::NonPublic)
    [CommandProbe]::Reject($ctor,[Enum]::ToObject($routes,-1),$null)
    $count = 0
    foreach ($item in $inventory.routes.PSObject.Properties) {
        $spec = $item.Value
        if ($spec.alternateFor) { continue }
        $route = [Enum]::Parse($routes,$item.Name)
        $factory = $registered.GetMethod($item.Name,$static)
        [CommandProbe]::Reject($ctor,$route,[object]::new())
        $button = [CommandProbe]::Factory($factory)
        $root.Controls.Add($button)
        Assert-Help $button $spec.id
        if ($button.Name -cne [string]$spec.name) { throw "Incorrect control name for $route" }
        $button.Text = 'Renamed fixture action'
        $button.Name = 'RefreshDiagnostics'
        Assert-Help $button $spec.id
        if ($spec.view -eq 'Dialog') {
            $dialog = New-Object Windows.Forms.Form
            try {
                $dialog.Controls.Add($button)
                $registered.GetMethod('OnClick',$instance).Invoke($button,@([EventArgs]::Empty))
                if ($dialog.DialogResult -ne 'OK') { throw "Missing dialog result for $route" }
            } finally { $dialog.Dispose() }
        } else {
            [CommandProbe]::Reject($ctor,$route,$null)
            $contract = $assembly.GetType("BeamNG.Cad.UI.I$($spec.view)Commands",$true)
            $probe = [CommandProbe]::new($contract)
            $proxyButton = $ctor.Invoke(@($route,$probe.GetTransparentProxy()))
            $proxyButton.Text = 'Other caption'
            $script:unregistered = 0
            $proxyButton.add_Click([EventHandler]{$script:unregistered++})
            $proxyButton.PerformClick()
            if ($script:unregistered) { throw "Second click path for $route" }
            if ($probe.Count -ne 1 -or $probe.Last -cne $item.Name) { throw "Incorrect dispatch for $route count=$($probe.Count) last=$($probe.Last)" }
            $proxyButton.Dispose()
        }
        $button.Dispose()
        $count++
    }
    if ($count -ne [Enum]::GetValues($routes).Length) { throw 'Unexpected factory set' }
    $panel = [Activator]::CreateInstance($assembly.GetType('BeamNG.Cad.UI.TemplateImportPanel'),$true)
    $root.Controls.Add($panel)
    $import = $panel.Controls.Find('ImportPhysicsTemplate',$true)[0]
    $script:imports = $script:continues = 0
    $panel.add_ImportRequested([Action]{$script:imports++})
    $panel.add_ContinueRequested([Action]{$script:continues++})
    $import.PerformClick()
    $panel.SetState(2,'fixture')
    Assert-Help $import 'continue-with-imported-template'
    $import.PerformClick()
    $panel.SetState(0,'')
    Assert-Help $import 'import-physics-template'
    if ($script:imports -ne 1 -or $script:continues -ne 1) { throw 'Template dispatch drift' }
    $step = [Activator]::CreateInstance($assembly.GetType('BeamNG.Cad.UI.WorkflowNextStep'),$true)
    $root.Controls.Add($step)
    $next = $step.Controls.Find('WorkflowNextAction',$true)[0]
    foreach ($handoff in @($true,$false)) {
        $registered.GetMethod('ShowNextStep',$instance).Invoke($next,@($handoff,'Same caption'))
        Assert-Help $next $(if ($handoff) {'open-companion'} else {'next-workflow-action'})
    }
    $companion = [Activator]::CreateInstance($assembly.GetType('BeamNG.Cad.UI.CompanionAssemblyPanel'),$true)
    $root.Controls.Add($companion)
    $geometry = $companion.Controls.Find('RefreshCompanionGeometry',$true)[0]
    if ($geometry.Text -cne $catalog['refresh-companion-geometry'].label) { throw 'Geometry option caption drift' }
    Assert-Help $geometry 'refresh-companion-geometry'
    $choice = $companion.Controls.Find('CopyDetailedAppearances',$true)[0]
    if ($choice -isnot [Windows.Forms.CheckBox] -or !$choice.Checked) { throw 'Missing default appearance choice' }
    Assert-Help $choice 'copy-detailed-appearances'
    $plain = New-Object System.Windows.Forms.Button
    $root.Controls.Add($plain)
    $plain.Text = 'Status'
    if ($tooltip.GetToolTip($plain)) { throw 'Unregistered control acquired job identity' }
    foreach ($anchor in @('open-source-project','open-current-companion','show-material-body-in-solidworks','refresh-materials')) {
        $plain.Name = [string]$catalog[$anchor].name
        $plain.Text = $catalog[$anchor].label
        if ($tooltip.GetToolTip($plain)) { throw "Unregistered control acquired workspace identity $anchor" }
    }
    foreach ($anchor in @('project-setup-start-fresh',
        'open-logs-folder','export-diagnostics','refresh-diagnostics','overview-verify-package',
        'build')) {
        $plain.Name = [string]$catalog[$anchor].name
        $plain.Text = $catalog[$anchor].label
        Assert-Help $plain $anchor
    }
    $bar = New-Object System.Windows.Forms.ToolStrip
    $root.Controls.Add($bar)
    $fit = $bar.Items.Add('Fit')
    if (!$fit.ToolTipText.Contains('entire device graph')) { throw 'Missing canvas toolstrip help.' }
    $plainCheck = $bar.Items.Add('Check graph')
    if ($plainCheck.ToolTipText.Contains('invalid connections')) { throw 'Unregistered toolstrip acquired graph identity.' }
    $graphCommand = [CommandProbe]::Factory($registered.GetMethod('CheckDrivelineGraph',$static))
    $graphItem = $registered.GetMethod('AsStripButton',$instance).Invoke($graphCommand,@())
    $graphItem.Text = 'Renamed graph check'
    [void]$bar.Items.Add($graphItem)
    if (!$graphItem.ToolTipText.Contains('invalid connections')) { throw 'Missing graph toolstrip help.' }
    $addin = $assembly.GetType('BeamNG.Cad.MainSwAddIn',$true)
    foreach ($member in $inventory.bar.PSObject.Properties) {
        $group,$name = $member.Name.Split('.')
        $enum = $addin.GetNestedType($group,[Reflection.BindingFlags]::NonPublic)
        $value = [Enum]::Parse($enum,$name)
        $entry = $addin.GetMethod('HelpFor',$static,$null,@($enum),$null).Invoke($null,@($value))
        if ([int]$value -ne $member.Value[0] -or $entry.id -cne $member.Value[1]) { throw $member.Name }
    }
    Write-Output "Verified $count factories, view dispatch, dialogs, dynamic help, F1, menus and command bar."
} finally {
    $root.Dispose()
}
