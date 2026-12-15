param(
 [string]$OutputDirectory=(Join-Path $PSScriptRoot '../beamng.cad/bin/Debug/net472'),
 [string]$Destination=(Join-Path $PSScriptRoot ('../artifacts/project-workspace-'+[Guid]::NewGuid().ToString('N'))),
 [switch]$Native,
 [switch]$NativeJoints,
 [string]$AutoConnectPython
)
$ErrorActionPreference='Stop'
. "$PSScriptRoot/SolidWorksSlot.ps1"
$BeamNGSolidWorksLease = if ($Native -or $NativeJoints) { Enter-SolidWorksSlot -Purpose $MyInvocation.MyCommand.Name -BuildDirectory $OutputDirectory }
try {
if([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA'){throw 'Run with 64-bit Windows PowerShell -STA'}
$OutputDirectory=(Resolve-Path -LiteralPath $OutputDirectory).Path
$Destination=[IO.Path]::GetFullPath($Destination)
if(Test-Path -LiteralPath $Destination){throw 'Use a fresh owned fixture directory'}
[void][IO.Directory]::CreateDirectory($Destination)
$refs=@('System.Core','System.Drawing','System.Windows.Forms','System.Web.Extensions',
 (Join-Path $OutputDirectory 'SolidWorks.Interop.sldworks.dll'),(Join-Path $OutputDirectory 'SolidWorks.Interop.swconst.dll'),
 'System.IO.Compression')
foreach($ref in $refs[4..5]){[void][Reflection.Assembly]::LoadFrom($ref)}
Add-Type -ReferencedAssemblies $refs -TypeDefinition @'
using System;
using System.IO;
using System.Linq;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using System.Drawing;
using System.Windows.Forms;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;
public static class ProjectWorkspaceTest {
 const BindingFlags Flags=BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic;
 static readonly string[] LegacyShaftRoles={"fl_halfshaft","fr_halfshaft","rl_halfshaft","rr_halfshaft","front_propshaft","cvt_output_shaft"};
 static Assembly code;static string output;static List<string> passed=new List<string>();static List<string> uiErrors=new List<string>();
 static string diagnosticRoot,diagnosticDestination,diagnosticOpened;
 static object diagnosticSession,previousDiagnosticFactory;
 static FieldInfo diagnosticFactory;
 static int diagnosticExports;
 static volatile bool diagnosticExportThrows,diagnosticDialogThrows,diagnosticOpenThrows;
 static readonly System.Threading.ManualResetEventSlim diagnosticEntered=new System.Threading.ManualResetEventSlim(false);
 static readonly System.Threading.ManualResetEventSlim diagnosticRelease=new System.Threading.ManualResetEventSlim(true);
 [DllImport("ole32.dll")] static extern int GetRunningObjectTable(int r,out IRunningObjectTable t);
 [DllImport("ole32.dll")] static extern int CreateBindCtx(int r,out IBindCtx c);
 delegate bool WindowCallback(IntPtr window,IntPtr data);
 [DllImport("user32.dll")] static extern bool EnumWindows(WindowCallback callback,IntPtr data);
 [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window,out uint process);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr window,System.Text.StringBuilder text,int size);
 [DllImport("user32.dll")] static extern bool PostMessage(IntPtr window,uint message,IntPtr w,IntPtr l);
 [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr window,uint message,IntPtr w,IntPtr l);
 [DllImport("user32.dll")] static extern bool GetKeyboardState(byte[] state);
 [DllImport("user32.dll")] static extern bool SetKeyboardState(byte[] state);
 sealed class ContextMenuProbe : NativeWindow,IDisposable {
  public bool Received;
  public ContextMenuProbe(Control parent){AssignHandle(parent.Handle);}
  protected override void WndProc(ref Message message){
   if(message.Msg==0x007B){Received=true;return;}
   base.WndProc(ref message);
  }
  public void Dispose(){ReleaseHandle();}
 }
 public static ISldWorks Find(int pid){
  IRunningObjectTable table;IBindCtx ctx;GetRunningObjectTable(0,out table);CreateBindCtx(0,out ctx);IEnumMoniker list;table.EnumRunning(out list);var m=new IMoniker[1];
  try{while(list.Next(1,m,IntPtr.Zero)==0){try{string n;m[0].GetDisplayName(ctx,null,out n);if(n=="SolidWorks_PID_"+pid){object app;table.GetObject(m[0],out app);return (ISldWorks)app;}}finally{Marshal.ReleaseComObject(m[0]);}}return null;}
  finally{Marshal.ReleaseComObject(list);Marshal.ReleaseComObject(ctx);Marshal.ReleaseComObject(table);}
 }
 static object New(string name,params object[] args){return Activator.CreateInstance(code.GetType("BeamNG.Cad."+name),Flags,null,args,null);}
 static object Field(object obj,string name){return obj.GetType().GetField(name,Flags).GetValue(obj);}
 static void SetField(object obj,string name,object value){obj.GetType().GetField(name,Flags).SetValue(obj,value);}
 static object Call(object obj,string name,params object[] args){return obj.GetType().GetMethod(name,Flags).Invoke(obj,args);}
 static object Prop(object obj,string name){return obj.GetType().GetProperty(name,Flags).GetValue(obj,null);}
 static IEnumerable<Control> All(Control root){foreach(Control c in root.Controls){yield return c;foreach(var nested in All(c))yield return nested;}}
 static Control Named(Control root,string name){return All(root).Single(c=>c.Name==name);}
 static TabPage JointTab(TabControl inspector,string title){return inspector.TabPages.Cast<TabPage>().Single(page=>page.Text==title);}
 static void Check(bool ok,string text){if(!ok)throw new Exception(text);passed.Add(text);Console.WriteLine("PASS "+text);}
 static void Pump(int ms){var end=DateTime.UtcNow.AddMilliseconds(ms);while(DateTime.UtcNow<end){Application.DoEvents();System.Threading.Thread.Sleep(10);}}
 static void Answer(int answer,Action action){
  using(var timer=new System.Windows.Forms.Timer {Interval=30}){
   var found=false;timer.Tick+=(s,e)=>EnumWindows((window,data)=>{uint owner;GetWindowThreadProcessId(window,out owner);var name=new System.Text.StringBuilder(80);GetClassName(window,name,80);if(owner==(uint)System.Diagnostics.Process.GetCurrentProcess().Id&&name.ToString()=="#32770"){found=true;PostMessage(window,0x111,new IntPtr(answer),IntPtr.Zero);}return true;},IntPtr.Zero);
   timer.Start();action();timer.Stop();Check(found,"owned pending-change prompt appeared");
  }
 }
 static void Show(Form form){form.StartPosition=FormStartPosition.Manual;form.Location=new Point(-20000,-20000);form.ShowInTaskbar=false;form.Show();Pump(30);}
 static bool DismissCommandDialog(Button command,string title){
  var opened=false;
  using(var timer=new System.Windows.Forms.Timer {Interval=30}){
   timer.Tick+=(s,e)=>{
    var dialog=Application.OpenForms.Cast<Form>().FirstOrDefault(f=>f.Modal&&f.Text.StartsWith(title,StringComparison.Ordinal));
    if(dialog==null)return;
    timer.Stop();opened=true;dialog.Close();
   };
   timer.Start();command.PerformClick();timer.Stop();
  }
  return opened;
 }
 // Creation exposes ComponentGroupRole.Id as a property. Saved MvpRole entries use a field.
 static string RoleId(object role){
  return (string)(role.GetType().GetProperty("Id",Flags)!=null?Prop(role,"Id"):Field(role,"Id"));
 }
 static void CheckShaftRoleChoices(IEnumerable roles,string context,string savedRole=null){
  var ids=roles.Cast<object>().Select(RoleId).ToList();
  var retained=new[]{"drive_shaft","shaft_carrier","fl_upper_wishbone","fl_wheel","brake","panel","accessory"};
  var legacyBrakes=new[]{"fl_brake","fr_brake","rl_brake","rr_brake"};
  Check(retained.All(ids.Contains)&&LegacyShaftRoles.Concat(legacyBrakes).Where(role=>role!=savedRole).All(role=>!ids.Contains(role)),
   context+" offers generic Driveshaft and Brake hardware roles without superseded corner choices");
 }
 static void CheckNewGroupDialog(Form form,string expectedRole,string chosenRole,string name){
  var opener=All(form).OfType<Button>().Single(b=>b.Text=="New component");
  string initialRole=null;
  Exception dialogError=null;
  using(var timer=new System.Windows.Forms.Timer {Interval=30}){
   timer.Tick+=(sender,args)=>{
    var dialog=Application.OpenForms.Cast<Form>().FirstOrDefault(f=>f.Text=="New CAD group");
    if(dialog==null)return;
    timer.Stop();
    try{
     var role=(ComboBox)Named(dialog,"NewGroupRole");
     CheckShaftRoleChoices(role.Items,"New CAD group");
     initialRole=RoleId(role.SelectedItem);
     var create=All(dialog).OfType<Button>().Single(b=>b.Text=="Create new group");
     if(chosenRole!=null)role.SelectedItem=role.Items.Cast<object>().Single(item=>RoleId(item)==chosenRole);
     if(name==null)dialog.Close();
     else{
      ((TextBox)Named(dialog,"NewGroupName")).Text=name;
      create.PerformClick();
     }
    }catch(Exception error){dialogError=error;dialog.Close();}
   };
   timer.Start();opener.PerformClick();timer.Stop();
  }
  if(dialogError!=null)throw dialogError;
  Check(initialRole==expectedRole,"new-group dialog starts with "+(expectedRole==""?"the unassigned role":expectedRole));
 }
 static void Capture(Control control,string name){using(var image=new Bitmap(control.Width,control.Height)){control.DrawToBitmap(image,new Rectangle(0,0,control.Width,control.Height));image.Save(Path.Combine(output,name+".png"));}}
 static double Luminance(Color color){
  Func<byte,double> channel=value=>{var s=value/255.0;return s<=.04045?s/12.92:Math.Pow((s+.055)/1.055,2.4);};
  return .2126*channel(color.R)+.7152*channel(color.G)+.0722*channel(color.B);
 }
 static void CheckStripCaptions(ToolStrip strip,IEnumerable<ToolStripItem> items,string captureName){
  var textBounds=new Dictionary<ToolStripItem,Rectangle>();
  ToolStripItemTextRenderEventHandler painted=(sender,args)=>{
   if(args.Item.GetCurrentParent()!=strip)return;
   var bounds=args.TextRectangle;bounds.Offset(args.Item.Bounds.Location);
   textBounds[args.Item]=Rectangle.Intersect(bounds,strip.ClientRectangle);
  };
  using(var image=new Bitmap(strip.Width,strip.Height)){
   strip.Renderer.RenderItemText+=painted;
   try{strip.DrawToBitmap(image,strip.ClientRectangle);}finally{strip.Renderer.RenderItemText-=painted;}
   image.Save(Path.Combine(output,captureName+".png"));
   foreach(var item in items){
    Rectangle bounds;
    if(!textBounds.TryGetValue(item,out bounds)||bounds.IsEmpty)throw new Exception("Missing rendered caption: "+item.Text);
    var colors=new Dictionary<int,int>();
    for(int y=bounds.Top;y<bounds.Bottom;y++)for(int x=bounds.Left;x<bounds.Right;x++){
     var rgb=image.GetPixel(x,y).ToArgb();int count;colors.TryGetValue(rgb,out count);colors[rgb]=count+1;
    }
    var background=Luminance(Color.FromArgb(colors.OrderByDescending(c=>c.Value).First().Key));
    int glyphPixels=colors.Where(c=>{
     var sample=Luminance(Color.FromArgb(c.Key));
     return (Math.Max(sample,background)+.05)/(Math.Min(sample,background)+.05)>=4.5;
    }).Sum(c=>c.Value);
    Check(glyphPixels>=8,captureName+" renders readable text for "+item.Text);
   }
  }
 }
 static void CheckHostedDriveline(Control workspace){
  Check((bool)Call(workspace,"Navigate","Driveline"),"native task pane opens Driveline");
  var editor=Named(workspace,"DrivelineWorkspace");
  var header=editor.Controls.OfType<ToolStrip>().Single(s=>s.Items.Cast<ToolStripItem>().Any(i=>i.Name=="DrivelineSample"));
  var footer=editor.Controls.OfType<ToolStrip>().Single(s=>s.Items.Cast<ToolStripItem>().Any(i=>i.Name=="DrivelineApply"));
  var menu=header.Items.OfType<ToolStripDropDownButton>().Single(i=>i.Text=="Graph");
  var previous=editor.MaximumSize;
  try{
   for(int width=290;width>=220;width-=10){
    editor.MaximumSize=new Size(width,0);editor.Parent.PerformLayout();editor.PerformLayout();Pump(25);
    if(menu.Placement==ToolStripItemPlacement.Overflow)break;
   }
   Check(header.Visible&&header.Width<=290&&menu.Placement==ToolStripItemPlacement.Overflow,"the hosted narrow Driveline header puts Graph in overflow");
   var apply=footer.Items["DrivelineApply"];
   var discard=footer.Items.Cast<ToolStripItem>().Single(i=>i.Text=="Discard");
   Check(!apply.Enabled&&!discard.Enabled&&apply.Placement==ToolStripItemPlacement.Main,"the saved graph exposes disabled Apply in the hosted footer");
   CheckStripCaptions(footer,new[]{apply},"driveline-hosted-footer-saved");
   header.Items["DrivelineSample"].PerformClick();Pump(50);
   Check(apply.Enabled&&discard.Enabled,"loading the sample enables the hosted Apply and Discard commands");
   CheckStripCaptions(header,header.Items.Cast<ToolStripItem>().Where(i=>i.Placement==ToolStripItemPlacement.Main),"driveline-hosted-header");
   CheckStripCaptions(footer,footer.Items.Cast<ToolStripItem>().Where(i=>i.Placement==ToolStripItemPlacement.Main),"driveline-hosted-footer");
   var footerOverflow=footer.Items.Cast<ToolStripItem>().Where(i=>i.Placement==ToolStripItemPlacement.Overflow).ToList();
   if(footerOverflow.Count>0){
    footer.OverflowButton.ShowDropDown();Pump(60);
    CheckStripCaptions(footer.OverflowButton.DropDown,footerOverflow,"driveline-hosted-footer-overflow");
    footer.OverflowButton.HideDropDown();
   }
   var headerOverflow=header.Items.Cast<ToolStripItem>().Where(i=>i.Placement==ToolStripItemPlacement.Overflow).ToList();
   header.OverflowButton.ShowDropDown();Pump(60);
   Check(menu.GetCurrentParent()==header.OverflowButton.DropDown&&header.OverflowButton.DropDown.Visible,"Graph is reachable from the hosted overflow menu");
   CheckStripCaptions(header.OverflowButton.DropDown,headerOverflow,"driveline-hosted-overflow");
   menu.ShowDropDown();Pump(60);
   var commands=menu.DropDownItems.Cast<ToolStripItem>().Where(i=>i.Available).ToList();
   Check(menu.DropDown.Visible&&commands.Select(c=>c.Text).SequenceEqual(new[]{"New empty graph","Import reviewed graph"}),"hosted Graph menu exposes graph creation and import");
   CheckStripCaptions(menu.DropDown,commands,"driveline-hosted-graph-menu");
   menu.HideDropDown();header.OverflowButton.HideDropDown();
   apply.PerformClick();Pump(60);
   Check(!apply.Enabled,"the hosted 4WD sample is saved before resizing");
   CheckHostedDrivelineFit(editor);
  }finally{
   menu.HideDropDown();header.OverflowButton.HideDropDown();
   footer.Items.Cast<ToolStripItem>().Single(i=>i.Text=="Discard").PerformClick();
   editor.MaximumSize=previous;
  }
 }
 static void CheckHostedDrivelineFit(Control editor){
  var canvas=Named(editor,"DrivelineCanvas");
  var draft=Prop(editor,"Draft");
  var engine=((IList)Prop(draft,"Devices")).Cast<object>().Single(d=>Equals(Prop(d,"Type"),"engine"));
  var engineId=Prop(engine,"Id");
  var position=Call(canvas,"PositionOf",engineId);
  var originalDock=editor.Dock;var originalBounds=editor.Bounds;var originalMaximum=editor.MaximumSize;
  try{
   editor.MaximumSize=Size.Empty;editor.Dock=DockStyle.None;
   editor.Size=new Size(260,Math.Max(originalBounds.Height,740));Pump(60);
   var narrow=(float)Field(canvas,"scale");
   editor.Width=800;Pump(60);
   Check((float)Field(canvas,"scale")>narrow,"the hosted saved graph automatically grows when its viewport widens");
   editor.Width=260;Pump(60);
   Check(Math.Abs((float)Field(canvas,"scale")-narrow)<.001&&Equals(Call(canvas,"PositionOf",engineId),position)&&
    !(bool)Prop(editor,"HasChanges"),"narrowing the hosted viewport fits the graph again and preserves its saved layout");
  }finally{
   editor.MaximumSize=originalMaximum;editor.Bounds=originalBounds;editor.Dock=originalDock;
  }
 }
 static bool FitsCaption(Button button){
  var preferred=button.GetPreferredSize(Size.Empty);
  return button.Width>=preferred.Width&&button.Height>=preferred.Height&&button.Parent.ClientRectangle.Contains(button.Bounds);
 }
 static object Catalog(){return code.GetType("BeamNG.Cad.Preparation.MvpCatalog").GetMethod("Load").Invoke(null,null);}
 static object Fresh(string document,string name){return code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("CreateFresh").Invoke(null,new object[]{document,Path.Combine(output,name+".json"),Catalog(),"authored"});}
 static object Settings(string name){return New("UI.ExporterSettings",Path.Combine(output,name+".xml"));}
 static void CheckComponentSplitAtSmallSizes(){
  var split=code.GetType("BeamNG.Cad.UI.ResponsiveLayout").GetMethod("Split");
  using(var table=new TableLayoutPanel {ColumnCount=2,RowCount=1}){
   var list=new Panel();var editor=new Panel();
   table.Controls.Add(list,0,0);table.Controls.Add(editor,1,0);
   Action<bool,int> resize=(narrow,height)=>split.Invoke(null,new object[]{table,list,editor,narrow,height});
   resize(true,-3);
   Check(table.RowStyles[0].SizeType==SizeType.Absolute&&table.RowStyles[0].Height==0,
    "Components split accepts a negative height when the host first becomes narrow");
   resize(true,120);
   Check(table.RowStyles[0].Height==120&&table.GetColumn(list)==0&&table.GetRow(list)==0&&
    table.GetColumn(editor)==0&&table.GetRow(editor)==1,"Components split grows its list in the narrow layout");
   resize(true,-3);
   Check(table.RowStyles[0].Height==0,"Components split accepts a negative height during a later narrow resize");
   resize(false,120);
   Check(table.ColumnCount==2&&table.RowCount==1&&table.GetColumn(list)==0&&table.GetRow(list)==0&&
    table.GetColumn(editor)==1&&table.GetRow(editor)==0,"Components split restores both controls to the wide layout");
  }
 }
 static object AuditRow(string groupId,string groupName,string bodyId,string state,
   bool required=false,bool surface=false,bool optional=false,string materialName=null){
  var row=New("Preparation.MaterialAuditRow");
  var rowType=row.GetType();
  rowType.GetProperty("GroupId",Flags).SetValue(row,groupId,null);
  rowType.GetProperty("GroupName",Flags).SetValue(row,groupName,null);
  rowType.GetProperty("IsRequiredForFrame",Flags).SetValue(row,required,null);
  rowType.GetProperty("IsSurface",Flags).SetValue(row,surface,null);
  rowType.GetProperty("NeedsThickness",Flags).SetValue(row,surface,null);
  rowType.GetProperty("MaterialOptional",Flags).SetValue(row,optional,null);
  if(bodyId==null)return row;
  var body=New("Preparation.BodyMaterial");
  SetField(body,"BodyId",bodyId);SetField(body,"Body",bodyId);SetField(body,"Name",materialName);
  SetField(body,"Assignment",materialName==null?null:"inherited part");
  SetField(body,"ReadState",Enum.Parse(code.GetType("BeamNG.Cad.Preparation.MaterialAuditState"),state));
  rowType.GetProperty("Material",Flags).SetValue(row,body,null);
  return row;
 }
 static void CheckMaterialsPage(){
  using(var form=new Form {ClientSize=new Size(800,540)}){
   var page=(Control)New("UI.MaterialsPage");form.Controls.Add(page);Show(form);
   var list=(ListView)Named(page,"MaterialsRows");var scope=(ComboBox)Named(page,"MaterialsScope");
   var filter=(ComboBox)Named(page,"MaterialsStatusFilter");var search=(TextBox)Named(page,"MaterialsSearch");
   var assign=(Button)Named(page,"AssignMaterialToSelectedRows");var show=(Button)Named(page,"ShowMaterialBodyInSolidWorks");
   var thickness=(Button)Named(page,"SetMaterialSheetThickness");
   var frame=AuditRow("frame","Calibrated frame","Missing tube","Missing",required:true);
   var ready=AuditRow("frame","Calibrated frame","Assigned tube","Ready",required:true,materialName:"Plain Carbon Steel");
   var weld=AuditRow("weld","Firewall","Sheet","Missing",required:true,surface:true);
   var hood=AuditRow("hood","Hood","Shell","Missing",optional:true);
   var seat=AuditRow("seat","Seat",null,"Unavailable");
   var fixtures=new[]{frame,ready,weld,hood,seat};var rows=Array.CreateInstance(frame.GetType(),fixtures.Length);
   for(var i=0;i<fixtures.Length;i++)rows.SetValue(fixtures[i],i);
   var document=Path.Combine(output,"materials-layout.SLDASM");
   File.WriteAllText(document,"Offline workspace fixture");
   var project=Fresh(document,"materials-layout");
   var firewall=New("Preparation.ComponentDefinition");
   SetField(firewall,"Id","weld");SetField(firewall,"Name","Firewall");SetField(firewall,"Thickness",.002);
   var visual=New("Preparation.ComponentDefinition");
   SetField(visual,"Id","hood");SetField(visual,"Name","Hood");
   ((IList)Field(project,"Components")).Add(firewall);
   ((IList)Field(project,"Components")).Add(visual);
   Call(page,"SetPhysicalProject",project);
   Call(page,"ShowRows",rows);
   int materialActions=0;
   foreach(var name in new[]{"SelectRequested","ApplyRequested","ApplyCurrentSelectionRequested","CoiloverMassRequested"}){
    var action=page.GetType().GetEvent(name);
    var parameters=action.EventHandlerType.GetMethod("Invoke").GetParameters()
     .Select(p=>System.Linq.Expressions.Expression.Parameter(p.ParameterType,p.Name)).ToArray();
    var call=System.Linq.Expressions.Expression.Invoke(System.Linq.Expressions.Expression.Constant((Action)(()=>materialActions++)));
    action.AddEventHandler(page,System.Linq.Expressions.Expression.Lambda(action.EventHandlerType,call,parameters).Compile());
   }
   Check(list.Items.Count==2&&((Label)Named(page,"MaterialsSummary")).Text.Contains("1 need thickness"),
    "Materials defaults to frame and weld inputs that need attention");
   ((Button)Named(page,"SelectMissingMaterials")).PerformClick();
   Check(materialActions==0,"selecting missing rows does not select CAD or request a material assignment");
   var details=(TextBox)Named(page,"MaterialsDetails");
   Check(list.SelectedItems.Count==2&&list.SelectedItems.Cast<ListViewItem>().Any(item=>item.Tag==frame)&&
    list.SelectedItems.Cast<ListViewItem>().Any(item=>item.Tag==weld)&&assign.Enabled,
    "Materials bulk selection finds both missing solids and sheets");
   Check(details.Text.Contains("owning part configuration")&&details.Text.Contains("Enter thickness")&&!thickness.Enabled,
    "mixed rows explain sheet assignment scope and the thickness still needed");
   list.Items.Cast<ListViewItem>().Single(item=>item.Tag==frame).Selected=false;
   Check(assign.Enabled&&show.Enabled&&thickness.Enabled&&details.Text.Contains("Other bodies in that configuration"),
    "a welded sheet supports part material assignment and thickness editing separately");
   scope.SelectedIndex=1;Check(list.Items.Count==3,"Materials all-group issue filter includes unavailable CAD and skips optional material");
   filter.SelectedIndex=1;search.Text="Carbon Steel";
   Check(list.Items.Count==1&&list.Items[0].Tag==ready&&list.Items[0].SubItems[4].Text=="Part",
    "Materials search finds an assigned solid and shows part inheritance");
   Call(page,"FocusScope","hood");
   Check(list.Items.Count==1&&list.Items[0].SubItems[2].Text=="Optional","Materials group focus shows the optional visual group");
   Call(page,"FocusScope",new object[]{null});Call(page,"FocusIssues");
   ((Button)Named(page,"SelectMissingMaterials")).PerformClick();
   Call(page,"SetStale","Refresh after CAD changes.");
   Check(list.Items.Count==2&&!assign.Enabled&&!show.Enabled,"Materials preserves stale rows with body actions disabled");
   form.ClientSize=new Size(390,450);Pump(50);
   Check(list.Columns[2].Width>=84&&list.Columns[3].Width>=65&&list.Columns.Cast<ColumnHeader>().Sum(c=>c.Width)<=list.ClientSize.Width
    && new[]{assign,show,thickness}.All(FitsCaption),"Materials keeps status, material and action captions in view at narrow width");
   Call(page,"ShowRows",rows);
   foreach(ListViewItem item in list.Items)item.Selected=item.Tag==weld;
   var tabs=(TabControl)Named(page,"MaterialTabs");
   var groups=(ComboBox)Named(page,"PhysicalPropertiesGroup");
   thickness.PerformClick();Pump(30);
   var mm=(NumericUpDown)Named(page,"SurfaceThickness");
   var apply=(Button)Named(page,"ApplyPhysicalProperties");
   var discard=(Button)Named(page,"DiscardPhysicalProperties");
   Check(tabs.SelectedTab.Text=="Physical properties"&&groups.SelectedItem==firewall&&mm.ContainsFocus&&mm.Value==2,
    "the sheet shortcut selects the right group and focuses its saved thickness");
   Check(new[]{apply,discard,(Button)Named(page,"AcceptExcludedVisualMass")}.All(FitsCaption),
    "physical properties actions fit the narrow Materials pane");
   mm.Value=4;
   Check(apply.Enabled&&discard.Enabled,"thickness changes create a physical properties draft");
   Answer(2,()=>groups.SelectedItem=visual);
   Check(groups.SelectedItem==firewall&&mm.Value==4,"cancelling a group switch preserves the pending thickness");
   Answer(2,()=>Check(!(bool)Call(page,"ResolvePropertiesDraft"),"cancelling keeps the physical properties draft open"));
   discard.PerformClick();
   Check(mm.Value==2&&!apply.Enabled&&!discard.Enabled,"Discard restores the saved millimetres");
   groups.SelectedItem=visual;
   Check(groups.SelectedItem==visual&&mm.Value==0,"another group loads its own settings");
  }
 }
 // Exercise the actual editor, prompt, picker and saved project. Substitute only
 // the workspace callback that normally requires a live CAD document.
 static void CheckThicknessDrafts(){
  foreach(var bulk in new[]{false,true})foreach(var answer in new[]{6,7,2}){
   var key="material-draft-"+(bulk?"bulk":"single")+"-"+answer;
   var document=Path.Combine(output,key+".SLDASM");
   File.WriteAllText(document,"Offline sheet fixture");
   var project=Fresh(document,key);
   var groups=(IList)Field(project,"Components");
   foreach(var id in new[]{"draft","first","second"}){
    var part=New("Preparation.ComponentDefinition");
    SetField(part,"Id",id);SetField(part,"Name",id);SetField(part,"Thickness",.002);
    groups.Add(part);
   }
   Call(project,"Save");
   var path=(string)Prop(project,"FilePath");var before=File.ReadAllBytes(path);
   var initial=groups.Cast<object>().ToDictionary(g=>(string)Field(g,"Id"),g=>(double)Field(g,"Thickness"));
   using(var form=new Form {ClientSize=new Size(800,540)}){
    var page=(Control)New("UI.MaterialsPage");form.Controls.Add(page);Show(form);
    Call(page,"SetPhysicalProject",project);
    var first=AuditRow("first","first","one","Missing",required:true,surface:true);
    var rows=Array.CreateInstance(first.GetType(),2);
    rows.SetValue(first,0);rows.SetValue(AuditRow("second","second","two","Missing",required:true,surface:true),1);
    Call(page,"ShowRows",rows);
    var list=(ListView)Named(page,"MaterialsRows");
    foreach(ListViewItem item in list.Items)item.Selected=bulk||item.Tag==first;
    var prior=groups.Cast<object>().Single(g=>(string)Field(g,"Id")=="draft");
    Call(page,"LoadPhysicalGroup",prior);
    var mm=(NumericUpDown)Named(page,"SurfaceThickness");mm.Value=4;
    var writes=0;
    Func<object,string,bool> save=(editor,id)=>{
     if(id!="draft")throw new Exception("Wrong draft owner");
     editor.GetType().GetMethod("WriteTo",BindingFlags.Instance|BindingFlags.Public).Invoke(editor,new[]{prior});
     Call(project,"Save");writes++;
     Call(page,"PhysicalPropertiesSaved",project,true);
     Call(page,"SetStale","Refresh the material audit.");
     return true;
    };
    var callback=page.GetType().GetProperty("ApplyPropertiesRequested");
    var args=callback.PropertyType.GetMethod("Invoke").GetParameters().Select(p=>
     System.Linq.Expressions.Expression.Parameter(p.ParameterType,p.Name)).ToArray();
    var invoke=System.Linq.Expressions.Expression.Invoke(System.Linq.Expressions.Expression.Constant(save),args);
    callback.SetValue(page,System.Linq.Expressions.Expression.Lambda(callback.PropertyType,invoke,args).Compile(),null);
    var command=(Button)Named(page,"SetMaterialSheetThickness");
    Check(command.Enabled&&list.SelectedItems.Count==(bulk?2:1),key+" has the intended sheet selection");
    bool opened=false;
    Answer(answer,()=>opened=DismissCommandDialog(command,"Set sheet thickness"));
    var after=File.ReadAllBytes(path);
    var reopened=project.GetType().GetMethod("Load").Invoke(null,new object[]{path});
    var saved=((IList)Field(reopened,"Components")).Cast<object>().ToArray();
    if(answer==6)initial["draft"]=.004;
    Check(writes==(answer==6?1:0)&&before.SequenceEqual(after)==(answer!=6)&&saved.Length==initial.Count&&saved.All(part=>
     (double)Field(part,"Thickness")==initial[(string)Field(part,"Id")]),
     key+" saves only an explicitly applied earlier draft");
    var owner=(string)Field(Field(page,"physicalOwner"),"Id");
    Check(opened==(bulk&&answer!=2)&&owner==(!bulk&&answer!=2?"first":"draft")&&
     mm.Value==(answer==2||bulk&&answer==6?4:2),key+" distinguishes focus, cancelled bulk dialog and retained draft");
   }
  }
 }
 static void CheckMaterialPickerScope(){
  var choice=New("Preparation.NativeMaterialChoice");
  SetField(choice,"Name","Plain Carbon Steel");SetField(choice,"Database",Path.Combine(output,"materials.sldmat"));
  var choices=Array.CreateInstance(choice.GetType(),1);choices.SetValue(choice,0);
  var scope=new[]{"A selected sheet still needs thickness.","Part material: Firewall.SLDPRT / Default","Body material: Frame.SLDPRT / Default / Tube"};
  using(var picker=(Form)New("UI.MaterialPicker",choices,new string[0],2,scope)){
   Show(picker);picker.Size=picker.MinimumSize;Pump(30);
   var preview=(TextBox)Named(picker,"MaterialPickerTargetScope");
   var apply=(Button)Named(picker,"MaterialPickerApply");
   Check(preview.Visible&&preview.ReadOnly&&preview.ScrollBars==ScrollBars.Vertical&&preview.Lines.SequenceEqual(scope),
    "mixed material picker shows the complete assignment scope and thickness notice");
   Check(apply.Enabled&&FitsCaption(apply),"material picker accepts a selected material and keeps Apply visible beside the scope preview");
   Call(Named(picker,"MaterialPickerChoices"),"OnDoubleClick",EventArgs.Empty);
   Check(Prop(picker,"Choice")==null,"double-clicking a material keeps the scoped picker open for Apply");
   apply.PerformClick();
   Check(Prop(picker,"Choice")==choice,"Apply confirms the scoped material choice");
  }
 }
 public static void Init(string dll,string folder){code=Assembly.LoadFrom(dll);output=folder;Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);Application.ThreadException+=(sender,args)=>{uiErrors.Add(args.Exception.ToString());Console.WriteLine("UI EXCEPTION: "+args.Exception);};Application.EnableVisualStyles();Control.CheckForIllegalCrossThreadCalls=true;InitDiagnostics();}
 static void InitDiagnostics(){
  diagnosticRoot=Path.Combine(output,"diagnostic-store");
  var sessionType=code.GetType("BeamNG.Cad.Diagnostics.DiagnosticSession",true);
  diagnosticSession=sessionType.GetMethod("Start").Invoke(null,new object[]{diagnosticRoot,null});
  Check((bool)Prop(diagnosticSession,"IsEnabled"),"managed diagnostic fixture owns an isolated session");
  var kind=Enum.Parse(code.GetType("BeamNG.Cad.Diagnostics.DiagnosticOperationKind"),"CompanionCreation");
  var source=Enum.Parse(code.GetType("BeamNG.Cad.Diagnostics.DiagnosticSource"),"NativeCaller");
  using(var operation=(IDisposable)Call(diagnosticSession,"BeginOperation",kind,source)){
   Call(operation,"Fail",new InvalidOperationException("private-diagnostic-canary: "+diagnosticRoot));
  }
  File.WriteAllText(Path.Combine(diagnosticRoot,"unrelated-private.log"),"private-diagnostic-canary");
  diagnosticFactory=code.GetType("BeamNG.Cad.UI.DiagnosticActions",true).GetField("CreateOverride",BindingFlags.Static|BindingFlags.NonPublic);
  previousDiagnosticFactory=diagnosticFactory.GetValue(null);
  diagnosticFactory.SetValue(null,new Func<Control>(CreateFixtureDiagnostics));
 }
 static Control CreateFixtureDiagnostics(){
  var type=code.GetType("BeamNG.Cad.UI.DiagnosticActions",true);
  var create=type.GetMethods(BindingFlags.Static|BindingFlags.NonPublic).Single(m=>m.Name=="Create"&&m.GetParameters().Length==5);
  var resultType=code.GetType("BeamNG.Cad.Diagnostics.DiagnosticExportResult",true);
  var exporter=Delegate.CreateDelegate(typeof(Func<,,>).MakeGenericType(typeof(string),typeof(string),resultType),
   typeof(ProjectWorkspaceTest).GetMethod("ExportFixtureDiagnostics",BindingFlags.Static|BindingFlags.NonPublic).MakeGenericMethod(resultType));
  return (Control)create.Invoke(null,new object[]{diagnosticRoot,
   new Func<bool>(()=>(bool)Prop(diagnosticSession,"IsEnabled")),
   new Action<string>(path=>{if(diagnosticOpenThrows)throw new IOException("private-diagnostic-canary");diagnosticOpened=path;}),
   new Func<IWin32Window,string>(owner=>{if(diagnosticDialogThrows)throw new IOException("private-diagnostic-canary");System.Threading.SynchronizationContext.SetSynchronizationContext(null);return diagnosticDestination;}),exporter});
 }
 static T ExportFixtureDiagnostics<T>(string root,string destination){
  System.Threading.Interlocked.Increment(ref diagnosticExports);diagnosticEntered.Set();
  if(!diagnosticRelease.Wait(TimeSpan.FromSeconds(15)))throw new TimeoutException("Diagnostic fixture did not release its export");
  if(diagnosticExportThrows)throw new IOException("private-diagnostic-canary");
  return (T)code.GetType("BeamNG.Cad.Diagnostics.DiagnosticStore",true).GetMethod("Export").Invoke(null,new object[]{root,destination});
 }
 static void WaitFor(Func<bool> ready,string message){
  var until=DateTime.UtcNow.AddSeconds(10);
  while(!ready()&&DateTime.UtcNow<until)Pump(10);
  Check(ready(),message);
 }
 static string DiagnosticLogDigest(){
  return string.Join("\n",Directory.GetFiles(diagnosticRoot,"*.jsonl",SearchOption.AllDirectories).OrderBy(path=>path).Select(path=>{
   using(var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))
   using(var sha=System.Security.Cryptography.SHA256.Create())return path+":"+Convert.ToBase64String(sha.ComputeHash(stream));
  }));
 }
 static void ClickWithoutUiContext(Button button){
  var previous=System.Threading.SynchronizationContext.Current;
  System.Threading.SynchronizationContext.SetSynchronizationContext(null);
  try{button.PerformClick();}finally{System.Threading.SynchronizationContext.SetSynchronizationContext(previous);}
 }
 static void CheckDiagnostics(Control panel){
  var refresh=(Button)Named(panel,"RefreshDiagnostics");var export=(Button)Named(panel,"ExportDiagnostics");
  var open=(Button)Named(panel,"OpenLogsFolder");var status=(Label)Named(panel,"DiagnosticsStatus");
  var ownerThread=System.Threading.Thread.CurrentThread.ManagedThreadId;var wrongThread=false;var updates=0;
  Action observe=()=>{if(System.Threading.Thread.CurrentThread.ManagedThreadId!=ownerThread)wrongThread=true;updates++;};
  status.TextChanged+=(sender,args)=>observe();export.EnabledChanged+=(sender,args)=>observe();refresh.EnabledChanged+=(sender,args)=>observe();
  WaitFor(()=>refresh.Enabled&&status.Text.StartsWith("Local diagnostics are available."),"initial diagnostic status settles before user actions");
  ClickWithoutUiContext(refresh);
  WaitFor(()=>refresh.Enabled&&status.Text.StartsWith("Local diagnostics are available."),"compiled Settings refreshes its owned diagnostic status");
  open.PerformClick();Check(diagnosticOpened==diagnosticRoot,"Open Logs Folder passes only the owned directory to its shell boundary");
  diagnosticOpenThrows=true;open.PerformClick();diagnosticOpenThrows=false;
  Check(status.Text=="The diagnostic folder could not be opened.","folder-opening failure is contained by the compiled control");
  var before=diagnosticExports;var previous=status.Text;diagnosticDestination=null;
  ClickWithoutUiContext(export);
  Check(export.Enabled&&diagnosticExports==before&&status.Text==previous&&!Directory.GetFiles(output,"diagnostics-*.zip").Any(),
   "cancelled diagnostic selection starts no export and preserves status");
  diagnosticDialogThrows=true;ClickWithoutUiContext(export);diagnosticDialogThrows=false;
  Check(export.Enabled&&diagnosticExports==before&&status.Text=="Diagnostics could not be exported.",
   "diagnostic destination-dialog failure leaves the control available without leaking exception text");
  diagnosticDestination=Path.Combine(output,"diagnostics-success.zip");
  var logDigest=DiagnosticLogDigest();diagnosticEntered.Reset();diagnosticRelease.Reset();
  try{
   ClickWithoutUiContext(export);
   WaitFor(()=>diagnosticEntered.IsSet,"compiled export click reaches its background worker");
   Check(!export.Enabled&&!File.Exists(diagnosticDestination),"Export Diagnostics stays disabled while its worker is pending");
   diagnosticRelease.Set();
   WaitFor(()=>export.Enabled&&status.Text.StartsWith("Exported "),"completed compiled export restores its control and reports counts");
  }finally{diagnosticRelease.Set();}
  Check(File.Exists(diagnosticDestination)&&DiagnosticLogDigest()==logDigest,"successful diagnostic export preserves its source records");
  using(var stream=File.OpenRead(diagnosticDestination))
  using(var archive=new System.IO.Compression.ZipArchive(stream,System.IO.Compression.ZipArchiveMode.Read)){
   Check(archive.Entries.Any(e=>e.FullName=="summary.json")&&archive.Entries.Any(e=>e.FullName.EndsWith("/events.jsonl")),
    "compiled UI export contains the sanitized manifest and session records");
   foreach(var entry in archive.Entries){
    using(var reader=new StreamReader(entry.Open())){
     var text=reader.ReadToEnd();
     Check(!text.Contains("private-diagnostic-canary")&&!text.Contains(diagnosticRoot)&&
      (entry.FullName=="summary.json"||entry.FullName.StartsWith("sessions/")),"compiled UI export excludes private text and unrelated files");
    }
   }
  }
  var published=File.ReadAllBytes(diagnosticDestination);var publishedPath=diagnosticDestination;
  before=diagnosticExports;diagnosticDestination=Path.Combine(diagnosticRoot,"refused.zip");
  ClickWithoutUiContext(export);
  WaitFor(()=>diagnosticExports==before+1&&export.Enabled&&status.Text=="Diagnostics could not be exported. Choose a writable location outside the logs folder.",
   "unsafe diagnostic destination is refused and the control becomes available again");
  Check(!File.Exists(diagnosticDestination)&&DiagnosticLogDigest()==logDigest&&File.ReadAllBytes(publishedPath).SequenceEqual(published),
   "refused diagnostic export preserves source records and the previous archive");
  before=diagnosticExports;diagnosticDestination=publishedPath;diagnosticExportThrows=true;
  try{
   ClickWithoutUiContext(export);
   WaitFor(()=>diagnosticExports==before+1&&export.Enabled&&status.Text=="Diagnostics could not be exported.",
    "background diagnostic failure restores the compiled control and sanitized status");
  }finally{diagnosticExportThrows=false;}
  Check(File.ReadAllBytes(publishedPath).SequenceEqual(published),"background diagnostic failure preserves an existing archive");
  ((IDisposable)diagnosticSession).Dispose();ClickWithoutUiContext(refresh);
  WaitFor(()=>refresh.Enabled&&status.Text.StartsWith("Local diagnostics are unavailable; authoring can continue."),
   "compiled Settings reports an unavailable session without disabling authoring");
  Check(open.Enabled&&export.Enabled&&refresh.Enabled,"diagnostic status failure keeps the Settings actions usable");
  diagnosticSession=code.GetType("BeamNG.Cad.Diagnostics.DiagnosticSession",true).GetMethod("Start").Invoke(null,new object[]{diagnosticRoot,null});
  Check(!wrongThread&&updates>=6,"diagnostic status and enabled-state callbacks return to the owning STA without an ambient context");
  CheckDefaultDiagnosticSessionUnused();
 }
 public static void CheckDefaultDiagnosticSessionUnused(){
  Check(code.GetType("BeamNG.Cad.Diagnostics.DiagnosticLog",true).GetField("session",BindingFlags.Static|BindingFlags.NonPublic).GetValue(null)==null,
   "managed Settings fixture never starts the normal user diagnostic store");
 }
 static void FinishDiagnostics(){
  diagnosticRelease.Set();
  if(diagnosticFactory!=null)diagnosticFactory.SetValue(null,previousDiagnosticFactory);
  if(diagnosticSession!=null)((IDisposable)diagnosticSession).Dispose();
  diagnosticRelease.Dispose();diagnosticEntered.Dispose();
 }
 static void CheckArchiveEvidenceReader(){
  var read=code.GetType("BeamNG.Cad.UI.ComponentWorkflow").GetMethod("ReadArchiveSpawn",BindingFlags.Static|BindingFlags.NonPublic);
  var serializer=new System.Web.Script.Serialization.JavaScriptSerializer();
  var store=Path.Combine(output,"archive-evidence");var job=Path.Combine(store,"spawn-test");
  Directory.CreateDirectory(job);var file=Path.Combine(job,"archive-spawn.json");
  var archive=new string('a',64);var manifest=new string('b',64);
  Func<byte[],string> hash=bytes=>{using(var sha=System.Security.Cryptography.SHA256.Create()){
   return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-","").ToLowerInvariant();
  }};
  File.WriteAllText(file,serializer.Serialize(new {archive_sha256=archive,manifest_sha256=manifest,status="passed"}));
  var latest=Path.Combine(store,"latest-"+hash(System.Text.Encoding.ASCII.GetBytes(archive+manifest))+".json");
  File.WriteAllText(latest,serializer.Serialize(new {path="spawn-test/archive-spawn.json",sha256=hash(File.ReadAllBytes(file))}));
  Func<string,string> status=pin=>(string)read.Invoke(null,new object[]{store,archive,pin});
  Check(status(manifest)=="passed"&&status(new string('c',64))==null,"Verify opens the matching relocated archive-spawn receipt");
  File.AppendAllText(file," ");
  Check(status(manifest)=="Evidence unavailable","Verify rejects modified archive evidence");
  var attachmentFile=Path.Combine(store,"spawn-test","attachment-check.json");
  File.WriteAllText(attachmentFile,serializer.Serialize(new {zipSha256=archive,manifestSha256=manifest,protocolQualification="mounting_verified"}));
  var attachmentPointer=Path.Combine(store,"latest-attachments-"+hash(System.Text.Encoding.ASCII.GetBytes(archive+manifest))+".json");
  File.WriteAllText(attachmentPointer,serializer.Serialize(new {path="spawn-test/attachment-check.json",sha256=hash(File.ReadAllBytes(attachmentFile))}));
  var readAttachment=code.GetType("BeamNG.Cad.UI.ComponentWorkflow").GetMethod("ReadPackageCheck",BindingFlags.Static|BindingFlags.NonPublic);
  Func<string,string> mounting=pin=>(string)readAttachment.Invoke(null,new object[]{store,archive,pin,"latest-attachments-","zipSha256","manifestSha256","protocolQualification"});
  Check(mounting(manifest)=="mounting_verified"&&mounting(new string('c',64))==null,"Verify displays the matching relocated attachment result");
  File.AppendAllText(attachmentFile," ");
  Check(mounting(manifest)=="Evidence unavailable","Verify rejects modified attachment evidence");
  var suiteFile=Path.Combine(store,"spawn-test","scenario-suite.json");
  var suiteIndex=Path.Combine(store,"latest-scenarios-"+hash(System.Text.Encoding.ASCII.GetBytes(archive+manifest))+".json");
  Func<string,string> suite=pin=>(string)readAttachment.Invoke(null,new object[]{store,archive,pin,"latest-scenarios-","zipSha256","manifestSha256","suiteVerdict"});
  Action<string> publish=pin=>{
   File.WriteAllText(suiteFile,serializer.Serialize(new {zipSha256=archive,manifestSha256=pin,suiteVerdict="failed"}));
   File.WriteAllText(suiteIndex,serializer.Serialize(new {path="spawn-test/scenario-suite.json",sha256=hash(File.ReadAllBytes(suiteFile))}));
  };
  publish(manifest);
  Check(suite(manifest)=="failed","Verify reopens the scored failure for the selected package");
  publish(new string('e',64));
  Check(suite(manifest)=="Evidence unavailable","Verify rejects a correctly hashed result for a different manifest");
 }
 static void CheckFreshProjectApi(string document,object seed){
  var api=code.GetType("BeamNG.Cad.Preparation.FreshProjectCreation");
  var catalog=Catalog();
  var sets=((IEnumerable)Prop(catalog,"SuspensionSets")).Cast<object>().ToArray();
  var choices=sets.ToDictionary(s=>(string)Prop(s,"Id"),s=>
   (string)Prop(((IEnumerable)Prop(s,"Options")).Cast<object>().Last(),"Id"));
  var seedPath=(string)Prop(seed,"FilePath");var seedBytes=File.ReadAllBytes(seedPath);
  var review=api.GetMethod("Review").Invoke(null,new object[]{document,seedPath});
  var destination=Path.Combine(output,"fresh-api-layout.json");
  var receipt=Call(review,"Create",destination,"layout",System.Threading.CancellationToken.None,choices);
  var created=code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{destination});
  var reported=(IDictionary<string,string>)Prop(receipt,"TemplateChoices");
  var saved=((IEnumerable)Field(created,"MvpTemplates")).Cast<object>()
   .ToDictionary(c=>(string)Field(c,"Category"),c=>(string)Field(c,"Template"));
  Check(reported.Count==choices.Count&&saved.Count==choices.Count&&choices.All(c=>
   reported.ContainsKey(c.Key)&&reported[c.Key]==c.Value&&saved.ContainsKey(c.Key)&&saved[c.Key]==c.Value),
   "fresh-project API persists and reports only the selected suspension layouts");
  Check((string)Prop(receipt,"AuthoringMode")=="authored"&&
   (string)Field(Field(created,"JointWorkspace"),"Mode")=="authored"&&
   (int)Prop(Field(created,"Driveline"),"Version")==3&&
   (string)Field(Field(Field(created,"JointWorkspace"),"RackMotion"),"AxisSource")=="unconfigured",
   "fresh layout uses the public native graph and unconfigured rack defaults");
  var retired=((IEnumerable)Prop(catalog,"TemplateSets")).Cast<object>().First(s=>!choices.ContainsKey((string)Prop(s,"Id")));
  var bad=new Dictionary<string,string>(choices);
  bad[(string)Prop(retired,"Id")]=(string)Prop(((IEnumerable)Prop(retired,"Options")).Cast<object>().First(),"Id");
  var rejected=Path.Combine(output,"fresh-api-rejected.json");string failure=null;
  try{Call(review,"Create",rejected,"layout",System.Threading.CancellationToken.None,bad);}
  catch(TargetInvocationException error){failure=error.InnerException.Message;}
  Check(failure!=null&&failure.StartsWith("invalid_layout:")&&!File.Exists(rejected)&&
   !File.Exists(rejected+".profile.json")&&File.ReadAllBytes(seedPath).SequenceEqual(seedBytes),
   "fresh-project API rejects retired drivetrain presets without changing the seed or publishing a pair");
  var group=((IList)Field(created,"Components"))[0];SetField(group,"Name","saved after publication");Call(created,"Save");
  var reopened=code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{destination});
  Check((string)Field(((IList)Field(reopened,"Components"))[0],"Name")=="saved after publication",
   "fresh pair remains editable after atomic publication from staging");
 }
 static void CheckMountEditPersistence(string document){
  var project=Fresh(document,"mount-edit-project");
  var owners=((IList)Field(project,"Components")).Cast<object>().ToArray();
  var mounts=(IList)Field(project,"Anchors");var links=(IList)Field(project,"Connections");
  var previous=PreviewAnchor(owners[0],"Original mount",new[]{.1,.2,.3},"resolved");
  var other=PreviewAnchor(owners[1],"Other mount",new[]{.4,.5,.6},"resolved");
  mounts.Add(previous);mounts.Add(other);
  var unedited=PreviewConnection("Unedited connection",previous,other);
  var edited=PreviewConnection("Already edited connection",other,previous);SetField(edited,"UserEdited",true);
  var unrelated=PreviewConnection("Unrelated connection",other,other);
  links.Add(unedited);links.Add(edited);links.Add(unrelated);Call(project,"Save");
  var path=(string)Prop(project,"FilePath");var saved=File.ReadAllBytes(path);
  // Exercise the production persistence method without constructing a CAD-bound window.
  var type=code.GetType("BeamNG.Cad.UI.ComponentWorkflow");
  var workflow=System.Runtime.Serialization.FormatterServices.GetUninitializedObject(type);
  GC.SuppressFinalize(workflow);SetField(workflow,"project",project);
  var changed=0;type.GetEvent("ProjectChanged",Flags).GetAddMethod(true).Invoke(workflow,new object[]{(Action)(()=>changed++)});
  var replacement=Call(previous,"CopyForResolution");
  SetField(replacement,"Name","Edited mount");SetField(replacement,"Offset",new[]{.01,.02,.03});
  SetField(replacement,"Position",new[]{.11,.22,.33});
  bool refused=false;
  using(File.Open(path,FileMode.Open,FileAccess.Read,FileShare.None)){
   try{Call(workflow,"PersistMountEdit",previous,replacement,true);}
   catch(TargetInvocationException error){refused=error.GetBaseException() is IOException;}
  }
  Check(refused&&ReferenceEquals(mounts[0],previous)&&!(bool)Field(unedited,"UserEdited")&&
   (bool)Field(edited,"UserEdited")&&!(bool)Field(unrelated,"UserEdited")&&changed==0&&
   File.ReadAllBytes(path).SequenceEqual(saved),
   "failed mount edit save restores the original anchor, every connection flag and saved bytes without a change event");
  Call(workflow,"PersistMountEdit",previous,replacement,true);
  var reopened=ReadAttachmentProject(project,path);
  var accepted=((IList)Field(reopened,"Anchors"))[0];
  Check(ReferenceEquals(mounts[0],replacement)&&(string)Field(accepted,"Name")=="Edited mount"&&
   ((double[])Field(accepted,"Offset")).SequenceEqual(new[]{.01,.02,.03})&&
   (bool)Field(unedited,"UserEdited")&&(bool)Field(edited,"UserEdited")&&
   !(bool)Field(unrelated,"UserEdited")&&changed==1,
   "retry saves the reviewed mount replacement and marks only its connections once");
  SetField(unedited,"UserEdited",false);Call(project,"Save");
  var repair=Call(replacement,"CopyForResolution");SetField(repair,"Name","Repaired mount");
  Call(workflow,"PersistMountEdit",replacement,repair,false);
  Check(ReferenceEquals(mounts[0],repair)&&!(bool)Field(unedited,"UserEdited")&&
   (bool)Field(edited,"UserEdited")&&!(bool)Field(unrelated,"UserEdited")&&changed==2,
   "mount reference repair preserves connection edit flags");
  var writer=ReadAttachmentProject(project,path);
  SetField(((IList)Field(writer,"Anchors"))[0],"Name","Concurrent mount edit");Call(writer,"Save");
  var concurrent=File.ReadAllBytes(path);var stale=Call(repair,"CopyForResolution");
  SetField(stale,"Name","Stale proposed edit");refused=false;
  try{Call(workflow,"PersistMountEdit",repair,stale,true);}
  catch(TargetInvocationException error){refused=error.GetBaseException().Message.StartsWith("stale_project:");}
  Check(refused&&ReferenceEquals(mounts[0],repair)&&!(bool)Field(unedited,"UserEdited")&&
   (bool)Field(edited,"UserEdited")&&changed==2&&File.ReadAllBytes(path).SequenceEqual(concurrent),
   "stale mount editor refusal keeps the pending original and the newer saved revision");
 }
 static void CheckSettingsPathMerge(bool editGame){
  var name=editGame?"edit-game":"edit-mods";
  var game=Directory.CreateDirectory(Path.Combine(output,name,"game")).FullName;
  var otherGame=Directory.CreateDirectory(game+"-other").FullName;
  var inside=Directory.CreateDirectory(Path.Combine(game,"mods")).FullName;
  var outside=Directory.CreateDirectory(Path.Combine(game+"-profile","mods")).FullName;
  foreach(var path in new[]{game,otherGame})File.WriteAllText(Path.Combine(path,"BeamNG.drive.exe"),"inert fixture");
  var settings=Settings(name);var file=Path.Combine(output,name+".xml");
  var type=settings.GetType();
  type.GetProperty("GameDirectory").SetValue(settings,otherGame,null);
  type.GetProperty("ModsDirectory").SetValue(settings,outside,null);
  Call(settings,"Save");
  using(var form=new Form {Width=650,Height=700}){
   var panel=(Control)New("UI.SettingsPanel",settings);form.Controls.Add(panel);Show(form);
   var draft=Named(panel,editGame?"GameDirectory":"ModsDirectory");
   draft.Text=editGame?game:inside;
   var other=Call(settings,"Reload");
   type.GetProperty(editGame?"ModsDirectory":"GameDirectory").SetValue(other,editGame?inside:game,null);
   Call(other,"Save");
   var saved=File.ReadAllBytes(file);var backup=File.ReadAllBytes(file+".bak");
   ((Button)Named(panel,"SaveSettings")).PerformClick();
   Check(Named(panel,"SettingsStatus").Text.Contains("outside the game installation")&&draft.Text==(editGame?game:inside)&&
    saved.SequenceEqual(File.ReadAllBytes(file))&&backup.SequenceEqual(File.ReadAllBytes(file+".bak"))&&!File.Exists(file+".tmp"),
    name+" refuses a merged mods path inside the installation without changing saved settings or losing the draft");
   ((Button)Named(panel,"DiscardSettings")).PerformClick();
   Check(draft.Text==(editGame?otherGame:outside)&&saved.SequenceEqual(File.ReadAllBytes(file)),
    name+" discards the draft without reverting the other window's saved edit");
   type.GetProperty(draft.Name).SetValue(settings,editGame?game:inside,null);
   var refused=false;
   try{Call(settings,"Save");}catch(TargetInvocationException error){
    refused=error.InnerException is ArgumentException&&error.InnerException.Message.Contains("outside the game installation");
   }
   Check(refused&&saved.SequenceEqual(File.ReadAllBytes(file))&&backup.SequenceEqual(File.ReadAllBytes(file+".bak"))&&
    (string)Prop(settings,"GameDirectory")==(editGame?game:otherGame)&&(string)Prop(settings,"ModsDirectory")==(editGame?outside:inside),
    name+" guards a stale settings instance at the final merge");
   var corrected=Call(settings,"Reload");
   type.GetProperty("GameDirectory").SetValue(corrected,game,null);
   type.GetProperty("ModsDirectory").SetValue(corrected,outside,null);
   Call(corrected,"Save");
   var reopened=Call(corrected,"Reload");
   Check((string)Prop(reopened,"GameDirectory")==game&&(string)Prop(reopened,"ModsDirectory")==outside,
    name+" saves corrected sibling folders with a common prefix");
  }
 }
 static void CheckDetectedModsPath(){
  var local=Directory.CreateDirectory(Path.Combine(output,"detected")).FullName;
  var file=Path.Combine(Directory.CreateDirectory(Path.Combine(local,"beamng.cad")).FullName,"settings.xml");
  var game=Directory.CreateDirectory(Path.Combine(local,"BeamNG","BeamNG.drive")).FullName;
  File.WriteAllText(Path.Combine(game,"BeamNG.drive.exe"),"inert fixture");
  var mods=Directory.CreateDirectory(Path.Combine(game,"current","mods")).FullName;
  File.WriteAllText(file,"<BeamNGCadSettings version=\"2\"><ModsDirectory /></BeamNGCadSettings>");
  var saved=File.ReadAllBytes(file);
  var settings=Activator.CreateInstance(code.GetType("BeamNG.Cad.UI.ExporterSettings"),Flags,null,new object[]{null,local},null);
  using(var form=new Form {Width=650,Height=700}){
   var panel=(Control)New("UI.SettingsPanel",settings);form.Controls.Add(panel);Show(form);
   Check(Named(panel,"ModsDirectory").Text==mods,"empty persisted mods path detects the isolated default");
   Named(panel,"GameDirectory").Text=game;
   ((Button)Named(panel,"SaveSettings")).PerformClick();
   Check(Named(panel,"SettingsStatus").Text.Contains("outside the game installation")&&
    saved.SequenceEqual(File.ReadAllBytes(file))&&!File.Exists(file+".bak")&&!File.Exists(file+".tmp")&&
    (string)Prop(Call(settings,"Reload"),"GameDirectory")=="","game-only edit cannot contain detected mods after reload");
  }
 }
 public static void Offline(){
  CheckDetectedModsPath();
  CheckSettingsPathMerge(false);
  CheckSettingsPathMerge(true);
  CheckArchiveEvidenceReader();
  CheckComponentSplitAtSmallSizes();
  CheckMaterialsPage();
  CheckThicknessDrafts();
  CheckMaterialPickerScope();
  var settings=Settings("offline-settings");var path=Path.Combine(output,"offline-settings.xml");
  using(var form=new Form {Width=650,Height=700}){
   var panel=(Control)New("UI.SettingsPanel",settings);form.Controls.Add(panel);Show(form);
   var python=(TextBox)Named(panel,"PythonExecutable");python.Text="invalid-draft";Pump(650);
   Check(!File.Exists(path),"typing and timer do not persist settings");
   Check(!(bool)Call(panel,"ApplyChanges")&&!File.Exists(path),"invalid changed executable cannot be applied");
   python.Text=System.Diagnostics.Process.GetCurrentProcess().MainModule.FileName;
   Check((bool)Call(panel,"ApplyChanges")&&File.Exists(path),"explicit Apply persists a valid changed field without requiring unrelated optional tools");
   var saved=File.ReadAllBytes(path);python.Text="cancelled-draft";Answer(2,()=>Check(!(bool)Call(panel,"ResolveChanges"),"Cancel retains pending settings"));
   Answer(7,()=>Check((bool)Call(panel,"ResolveChanges"),"Discard resolves settings"));
   Check(File.ReadAllBytes(path).SequenceEqual(saved),"Discard settings leaves saved bytes unchanged");
   var builds=(TextBox)Named(panel,"SettingsFrameOutput");
   var previousFolder=builds.Text;var previousTool=python.Text;
   var draftFolder=Path.Combine(output,"picked-folder");
   var draftTool=Path.Combine(output,"picked.exe");
   var cancelPick=false;
   SetField(panel,"showPicker",new Func<CommonDialog,IWin32Window,DialogResult>((dialog,owner)=>{
    if(cancelPick)return DialogResult.Cancel;
    if(dialog is OpenFileDialog)((OpenFileDialog)dialog).FileName=draftTool;
    else ((FolderBrowserDialog)dialog).SelectedPath=draftFolder;
    return DialogResult.OK;
   }));
   Action<TextBox> browse=field=>field.Parent.Controls.OfType<Button>().Single().PerformClick();
   browse(builds);browse(python);
   Check(builds.Text==draftFolder&&python.Text==draftTool&&(bool)Prop(panel,"HasPendingChanges")&&
    File.ReadAllBytes(path).SequenceEqual(saved)&&!Directory.Exists(draftFolder),"Browse stages paths without creating a folder or saving settings");
   cancelPick=true;python.Text="keep pending";browse(python);
   Check(python.Text=="keep pending","cancelling Browse preserves the pending value");
   ((Button)Named(panel,"DiscardSettings")).PerformClick();
   Check(builds.Text==previousFolder&&python.Text==previousTool&&!(bool)Prop(panel,"HasPendingChanges")&&
    File.ReadAllBytes(path).SequenceEqual(saved),"Discard changes restores the editor without saving");
   var other=Call(settings,"Reload");other.GetType().GetProperty("LastBuildReceipt").SetValue(other,"other-panel-receipt",null);Call(other,"Save");
   ((TextBox)Named(panel,"SettingsFrameOutput")).Text=Path.Combine(output,"new-builds");
   Check((bool)Call(panel,"ApplyChanges")&&(string)Prop(Call(settings,"Reload"),"LastBuildReceipt")=="other-panel-receipt","Apply preserves another panel's unrelated settings");
   CheckDiagnostics(panel);
   Capture(form,"settings-explicit-apply");
  }
  var document=Path.Combine(output,"persistence-only.SLDASM");File.WriteAllText(document,"Never opened in CAD");var project=Fresh(document,"offline-project");
  Check((string)Field(Field(project,"JointWorkspace"),"Mode")=="authored"&&((IList)Field(project,"Components")).Count>0,"fresh CAD project has unassigned groups and explicit native authoring");
  CheckFreshProjectApi(document,project);
  CheckMountEditPersistence(document);
  var graph=Field(project,"Driveline");var catalog=Catalog();
  var groups=((IList)Field(project,"Components")).Cast<object>().Select(c=>(string)Field(c,"MvpRole")).ToList();
  Check((int)Prop(graph,"Version")==3&&LegacyShaftRoles.All(role=>!groups.Contains(role)),
   "fresh native projects have a version 3 graph and no preset shaft groups");
  foreach(var version in new[]{0,1,2,3}){
   var candidate=version==0?null:New("Preparation.Driveline");
   if(candidate!=null)candidate.GetType().GetProperty("Version").SetValue(candidate,version,null);
   SetField(project,"Driveline",candidate);
   CheckShaftRoleChoices((IEnumerable)Call(catalog,"AssignableRoles",project),version==0?"Project without a graph":"Graph v"+version);
  }
  SetField(project,"Driveline",graph);
  CheckAttachmentChecklistRows(Fresh(document,"attachment-checklist-project"));
  CheckFrameAttachmentViewport(Fresh(document,"attachment-viewport-project"));
  CheckFastenerEditorDraft();
  CheckFastenerHitFiltering();
  Check(string.IsNullOrEmpty((string)Field(project,"LastBuildReceipt"))&&string.IsNullOrEmpty((string)Field(project,"PhysicsTemplateReceipt")),"fresh project does not import or generate physics");
  var guide=(Control)New("UI.ReferenceSkeleton");
  using(var panel=(Control)New("UI.JointWorkspacePanel",guide,new TabPage(),new TabPage(),new TabPage("Welds")))
  using(var host=new Form {Width=650,Height=700}){
   host.Controls.Add(panel);Call(guide,"Configure",catalog,project);Call(panel,"Configure",catalog,project);Show(host);
   var list=(ListBox)Named(panel,"JointRequests");list.SelectedIndex=0;
   var viewport=Named(panel,"ReferenceViewport");var splitter=(SplitContainer)Named(panel,"JointPreviewSplit");
   var tabs=(TabControl)Named(panel,"JointInspector");var jointsTab=JointTab(tabs,"Joints");var queueScroll=(Panel)jointsTab.Controls[0];
   Check(tabs.TabPages.IndexOf(JointTab(tabs,"Welds"))==tabs.TabPages.IndexOf(JointTab(tabs,"Fasteners"))+1,
    "Welds is docked directly after Fasteners in Joints");
   var definition=JointTab(tabs,"Definition");
   var mode=(ComboBox)Named(definition,"JointDefinitionMode");
   var definitionButtons=new[]{"Physical parameters","Check definition","Load template hardpoints"}
    .Select(caption=>All(definition).OfType<Button>().Single(b=>b.Text==caption)).ToArray();
   var mirrorButtons=new[]{(Button)Named(jointsTab,"MirrorHardpointsLeftToRight"),(Button)Named(jointsTab,"MirrorHardpointsRightToLeft")};
   Check(!All(jointsTab).OfType<Button>().Any(b=>b.Text=="Actions")&&mirrorButtons.All(b=>!b.Enabled&&b.TabStop),
    "Joints offers direct batch mirror controls with prerequisites and no Actions menu");
   foreach(var size in new[]{new Size(300,440),new Size(320,570),new Size(850,670)}){
    host.ClientSize=size;Pump(60);
    Check(splitter.Orientation==(size.Width<760?Orientation.Horizontal:Orientation.Vertical),"joint guide follows the hull preview split at "+size);
    Check(viewport.Height>=150&&viewport.Width>=225&&queueScroll.AutoScroll,"viewport "+viewport.Size+" has a usable surface and the joint editor scrolls at "+size);
    foreach(var caption in new[]{"Scan native mates","Native Mate command"})
     Check(FitsCaption(All(jointsTab).OfType<Button>().Single(b=>b.Text==caption)),caption+" fits at "+size);
    Check(mirrorButtons.All(FitsCaption),"both batch mirror captions fit at "+size);
    var recenter=(Button)Named(viewport,"ReferenceRecenter");
    Check(FitsCaption(recenter)&&viewport.Width-recenter.Right==8,"Recenter stays inside the top right of the preview at "+size);
    var endpoints=(CheckBox)Named(panel,"IncludeLineEndpoints");
    Check(!endpoints.Checked&&endpoints.Width>=endpoints.GetPreferredSize(Size.Empty).Width&&endpoints.Parent.ClientRectangle.Contains(endpoints.Bounds),
     "Include line endpoints starts unchecked and fits at "+size);
    var selected=list.SelectedItem;
    tabs.SelectedTab=definition;Pump(40);
    Check(splitter.Panel1Collapsed&&mode.CanSelect&&mode.TabStop&&mode.Parent.ClientRectangle.Contains(mode.Bounds)&&
     definitionButtons.All(b=>b.CanSelect&&b.TabStop&&FitsCaption(b)),"Definition controls fit and accept keyboard focus at "+size);
    tabs.SelectedTab=jointsTab;Pump(40);
    Check(!splitter.Panel1Collapsed&&ReferenceEquals(selected,list.SelectedItem),"switching tabs preserves the hardpoint selection at "+size);
   }
   tabs.SelectedTab=definition;Pump(40);
   Check(mode.DropDownStyle==ComboBoxStyle.DropDownList&&mode.Text=="Authored CAD joints","Definition shows the saved authored mode");
   var modeRequests=new List<string>();Action<string> modeHandler=value=>modeRequests.Add(value);
   panel.GetType().GetEvent("ModeChanged").AddEventHandler(panel,modeHandler);
   mode.SelectedIndex=1;Call(mode,"OnSelectionChangeCommitted",EventArgs.Empty);
   Check(modeRequests.SequenceEqual(new[]{"legacy"})&&mode.Text=="Authored CAD joints","Definition requests a mode change and displays the saved mode until it succeeds");
   var jointWorkspace=Field(project,"JointWorkspace");SetField(jointWorkspace,"Mode","legacy");Call(panel,"Configure",catalog,project);
   Check(mode.Text=="Reviewed template definition"&&modeRequests.Count==1,"refreshing reviewed mode does not request another write");
   SetField(jointWorkspace,"Mode","authored");Call(panel,"Configure",catalog,project);
   var definitionCommands=new List<string>();
   var definitionEvents=new[]{"ParametersRequested","ValidateRequested","TemplateHardpointsRequested"};
   for(var i=0;i<definitionButtons.Length;i++){
    var eventName=definitionEvents[i];Action requestCommand=()=>definitionCommands.Add(eventName);
    panel.GetType().GetEvent(eventName).AddEventHandler(panel,requestCommand);definitionButtons[i].PerformClick();
   }
   Check(definitionCommands.SequenceEqual(definitionEvents),"Definition routes each button to its corresponding command");
   tabs.SelectedTab=jointsTab;
   host.ClientSize=new Size(300,440);Pump(60);
   list.SelectedItem=list.Items.Cast<object>().First(e=>e.ToString().StartsWith("FL hub |"));
   var activeRequest=Prop(panel,"SelectedRequest");var guideTree=(TreeView)Named(panel,"ReferenceRequests");
   Check(guideTree.SelectedNode.Name==(string)Field(activeRequest,"Marker")&&tabs.SelectedIndex==0,"FL hub updates the embedded guide without changing tabs");
   var requirement=Named(panel,"JointDetail");
   Check(requirement.Text.Contains("one point at the centre of the wheel hub")&&requirement.Text.Contains("circular edge centred there"),
    "hub request identifies the centre point and supported CAD geometry");
   list.SelectedItem=list.Items.Cast<object>().First(e=>e.ToString().StartsWith("FL hub axis |"));
   Check(guideTree.SelectedNode.Name=="wheel_axis"&&requirement.Text.Contains("second point")&&requirement.Text.Contains("different depth"),"hub-axis request asks for a distinct point on the same line");
   list.SelectedItem=list.Items.Cast<object>().First(e=>e.ToString().StartsWith("RL hinge inner |"));
   Check(requirement.Text.Contains("one point at this pivot centre on the hinge axis")&&requirement.Text.Contains("separate points"),
    "hinge request identifies an individual point on the hinge axis");
   list.SelectedItem=list.Items.Cast<object>().First(e=>e.ToString().StartsWith("FL shock top |"));
   Check(requirement.Text.Contains("one point at the actual joint or mount centre")&&requirement.Text.Contains("3D sketch point"),
    "mount request identifies the centre point and supported CAD geometry");
   var sample=new[]{0d,0d,0d};var start=(PointF)Call(viewport,"Project",sample);
   Call(viewport,"OnMouseDown",new MouseEventArgs(MouseButtons.Middle,1,100,100,0));
   Call(viewport,"OnMouseMove",new MouseEventArgs(MouseButtons.Middle,0,137,78,0));
   Call(viewport,"OnMouseUp",new MouseEventArgs(MouseButtons.Middle,1,137,78,0));
   var panned=(PointF)Call(viewport,"Project",sample);
   Check(Math.Abs(panned.X-start.X-37)<.01&&Math.Abs(panned.Y-start.Y+22)<.01,"middle-drag pans the projected model");
   Call(viewport,"OnKeyDown",new KeyEventArgs(Keys.Shift|Keys.Down));
   Check(Math.Abs(((PointF)Call(viewport,"Project",sample)).Y-panned.Y-16)<.01,"Shift and an arrow key pan the preview");
   Call(viewport,"OnMouseWheel",new MouseEventArgs(MouseButtons.None,0,100,100,120));
   ((Button)Named(viewport,"ReferenceRecenter")).PerformClick();
   Check((PointF)Call(viewport,"Project",sample)==start&&(double)Field(viewport,"zoom")==1,"Recenter restores pan and zoom");
   using(var menuProbe=new ContextMenuProbe(viewport.Parent)){
    SendMessage(viewport.Handle,0x007B,viewport.Handle,IntPtr.Zero);
    Check(!menuProbe.Received,"viewport keeps right-click context menus from reaching its host");
   }
   var previewSize=viewport.Size;tabs.SelectedIndex=1;Pump(50);
   Check(!viewport.Visible,"CAD points uses the full pane for its captured list");
   tabs.SelectedIndex=0;list.SelectedIndex=list.Items.Count/2;list.TopIndex=list.SelectedIndex-1;
   var scrollTop=list.TopIndex;var selectedIndex=list.SelectedIndex;
   int ownerChanges=0;Action<string> ownerHandler=id=>ownerChanges++;
   panel.GetType().GetEvent("OwnerSelected").AddEventHandler(panel,ownerHandler);
   Call(panel,"Configure",catalog,project);
   Check(ownerChanges==0,"refreshing the Joints list does not change the active component editor owner");
   Check(list.TopIndex==scrollTop&&list.SelectedIndex==selectedIndex,"refreshing Joints keeps the selected hardpoint and visible list rows");
   list.SelectedIndex=0;
   var bind=All(panel).OfType<Button>().Single(b=>b.Text=="Bind reviewed joint");Check(!bind.Enabled,"binding explains missing approved joint prerequisite");
   var request=Prop(panel,"SelectedRequest");var owner=((IEnumerable)Field(project,"Components")).Cast<object>().Single(c=>(string)Field(c,"MvpRole")==((string)Field(request,"Role")));
   var joint=New("Preparation.JointDefinition");SetField(joint,"Id","audit-joint");SetField(joint,"Name","Reviewed fixture joint");SetField(joint,"Status","approved");SetField(joint,"Parent",(string)Field(owner,"Id"));SetField(joint,"Center",new double[]{0,0,0});
   ((IList)Field(Field(project,"JointWorkspace"),"Joints")).Add(joint);Call(panel,"Configure",Catalog(),project);list.SelectedIndex=0;
   Check(!bind.Enabled,"approved status alone cannot bind an unsupported joint");
   SetField(joint,"Kind","revolute");SetField(joint,"Axis",new double[]{0,1,0});Call(panel,"Configure",Catalog(),project);list.SelectedIndex=0;
   Check(bind.Enabled,"reviewed-joint binding is enabled for an eligible request");
   int calls=0;Action<object> handler=r=>calls++;panel.GetType().GetEvent("BindJointRequested").AddEventHandler(panel,handler);bind.PerformClick();Check(calls==1,"request binding invokes the handler");
   list.SelectedItem=list.Items.Cast<object>().Single(entry=>Field(entry,"Joint")==joint);Check(!bind.Enabled,"joint-only rows cannot invoke request binding");
   Capture(host,"joint-eligibility");
   var choice=New("Preparation.MvpTemplateChoice");SetField(choice,"Category","rear_suspension");SetField(choice,"Template","trailing_ball_radius_toe");
   ((IList)Field(project,"MvpTemplates")).Add(choice);
   Call(guide,"Configure",catalog,project);Call(panel,"Configure",catalog,project);
   host.ClientSize=new Size(500,850);Pump(60);
   list.SelectedItem=list.Items.Cast<object>().Single(e=>e.ToString().StartsWith("RL radius upper outer |"));
   var radiusMarker=Field(viewport,"marker");var positions=(double[][])Prop(radiusMarker,"positions");
   Check(list.SelectedItem.ToString()=="RL radius upper outer | needs CAD"&&guideTree.SelectedNode.Name=="arm_joint"&&positions.Length==1,
    "the chassis-ball radius rod shows its declared example while the request still needs CAD");
   Check(requirement.Text.Contains("one point at the centre")&&requirement.Text.Contains("attaches to the trailing arm"),
    "the outer radius rod request identifies the attachment and point to capture");
   var pixel=Point.Round((PointF)Call(viewport,"Project",positions[0]));
   using(var image=new Bitmap(viewport.Width,viewport.Height)){
    viewport.DrawToBitmap(image,viewport.ClientRectangle);
    Check(viewport.ClientRectangle.Contains(pixel)&&image.GetPixel(pixel.X,pixel.Y).ToArgb()==Color.DarkOrange.ToArgb(),
     "the docked reference draws an orange marker for the radius rod attachment");
   }
   SetField(project,"Driveline",null);
   foreach(var role in new[]{"fl_halfshaft","front_propshaft","cvt_output_shaft"}){
    var component=New("Preparation.ComponentDefinition");SetField(component,"Id",role);SetField(component,"Name",role);SetField(component,"MvpRole",role);
    ((IList)Field(project,"Components")).Add(component);
   }
   Call(guide,"Configure",catalog,project);Call(panel,"Configure",catalog,project);
   foreach(var endpoint in new[]{new[]{"fl_halfshaft.inner_joint","inner_joint"},new[]{"fl_halfshaft.outer_joint","outer_joint"},
     new[]{"front_propshaft.input_joint","rear_joint"},new[]{"front_propshaft.output_joint","front_joint"},
     new[]{"cvt_output_shaft.input_joint","input_joint"},new[]{"cvt_output_shaft.output_joint","output_joint"}}){
    list.SelectedItem=list.Items.Cast<object>().Single(e=>(string)Field(e,"Id")==endpoint[0]);
    var shaftMarker=Field(viewport,"marker");
    Check(shaftMarker!=null&&(string)Prop(shaftMarker,"id")==endpoint[1]&&((double[][])Prop(shaftMarker,"positions")).Length==1,
     "the chassis-ball preview highlights the requested shaft endpoint for "+endpoint[0]);
   }
  }
  using(var form=new Form {Width=450,Height=800}){
   var dock=(Control)New("UI.DockedProjectHost");form.Controls.Add(dock);
   var panel=(Control)New("UI.ProjectWorkspace",null,Settings("workspace-settings"));dock.Controls.Add(panel);Show(form);
   foreach(var width in new[]{320,670,450}){
    form.ClientSize=new Size(width,800);dock.Hide();dock.Show();Call(dock,"RefreshAfterDocking");Pump(50);
    Check(dock.Bounds==form.ClientRectangle&&panel.Bounds==dock.ClientRectangle,"reopened dock fills its host at width "+width);
    var actions=All((Control)Field(panel,"content")).OfType<Button>().ToArray();
    Check(actions.Length==3&&actions.All(FitsCaption),"startup action captions fit at width "+width);
   }
   Check((bool)Call(panel,"Navigate","Project"),"workspace opens Project without a CAD assembly");
   var projectActions=All((Control)Field(panel,"content")).OfType<Button>().ToArray();
   Check(projectActions.Length==3&&projectActions.All(FitsCaption),"project setup action captions fit");
   Check((bool)Call(panel,"Navigate","Settings"),"workspace opens Settings without a CAD assembly");
   Check((bool)Call(panel,"Navigate","Overview"),"workspace returns to project start without creating a project");
   Pump(450);Check(Prop(Prop(panel,"Session"),"Project")==null,"opening the workspace does not select or create a CAD project");Capture(form,"workspace-start");
  }
  using(var form=new Form {ClientSize=new Size(320,200)}){
   var step=(Control)New("UI.WorkflowNextStep");form.Controls.Add(step);Show(form);
   var state=New("UI.VehicleReadiness");SetField(state,"Title","Review saved setup");SetField(state,"Detail","Complete the saved inputs before building.");
   var next=(Button)Named(step,"WorkflowNextAction");
   foreach(var caption in new[]{"Complete joints and hardpoints","Review frame / calibration"}){
    SetField(state,"ActionText",caption);Call(step,"ShowState",state,null,false);Pump(250);
    Check(next.Visible&&next.Text==caption&&FitsCaption(next),"shared next-step caption fits for "+caption);
   }
  }
 }
 static void CheckDockedJoints(Control panel,Form form){
  var joints=Named(panel,"JointWorkspace");var list=(ListBox)Named(joints,"JointRequests");
  var request=Prop(joints,"SelectedRequest");var viewport=Named(joints,"ReferenceViewport");var marker=Field(viewport,"marker");
  Check(list.SelectedIndex==0&&request!=null&&
   (string)Field(viewport,"selected")== (string)Field(request,"Role")&&marker!=null&&
   (string)Prop(marker,"id")== (string)Field(request,"Marker"),
   "opening docked Joints highlights the role and marker of the first hardpoint");
  var readiness=New("UI.VehicleReadiness");SetField(readiness,"Stage","Joints");SetField(readiness,"Title","Review joints");SetField(readiness,"ActionText","Complete joints and hardpoints");
  SetField(panel,"readiness",readiness);Call(panel,"UpdateNextStep");
  foreach(var size in new[]{new Size(300,640),new Size(320,800),new Size(850,740)}){
   form.ClientSize=size;Pump(60);
   var view=Named(panel,"ReferenceViewport");
   Check(view.Visible&&view.Height>=150&&view.Width>=225,"docked Joints preview stays usable at "+size+" with viewport "+view.Size);
   Check(!((Control)Field(panel,"nextStep")).Visible&&!((Control)Field(Field(panel,"components"),"draftFooter")).Visible,
    "Joints omits the duplicate next step and component draft actions at "+size);
  }
  form.ClientSize=new Size(500,850);
  CheckAttachmentLists(panel,form);
 }
 static void CheckAttachmentLists(Control panel,Form form){
  var workflow=(Control)Field(panel,"components");var project=Prop(workflow,"CurrentProject");
  var owner=(ListBox)Named(workflow,"MountAnchors");var connections=(ListBox)Named(workflow,"MountConnections");
  var inspector=(TabControl)Named(workflow,"JointInspector");var split=(SplitContainer)Named(workflow,"JointPreviewSplit");
  var autoConnect=(Button)Named(JointTab(inspector,"Fasteners"),"AutoConnectFasteners");
  var fastenerCommands=autoConnect.Parent.Controls.OfType<Button>().ToArray();
  Check(fastenerCommands.Any(b=>b.Text.StartsWith("Add",StringComparison.Ordinal))&&
   fastenerCommands.Any(b=>b.Text.StartsWith("Edit",StringComparison.Ordinal))&&
   All(inspector).OfType<Button>().Count(b=>b.Text.StartsWith("Auto-connect",StringComparison.Ordinal))==1,
   "Auto-connect is offered beside manual fastener commands");
  var points=(IList)Field(project,"Anchors");var links=(IList)Field(project,"Connections");
  var groups=((IList)Field(project,"Components")).Cast<object>().ToArray();var additions=new List<object>();var bolts=new List<object>();
  Check(groups.Length>=2,"attachment fixture has two project groups");
  try{
   for(var i=0;i<45;i++){
    var a=New("Preparation.MountAnchor");SetField(a,"ComponentId",Field(groups[0],"Id"));SetField(a,"Name","Captured point "+i);
    SetField(a,"Status","resolved");SetField(a,"Position",new double[]{0,0,0});points.Add(a);additions.Add(a);
    var c=New("Preparation.MountConnection");SetField(c,"Name","Saved fastener "+i);SetField(c,"AnchorA",Field(a,"Id"));
    links.Add(c);bolts.Add(c);
   }
   Call(workflow,"SelectMountOwner",groups[0]);Call(workflow,"RefreshLists");
   foreach(var size in new[]{new Size(300,640),new Size(850,740)}){
    form.ClientSize=size;
    foreach(var list in new[]{owner,connections}){
     var page=inspector.TabPages.Cast<TabPage>().Single(p=>All(p).Contains(list));inspector.SelectedTab=page;Pump(65);
     Check(split.Panel1Collapsed&&list.Visible&&list.Height>110&&list.Bottom<=list.Parent.ClientSize.Height&&
       list.Parent.Controls.OfType<Label>().All(l=>l.Bottom<=list.Top),list.Name+" fills its pane without covering text at "+size+
       " with bounds "+list.Bounds+" in "+list.Parent.ClientSize+" and labels ending at "+
       string.Join(", ",list.Parent.Controls.OfType<Label>().Select(l=>l.Bottom)));
     Check(list.Items.Count>=45,"saved attachment rows remain reachable");
     if(list==connections){
      var feedback=(TextBox)Named(workflow,"SavedFastenerPreviewStatus");
      var message=feedback.Text;
      try{
       feedback.Text=string.Join(System.Environment.NewLine,Enumerable.Repeat("Preview unavailable. The saved point belongs to another configuration.",6));
       list.Parent.PerformLayout();
       Check(feedback.ReadOnly&&feedback.Multiline&&feedback.ScrollBars==ScrollBars.Vertical&&
        feedback.Visible&&feedback.Height>=2*feedback.Font.Height&&feedback.Bottom<=list.Top&&
        list.Height>110&&list.Bottom<=list.Parent.ClientSize.Height,
        "long preview diagnostics stay scrollable above the fastener list at "+size);
      }finally{feedback.Text=message;}
     }
     if(list==connections)Check(autoConnect.CanSelect&&autoConnect.TabStop&&FitsCaption(autoConnect),
      "Auto-connect fits and accepts keyboard focus at "+size);
     if(list==owner)list.ClearSelected();
     list.SelectedIndex=list.Items.Count-6;list.TopIndex=list.SelectedIndex-1;var saved=list.SelectedItem;var top=list.TopIndex;
     Call(workflow,"RefreshLists");Pump(35);
     Check(ReferenceEquals(saved,list.SelectedItem)&&top==list.TopIndex,"attachment refresh preserves selection and scroll");
    }
   }
  }finally{
   foreach(var c in bolts)links.Remove(c);foreach(var a in additions)points.Remove(a);
   Call(workflow,"RefreshLists");inspector.SelectedIndex=0;form.ClientSize=new Size(500,850);Pump(40);
  }
  Check(!split.Panel1Collapsed,"returning to Joints restores the reference preview");
 }
 static object PreviewAnchor(object component,string name,double[] position,string status){
  var anchor=New("Preparation.MountAnchor");
  SetField(anchor,"ComponentId",Field(component,"Id"));SetField(anchor,"Name",name);
  SetField(anchor,"Status",status);SetField(anchor,"CoordinateSpace","assembly");SetField(anchor,"Position",position);
  return anchor;
 }
 static object PreviewConnection(string name,object parent,object child){
  var connection=New("Preparation.MountConnection");SetField(connection,"Name",name);
  SetField(connection,"AnchorA",parent==null?"missing-preview-parent":Field(parent,"Id"));
  SetField(connection,"AnchorB",Field(child,"Id"));return connection;
 }
 static object FastenerOwner(object group,params object[] points){
  var typed=Array.CreateInstance(code.GetType("BeamNG.Cad.Preparation.MountAnchor"),points.Length);
  for(var i=0;i<points.Length;i++)typed.SetValue(points[i],i);
  return New("UI.FastenerEditor+Owner",Field(group,"Id"),Field(group,"Name"),false,false,typed);
 }
 static void ChooseFastenerOwner(Form editor,string side,object component){
  var owners=(ComboBox)Named(editor,"Fastener"+side+"Owner");
  owners.SelectedItem=owners.Items.Cast<object>().Single(owner=>Equals(Prop(owner,"Id"),Field(component,"Id")));
  Pump(40);
 }
 static void ChooseFastenerPoint(Form editor,string side,object anchor){
  var points=(ComboBox)Named(editor,"Fastener"+side+"Point");
  points.SelectedItem=points.Items.Cast<object>().Single(point=>Equals(Field(point,"Id"),Field(anchor,"Id")));
  Pump(40);
 }
 static IEnumerable<string> FastenerPointIds(Form editor,string side){
  return ((ComboBox)Named(editor,"Fastener"+side+"Point")).Items.Cast<object>().Select(a=>(string)Field(a,"Id"));
 }
 static void CheckFastenerEditorDraft(){
  var parentGroup=New("Preparation.ComponentDefinition");SetField(parentGroup,"Name","Editor parent");
  var childGroup=New("Preparation.ComponentDefinition");SetField(childGroup,"Name","Editor child");
  var parent=PreviewAnchor(parentGroup,"First point",new[]{0.0,0.0,0.0},"resolved");
  var overlapping=PreviewAnchor(parentGroup,"Second point",new[]{0.0,0.0,0.0},"resolved");
  var child=PreviewAnchor(childGroup,"Only child point",new[]{0.0,0.0,0.0},"resolved");
  var parentId=(string)Field(parent,"Id");var overlappingId=(string)Field(overlapping,"Id");var childId=(string)Field(child,"Id");
  var owners=Array.CreateInstance(code.GetType("BeamNG.Cad.UI.FastenerEditor+Owner"),2);
  owners.SetValue(FastenerOwner(parentGroup,parent,overlapping),0);owners.SetValue(FastenerOwner(childGroup,child),1);
  owners.GetValue(0).GetType().GetProperty("HasSupportedMounts").SetValue(owners.GetValue(0),true,null);
  owners.GetValue(1).GetType().GetProperty("IsPanel").SetValue(owners.GetValue(1),true,null);
  using(var editor=(Form)New("UI.FastenerEditor",owners,null,true,null,null,"Fastener 1")){
   Show(editor);ChooseFastenerOwner(editor,"Parent",parentGroup);ChooseFastenerOwner(editor,"Child",childGroup);
   Check(FastenerPointIds(editor,"Parent").SequenceEqual(new[]{parentId,overlappingId})&&
    FastenerPointIds(editor,"Child").SequenceEqual(new[]{childId}),"fastener point lists are scoped to the two selected components");
   Call(editor,"Pick",new object[]{new[]{childId}});
   Check(Prop(editor,"ParentPointId")==null,"a viewport pick cannot select a point from the opposite component");
   Call(editor,"Pick",new object[]{new[]{parentId,overlappingId,childId}});
   var choices=(ComboBox)Named(editor,"FastenerOverlapPoints");
   Check(choices.Visible&&choices.Items.Count==2&&Prop(editor,"ParentPointId")==null,
    "overlapping same-side points remain unselected until the user chooses one");
   choices.SelectedItem=overlapping;Pump(40);
   Check(Equals(Prop(editor,"ParentPointId"),overlappingId)&&Equals(Prop(editor,"PickParent"),false),
    "choosing a parent from the overlap list advances to the child picker");
   Call(editor,"Pick",new object[]{new[]{childId}});
   var type=(ComboBox)Named(editor,"FastenerType");var save=(Button)Named(editor,"FastenerSave");
   var first=Call(editor,"Draft");
   Check(type.Items.Count==2&&save.Enabled&&Equals(Field(first,"Template"),"breakable_fastener")&&Equals(Field(first,"AnchorB"),childId),
    "choosing the child completes a pair and preserves the breakable attachment template");
   var basis=(ComboBox)Named(editor,"FastenerStrengthBasis");
   Check(basis.Enabled&&basis.Items.Count==2&&basis.Items[1].ToString()=="The complete fastener (experimental)"&&
    Field(first,"StrengthBasis")==null,"per-beam force stays the default and the complete fastener option is marked experimental");
   ((Button)Named(editor,"FastenerSettings")).PerformClick();
   var scope=Named(editor,"ConnectionScopeHelp");
   Check(scope.Visible&&scope.Text.Contains("one beam")&&scope.Text.Contains("suspension joints"),
    "the fastener editor explains per-beam strength and directs suspension joints to the Joints workspace");
   var spring=(NumericUpDown)Named(editor,"FastenerSpring");
   var stretch=(NumericUpDown)Named(editor,"FastenerReleaseExtension");
   Check(stretch.Enabled&&Field(first,"ReleaseExtension")==null,"existing connectors retain force-only release");
   stretch.Value=6;
   var limited=Call(editor,"Draft");
   var settings=(Button)Named(editor,"FastenerSettings");
   var saveRequests=0;
   editor.GetType().GetEvent("SaveRequested",Flags).AddEventHandler(editor,new Action(()=>saveRequests++));
   settings.PerformClick();
   Check(!scope.Visible,"hiding fastener parameters collapses their fields");
   settings.PerformClick();
   var retained=Call(editor,"Draft");
   Check(scope.Visible&&saveRequests==0&&Equals(Field(retained,"ReleaseExtension"),Field(limited,"ReleaseExtension"))&&
       Equals(Field(retained,"AnchorA"),Field(limited,"AnchorA"))&&Equals(Field(retained,"AnchorB"),Field(limited,"AnchorB")),
       "fastener settings only toggles visibility, retaining the draft endpoints and release distance without saving");
   Check(Equals(Field(limited,"ReleaseExtension"),.006)&&Equals(Field(limited,"Strength"),4000.0)&&
    (bool)Call(first,"SameProposalSettings",limited),"a 6 mm stretch limit preserves the approved site and per-beam force");
   spring.Value=200;
   Check(!basis.Enabled&&basis.Items.Count==1&&Equals(Field(Call(editor,"Draft"),"Spring"),200.0),
    "custom spring stays author-controlled and prevents a contradictory whole-fastener setting");
   spring.Value=0;basis.SelectedIndex=1;
   var whole=Call(editor,"Draft");
   Check(Equals(Field(whole,"StrengthBasis"),"whole_fastener")&&Equals(Field(whole,"Strength"),4000.0)&&
    !stretch.Enabled&&Field(whole,"ReleaseExtension")==null&&!spring.Enabled&&!Named(editor,"FastenerDamping").Enabled&&!Named(editor,"FastenerLength").Enabled&&
    (bool)Call(first,"SameProposalSettings",whole),"whole-fastener intent keeps the original proposal and all legacy connector values");
   SetField(whole,"Name","Changed site name");
   Check(!(bool)Call(first,"SameProposalSettings",whole),"an ordinary manual edit still protects the generated row");
   basis.SelectedIndex=0;
   Check(spring.Enabled&&Field(Call(editor,"Draft"),"StrengthBasis")==null,"returning to per-beam mode omits the optional field");
   type.SelectedIndex=1;
   Check(!basis.Enabled&&!stretch.Enabled&&Field(Call(editor,"Draft"),"ReleaseExtension")==null&&
    Equals(Field(Call(editor,"Draft"),"Template"),"fixed"),"non-breaking attachment omits the force and stretch controls");
   editor.Close();
  }
 }
 static void CheckFastenerHitFiltering(){
  var toolsType=code.GetType("BeamNG.Cad.UI.SketchPointTools");
  var markerType=toolsType.GetNestedType("Marker",BindingFlags.NonPublic);
  var projectedType=toolsType.GetNestedType("ProjectedMarker",BindingFlags.NonPublic);
  var shape=markerType.GetField("Shape",Flags).FieldType;
  var projection=Array.CreateInstance(projectedType,6);
  Action<int,string,string,bool,PointF> point=(index,id,kind,pickable,pixel)=>{
   var marker=Activator.CreateInstance(markerType,true);SetField(marker,"MountId",id);
   SetField(marker,"Shape",Enum.Parse(shape,kind));SetField(marker,"Pickable",pickable);
   var projected=Activator.CreateInstance(projectedType);SetField(projected,"Marker",marker);SetField(projected,"Pixel",pixel);
   projection.SetValue(projected,index);
  };
  point(0,"first","Parent",true,new PointF(100,100));
  point(1,"second","Parent",true,new PointF(101,100));
  point(2,"first","Parent",true,new PointF(100,100));
  point(3,"opposite side","Child",false,new PointF(100,100));
  point(4,"elsewhere","Parent",true,new PointF(120,120));
  point(5,"previous draw","Parent",true,new PointF(100,100));
  using(var host=new Control())using(var tools=(IDisposable)New("UI.SketchPointTools",null,null,host)){
   SetField(tools,"projection",projection);SetField(tools,"drawnCount",5);
   var hits=(string[])Call(tools,"MountHits",new Point(100,100));
   Check(hits.SequenceEqual(new[]{"first","second"}),"fastener hit testing returns distinct active-side markers in the current projection");
  }
 }
 static bool PreviewPointsMatch(Control workflow,params double[][] expected){
  var renderer=Field(workflow,"savedAttachmentPreview");
  var points=renderer==null?new double[0][]:(double[][])Field(renderer,"points");
  return points.Length==expected.Length&&expected.All(p=>points.Any(q=>q.Zip(p,(x,y)=>Math.Abs(x-y)<1e-9).All(v=>v)));
 }
 static void CheckSavedFastenerPreview(Control panel,ISldWorks app,ModelDoc2 model,bool requireGraphics){
  var workflow=(Control)Field(panel,"components");var project=Prop(workflow,"CurrentProject");
  var inspector=(TabControl)Named(workflow,"JointInspector");var priorTab=inspector.SelectedTab;
  var jointsTab=inspector.TabPages[0];inspector.SelectedTab=jointsTab;
  var list=(ListBox)Named(workflow,"MountConnections");var label=Named(workflow,"SavedFastenerPreviewStatus");
  var fasteners=inspector.TabPages.Cast<TabPage>().Single(p=>All(p).Contains(list));
  var anchors=(IList)Field(project,"Anchors");var connections=(IList)Field(project,"Connections");
  var groups=((IList)Field(project,"Components")).Cast<object>().ToArray();
  var parentCad=new[]{.035,.012,.010};var childCad=new[]{-.028,.022,-.018};
  var parent=PreviewAnchor(groups[0],"Preview parent",new[]{.035,-.010,.012},"resolved");
  var child=PreviewAnchor(groups[1],"Preview child",new[]{-.028,.018,.022},"resolved");
  var same=PreviewAnchor(groups[1],"Generated child",new[]{.035,-.010,.012},"resolved");
  var missing=PreviewAnchor(groups[1],"Broken child",new[]{-.045,.018,.025},"needs_repair");
  foreach(var a in new[]{parent,child,same,missing})anchors.Add(a);
  SetField(same,"GeneratedSource","auto_connect");
  var manual=PreviewConnection("Captured fastener",parent,child);
  var generated=PreviewConnection("Auto-connect fastener",parent,same);SetField(generated,"GeneratedSource","auto_connect");
  var partial=PreviewConnection("Partially resolved fastener",null,child);
  var broken=PreviewConnection("Unresolved fastener",null,missing);
  var testRows=new[]{manual,generated,partial,broken};foreach(var row in testRows)connections.Add(row);
  var view=(ModelView)model.ActiveView;var selection=(SelectionMgr)model.SelectionManager;
  var orientation=(double[])((MathTransform)view.Orientation3).ArrayData;
  var translation=(double[])((MathVector)view.Translation3).ArrayData;var scale=view.Scale2;
  var selectedCount=selection.GetSelectedObjectCount2(-1);
  var selectedObjects=Enumerable.Range(1,selectedCount).Select(i=>selection.GetSelectedObject6(i,-1)).ToArray();
  var stamp=model.GetUpdateStamp();var modified=model.GetSaveFlag();
  var path=(string)Prop(project,"FilePath");var saved=File.ReadAllBytes(path);var writeTime=File.GetLastWriteTimeUtc(path);
  var oldAttachment=Field(groups[1],"FrameAttachment");
  try{
   Call(workflow,"RefreshLists");list.SelectedItem=manual;
   Check(Field(workflow,"savedAttachmentPreview")==null,"the hidden saved-fastener list has no preview");
   inspector.SelectedTab=fasteners;Pump(100);
   Check(PreviewPointsMatch(workflow,parentCad,childCad),"opening Fasteners previews both saved endpoints in assembly coordinates");
   var bounds=list.GetItemRectangle(list.Items.IndexOf(generated));
   var position=new IntPtr(((bounds.Y+bounds.Height/2)<<16)|(bounds.X+6));
   PostMessage(list.Handle,0x0201,new IntPtr(1),position);PostMessage(list.Handle,0x0202,IntPtr.Zero,position);Pump(60);
   Check(ReferenceEquals(list.SelectedItem,generated)&&PreviewPointsMatch(workflow,parentCad),
    "clicking an Auto-connect fastener shows one marker for coincident endpoints");
   PostMessage(list.Handle,0x0100,new IntPtr(0x28),IntPtr.Zero);PostMessage(list.Handle,0x0101,new IntPtr(0x28),IntPtr.Zero);Pump(60);
   Check(ReferenceEquals(list.SelectedItem,partial)&&PreviewPointsMatch(workflow,childCad)&&label.Text.Contains("Parent point is missing."),
    "keyboard selection previews the valid endpoint and names the missing parent");
   list.SelectedItem=broken;Pump(40);
   Check(PreviewPointsMatch(workflow)&&label.Text.Contains("Child point needs repair."),"unresolved endpoints clear the preview and show a repair hint");
   list.SelectedItem=manual;SetField(groups[1],"FrameAttachment","fixed");Call(workflow,"RefreshLists");Pump(40);
   Check(PreviewPointsMatch(workflow,parentCad,childCad)&&label.Text.Contains("Inactive"),"dormant fasteners still show their saved locations");
   SetField(child,"Position",new[]{-.028,.018,.028});childCad[1]=.028;Call(workflow,"RefreshLists");Pump(40);
   Check(ReferenceEquals(list.SelectedItem,manual)&&PreviewPointsMatch(workflow,parentCad,childCad),"refreshing preserves the selected fastener and updates its marker");
   Check(orientation.SequenceEqual((double[])((MathTransform)view.Orientation3).ArrayData)&&
    translation.SequenceEqual((double[])((MathVector)view.Translation3).ArrayData)&&scale==view.Scale2,
    "opening and changing fastener previews preserves the SolidWorks camera");
   Check(selection.GetSelectedObjectCount2(-1)==selectedCount&&Enumerable.Range(1,selectedCount).All(i=>
    app.IsSame(selectedObjects[i-1],selection.GetSelectedObject6(i,-1))==(int)swObjectEquality.swObjectSame),
    "saved fastener previews preserve the native CAD selection");
   Check(model.GetUpdateStamp()==stamp&&model.GetSaveFlag()==modified&&File.GetLastWriteTimeUtc(path)==writeTime&&
    File.ReadAllBytes(path).SequenceEqual(saved),"saved fastener previews preserve the CAD and saved project");
   if(requireGraphics){
    view.GraphicsRedraw(null);Pump(100);
    var renderer=Field(workflow,"savedAttachmentPreview");
    var before=((PointF[])Field(renderer,"pixels"))[0];
    Check(((IList)Field(renderer,"renderers")).Count>0&&!before.IsEmpty,"saved fastener markers render in the native graphics context");
    view.RotateAboutCenter(.21,-.17);view.GraphicsRedraw(null);Pump(100);
    var after=((PointF[])Field(renderer,"pixels"))[0];
    double x,y,z;view.ProjectModelPoint(parentCad[0],parentCad[1],parentCad[2],out x,out y,out z);
    Check(before!=after&&Math.Abs(after.X-x)<1&&Math.Abs(after.Y-y)<1,"saved fastener markers track the camera while orbiting");
   }
   list.ClearSelected();Pump(40);
   Check(PreviewPointsMatch(workflow),"clearing the saved-fastener selection clears the preview");
   list.SelectedItem=manual;var rendererBeforeLeaving=Field(workflow,"savedAttachmentPreview");
   inspector.SelectedTab=jointsTab;Pump(100);
   Check(Field(workflow,"savedAttachmentPreview")==null&&rendererBeforeLeaving!=null&&!(bool)Field(rendererBeforeLeaving,"subscribed"),
    "leaving Fasteners releases its renderer (current tab "+inspector.SelectedTab.Text+", list visible "+list.Visible+")");
   inspector.SelectedTab=fasteners;list.SelectedItem=manual;Pump(80);
   Check(PreviewPointsMatch(workflow,parentCad,childCad),"returning to Fasteners restores the selected preview");
   var other=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly),0,0,0);
   try{
    Check(other!=null&&app.IsSame(other,model)!=(int)swObjectEquality.swObjectSame,"opened another owned assembly");
    Pump(450);Check(Field(workflow,"savedAttachmentPreview")==null,"changing the active assembly releases the saved-fastener renderer");
   }finally{
    if(other!=null)app.CloseDoc(other.GetTitle());int error=0;app.ActivateDoc3(model.GetTitle(),false,0,ref error);Pump(80);
   }
  }finally{
   inspector.SelectedTab=priorTab;SetField(groups[1],"FrameAttachment",oldAttachment);
   foreach(var row in testRows)connections.Remove(row);foreach(var a in new[]{parent,child,same,missing})anchors.Remove(a);
   Call(workflow,"RefreshLists");
  }
 }
 static void AssignChecklistFixture(object project,object component,string configuration){
  SetField(component,"CadSourceDocument",Field(project,"SourceDocument"));SetField(component,"Configuration",configuration);
  ((IList)Field(component,"Selections")).Add(New("Preparation.SelectionReference"));
  ((IList)Field(component,"BodyIds")).Add("fixture-"+Field(component,"Id"));
 }
 static object ChecklistGroup(object project,string name,string role,string configuration){
  var component=New("Preparation.ComponentDefinition");SetField(component,"Name",name);SetField(component,"MvpRole",role);
  ((IList)Field(project,"Components")).Add(component);AssignChecklistFixture(project,component,configuration);return component;
 }
 static object ChecklistFastener(object project,object parent,object child,bool resolved){
  var anchors=(IList)Field(project,"Anchors");var connection=New("Preparation.MountConnection");
  foreach(var end in new[]{"AnchorA","AnchorB"}){
   var anchor=New("Preparation.MountAnchor");var first=end=="AnchorA";
   SetField(anchor,"ComponentId",Field(first?parent:child,"Id"));SetField(anchor,"Position",new double[]{0,0,0});
   SetField(anchor,"Status",first||resolved?"resolved":"needs_repair");anchors.Add(anchor);SetField(connection,end,Field(anchor,"Id"));
  }
  ((IList)Field(project,"Connections")).Add(connection);
  return connection;
 }
 static void CheckAttachmentChecklistRows(object project){
  var configuration="Checklist fixture";
  var frame=((IList)Field(project,"Components")).Cast<object>().Single(c=>(string)Field(c,"Template")=="calibrated_frame");
  AssignChecklistFixture(project,frame,configuration);
  var grounded=ChecklistGroup(project,"Grounded support","accessory",configuration);
  var saved=ChecklistGroup(project,"Saved panel","panel_floor",configuration);
  var floating=ChecklistGroup(project,"Floating support","accessory",configuration);
  var disconnected=ChecklistGroup(project,"Disconnected panel","panel_floor",configuration);
  var broken=ChecklistGroup(project,"Broken panel","panel_floor",configuration);
  var fixedGroup=ChecklistGroup(project,"Fixed seat","accessory",configuration);SetField(fixedGroup,"FrameAttachment","fixed");
  var welded=ChecklistGroup(project,"Welded plate","panel_floor",configuration);SetField(welded,"FrameAttachment","welded");
  ChecklistGroup(project,"Unjoined panel","panel_floor",configuration);
  ChecklistGroup(project,"Unclassified group","",configuration);
  ChecklistGroup(project,"Inactive variant","panel_floor","Other configuration");
  var visual=ChecklistGroup(project,"Visual seat","accessory",configuration);SetField(visual,"Representation","visual_only");
  var moving=ChecklistGroup(project,"Moving accessory","accessory",configuration);var member=New("Preparation.MovingMember");
  SetField(member,"ComponentId",Field(moving,"Id"));((IList)Field(Field(project,"JointWorkspace"),"Members")).Add(member);
  ChecklistFastener(project,frame,grounded,true);ChecklistFastener(project,grounded,saved,true);
  ChecklistFastener(project,floating,disconnected,true);ChecklistFastener(project,disconnected,floating,true);
  ChecklistFastener(project,floating,grounded,true);
  ChecklistFastener(project,frame,broken,true);ChecklistFastener(project,frame,broken,false);
  ChecklistFastener(project,frame,fixedGroup,false);
  var method=code.GetType("BeamNG.Cad.Preparation.AttachmentModes").GetMethod("AttachmentRows",BindingFlags.NonPublic|BindingFlags.Static);
  var rows=((IEnumerable)method.Invoke(null,new object[]{project,configuration,0})).Cast<object>().ToDictionary(c=>(string)Field(c,"Name"));
  Func<string,string,string> get=(name,field)=>(string)Field(rows[name],field);
  Check(rows.Count==9&&get("Unjoined panel","Status")=="Unjoined"&&get("Unclassified group","Status")=="Needs role"&&
    !rows.ContainsKey("Inactive variant")&&!rows.ContainsKey("Visual seat")&&!rows.ContainsKey("Moving accessory"),
    "attachment checklist includes assigned static groups and unclassified work, excluding moving, visual-only and unassigned groups");
  var unjoinedDetail=get("Unjoined panel","Detail");
  Check(unjoinedDetail.Contains("Saved mode is Separate component")&&unjoinedDetail.Contains("no fasteners yet"),
    "an unjoined row explains its saved Separate component mode and missing fasteners");
  Check(get("Saved panel","Status")=="Saved fasteners"&&get("Disconnected panel","Status")=="Needs repair"&&
    get("Disconnected panel","Detail").Contains("no parent path")&&get("Grounded support","Status")=="Needs repair"&&
    get("Grounded support","Detail").Contains("parent with no path"),"attachment checklist follows directed saved chains and flags extra attachments to floating parents");
  Check(get("Broken panel","Status")=="Needs repair"&&get("Broken panel","Detail").Contains("repair child point")&&
    get("Fixed seat","Status")=="Fixed to frame"&&get("Welded plate","Status")=="Weld declared",
    "attachment checklist flags broken active points and recognizes saved fixed and weld modes over dormant fasteners");
  var spanning=code.GetType("BeamNG.Cad.UI.ComponentWorkflow").GetMethod("HasSpanningSites",BindingFlags.NonPublic|BindingFlags.Static);
  Func<double[][],bool> spans=points=>(bool)spanning.Invoke(null,new object[]{points});
  Check(!spans(new[]{new[]{0d,0d,0d},new[]{.1,0d,0d},new[]{.2,0d,0d}})&&
    spans(new[]{new[]{0d,0d,0d},new[]{.1,0d,0d},new[]{.1,.002,0d}}),"a fastener support needs three non-collinear CAD sites");
 }
 static void CheckFrameAttachmentViewport(object project){
  const string configuration="Attachment viewport fixture";
  var frame=((IList)Field(project,"Components")).Cast<object>().Single(c=>(string)Field(c,"Template")=="calibrated_frame");
  AssignChecklistFixture(project,frame,configuration);
  var groups=Enumerable.Range(0,40).Select(i=>ChecklistGroup(project,"Fixture "+i.ToString("00"),"accessory",configuration)).ToArray();
  var describe=code.GetType("BeamNG.Cad.Preparation.AttachmentModes").GetMethod("AttachmentRows",BindingFlags.NonPublic|BindingFlags.Static);
  using(var window=(Form)New("UI.ComponentWorkflow+AttachmentChecklist",Prop(project,"FilePath"),configuration,new Button {Name="FrameAttachmentSave",Text="Save all",AutoSize=true})){
   Show(window);
   Action refresh=()=>Call(window,"Configure",describe.Invoke(null,new object[]{project,configuration,0}),0,null);
   refresh();Pump(35);
   var list=(ListView)Named(window,"AttachmentChecklistRows");
   list.Items[18].Selected=true;list.TopItem=list.Items[15];Pump(35);
   Check(list.TopItem.Index==15&&list.SelectedItems[0].Index==18,"scrolled attachment fixture has a selection several rows below its top");
   var mode=(ComboBox)Named(window,"FrameAttachmentMode");ChooseAttachmentMode(mode,"Separate component");
   Check(!Named(window,"FrameAttachmentSave").Enabled&&All(window).OfType<Label>().Any(label=>label.Text.Contains("No unsaved changes.")),
    "choosing the saved mode explains why Save all is disabled");
   SetField(groups[18],"FrameAttachment","fixed");
   refresh();Pump(35);
   Check(list.TopItem.Index==15&&list.SelectedItems[0].Text=="Fixture 19",
    "completing a scrolled attachment row preserves the viewport and selects the next group");
  }
 }
 static Form OpenFrameAttachments(Button opener){
  opener.PerformClick();Pump(50);
  return Application.OpenForms.Cast<Form>().Single(f=>f.Text=="Frame attachments");
 }
 static ListViewItem AttachmentItem(ListView rows,object component){
  return rows.Items.Cast<ListViewItem>().Single(row=>Equals(Field(row.Tag,"Id"),Field(component,"Id")));
 }
 static void SelectAttachment(ListView rows,object component){
  var item=AttachmentItem(rows,component);item.Selected=true;item.Focused=true;Pump(30);
 }
 static void ChooseAttachmentMode(ComboBox mode,string label){
  mode.SelectedItem=mode.Items.Cast<object>().Single(item=>mode.GetItemText(item)==label);
 }
 static object ReadAttachmentProject(object project,string path){
  return project.GetType().GetMethod("Load").Invoke(null,new object[]{path});
 }
 static void CheckFastenerEditor(Control panel,ISldWorks app,ModelDoc2 model){
  var workflow=(Control)Field(panel,"components");var project=Prop(workflow,"CurrentProject");
  var path=(string)Prop(project,"FilePath");var original=File.ReadAllBytes(path);
  var inspector=(TabControl)Named(workflow,"JointInspector");var priorTab=inspector.SelectedTab;
  var fasteners=inspector.TabPages.Cast<TabPage>().Single(p=>p.Text=="Fasteners");
  var list=(ListBox)Named(workflow,"MountConnections");
  var add=All(fasteners).OfType<Button>().Single(b=>b.Text.StartsWith("Add",StringComparison.Ordinal));
  var edit=All(fasteners).OfType<Button>().Single(b=>b.Text.StartsWith("Edit",StringComparison.Ordinal));
  var configuration=model.ConfigurationManager.ActiveConfiguration.Name;
  var frame=((IList)Field(project,"Components")).Cast<object>().Single(c=>(string)Field(c,"Template")=="calibrated_frame");
  AssignChecklistFixture(project,frame,configuration);
  var child=ChecklistGroup(project,"Fastener fixture panel","panel_floor",configuration);
  var otherGroup=ChecklistGroup(project,"Fastener fixture accessory","accessory",configuration);
  var otherConfig=ChecklistGroup(project,"Other configuration panel","panel_floor",configuration+" (inactive)");
  var anchors=(IList)Field(project,"Anchors");var saved=(IList)Field(project,"Connections");
  var first=new[]{PreviewAnchor(frame,"First frame point",new[]{.02,.01,.03},"resolved"),
   PreviewAnchor(child,"First panel point",new[]{.02,.01,.03},"resolved")};
  var second=new[]{PreviewAnchor(frame,"Second frame point",new[]{.03,.01,.03},"resolved"),
   PreviewAnchor(child,"Second panel point",new[]{.03,.01,.03},"resolved")};
  var auto=new[]{PreviewAnchor(frame,"Generated frame point",new[]{.04,.01,.03},"resolved"),
   PreviewAnchor(child,"Generated panel point",new[]{.04,.01,.03},"resolved")};
  var unresolved=PreviewAnchor(frame,"Needs repair",new[]{.05,.01,.03},"needs_repair");
  var unrelated=PreviewAnchor(otherGroup,"Unrelated accessory point",new[]{.02,.01,.03},"resolved");
  var inactive=PreviewAnchor(otherConfig,"Inactive point",new[]{.02,.01,.03},"resolved");
  foreach(var point in first.Concat(second).Concat(auto).Concat(new[]{unresolved,unrelated,inactive}))anchors.Add(point);
  var generated=PreviewConnection("Fixture generated fastener",auto[0],auto[1]);
  var support=new[]{.04,.01,.031};var normal=new[]{0.0,0.0,1.0};
  SetField(generated,"GeneratedSource","auto_connect");SetField(generated,"GeneratedKey","fixture-key");
  SetField(generated,"GeneratedHash","fixture-hash");SetField(generated,"SupportPosition",support);SetField(generated,"Normal",normal);
  saved.Add(generated);
  Func<object[]> savedRows=()=>((IList)Field(ReadAttachmentProject(project,path),"Connections")).Cast<object>().ToArray();
  Func<Form> openEditor=()=>Application.OpenForms.Cast<Form>().SingleOrDefault(form=>form.Name=="FastenerEditor");
  Func<object,string> id=item=>(string)Field(item,"Id");
  var view=(ModelView)model.ActiveView;var display=view.DisplayMode;
  try{
   Call(workflow,"Save");Call(workflow,"RefreshLists");
   var before=savedRows().Length;
   inspector.SelectedTab=fasteners;list.SelectedItem=generated;Pump(70);
  Check(Field(workflow,"savedAttachmentPreview")!=null,"the saved preview is active before opening the fastener editor");
   var selection=(SelectionMgr)model.SelectionManager;var selectionCount=selection.GetSelectedObjectCount2(-1);
   add.PerformClick();Pump(70);
   var editor=openEditor();
   Check(editor!=null&&editor.Visible&&!editor.Modal&&Field(workflow,"savedAttachmentPreview")==null,
    "Add opens a modeless editor and suspends the saved fastener preview");
   ChooseFastenerOwner(editor,"Parent",frame);ChooseFastenerOwner(editor,"Child",child);Pump(130);
   var parents=(ComboBox)Named(editor,"FastenerParentOwner");var children=(ComboBox)Named(editor,"FastenerChildOwner");
   Check(!parents.Items.Cast<object>().Any(owner=>Equals(Prop(owner,"Id"),id(otherConfig)))&&
    !children.Items.Cast<object>().Any(owner=>Equals(Prop(owner,"Id"),id(frame)))&&
    new HashSet<string>(FastenerPointIds(editor,"Parent")).SetEquals(new[]{id(first[0]),id(second[0]),id(auto[0])})&&
    new HashSet<string>(FastenerPointIds(editor,"Child")).SetEquals(new[]{id(first[1]),id(second[1]),id(auto[1])}),
    "the editor filters fallback choices to resolved points and valid owners in the active configuration");
   var graphics=Named(editor,"FastenerViewportStatus");
   Check(graphics.Visible&&graphics.Text.Contains("Use the filtered point lists.")&&
    view.DisplayMode==display&&selection.GetSelectedObjectCount2(-1)==selectionCount,
    "the out-of-process fixture uses the filtered lists without changing CAD display or selection");
   ((Button)Named(editor,"FastenerSettings")).PerformClick();
   var spring=(NumericUpDown)Named(editor,"FastenerSpring");spring.Value=12345;
   var damping=(NumericUpDown)Named(editor,"FastenerDamping");damping.Value=127;
   var strength=(NumericUpDown)Named(editor,"FastenerStrength");strength.Value=6789;
   var length=(NumericUpDown)Named(editor,"FastenerLength");length.Value=9;
   var release=(TextBox)Named(editor,"FastenerReleaseSet");release.Text="fixture release";
   var name=(TextBox)Named(editor,"FastenerName");var save=(Button)Named(editor,"FastenerSave");
   ChooseFastenerPoint(editor,"Parent",first[0]);ChooseFastenerPoint(editor,"Child",first[1]);
   var firstName=name.Text;save.PerformClick();Pump(130);
   Check(ReferenceEquals(editor,openEditor())&&savedRows().Length==before+1&&!save.Enabled&&name.Text!=firstName&&
    Equals(Prop(editor,"ParentOwnerId"),id(frame))&&Equals(Prop(editor,"ChildOwnerId"),id(child))&&
    Prop(editor,"ParentPointId")==null&&Prop(editor,"ChildPointId")==null&&Equals(Prop(editor,"PickParent"),true)&&
    spring.Value==12345&&damping.Value==127&&strength.Value==6789&&length.Value==9&&release.Text=="fixture release",
    "saving leaves Add open with its filters and settings and prepares a fresh parent pick");
   ChooseFastenerPoint(editor,"Parent",second[0]);ChooseFastenerPoint(editor,"Child",second[1]);
   save.PerformClick();Pump(130);
   var added=savedRows().Where(row=>Equals(Field(row,"AnchorA"),id(first[0]))||Equals(Field(row,"AnchorA"),id(second[0]))).ToArray();
   Check(savedRows().Length==before+2&&added.Length==2&&added.Select(id).Distinct().Count()==2&&
    added.All(row=>Equals(Field(row,"Spring"),12345.0)&&Equals(Field(row,"Damping"),127.0)&&
    Equals(Field(row,"Strength"),6789.0)&&Equals(Field(row,"ReleaseSet"),"fixture release")&&
    Math.Abs((double)Field(row,"AttachmentLength")-.009)<1e-9),"two saves persist distinct pairs and the retained settings");
   ((Button)Named(editor,"FastenerClose")).PerformClick();Pump(100);
   Check(openEditor()==null&&Field(workflow,"savedAttachmentPreview")!=null&&view.DisplayMode==display,
    "closing the editor restores the selected saved preview and the assembly display");

   var generatedId=id(generated);
   list.SelectedItem=list.Items.Cast<object>().Single(row=>id(row)==generatedId);edit.PerformClick();Pump(70);
   editor=openEditor();
   Check(editor!=null&&editor.Text=="Edit fastener"&&Equals(Prop(editor,"ParentPointId"),id(auto[0]))&&
    Equals(Prop(editor,"ChildPointId"),id(auto[1])),"editing preselects both stored endpoints");
   ((TextBox)Named(editor,"FastenerName")).Text="Renamed generated fastener";
   ((Button)Named(editor,"FastenerSave")).PerformClick();Pump(120);
   var edited=savedRows().Single(row=>id(row)==generatedId);
   Check(openEditor()==null&&savedRows().Length==before+2&&Equals(Field(edited,"Name"),"Renamed generated fastener")&&
    Equals(Field(edited,"GeneratedSource"),"auto_connect")&&Equals(Field(edited,"GeneratedKey"),"fixture-key")&&
    Equals(Field(edited,"GeneratedHash"),"fixture-hash")&&(bool)Field(edited,"UserEdited")&&
    ((double[])Field(edited,"SupportPosition")).SequenceEqual(support)&&((double[])Field(edited,"Normal")).SequenceEqual(normal),
    "editing preserves the saved ID and generated metadata and marks the connection user edited");

   add.PerformClick();Pump(80);Check(openEditor()!=null,"the editor can reopen after Edit");
   var other=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly),0,0,0);
   try{
    Check(other!=null&&app.IsSame(other,model)!=(int)swObjectEquality.swObjectSame,"opened another owned assembly for the editor context check");
    Pump(450);
    Check(openEditor()==null&&Field(workflow,"savedAttachmentPreview")==null&&view.DisplayMode==display&&savedRows().Length==before+2,
     "switching assemblies closes the editor, releases preview state and leaves the saved rows intact");
   }finally{
    if(other!=null)app.CloseDoc(other.GetTitle());int error=0;app.ActivateDoc3(model.GetTitle(),false,0,ref error);Pump(80);
   }
  }finally{
   var editor=openEditor();if(editor!=null)editor.Close();
   File.WriteAllBytes(path,original);Call(workflow,"ReloadProject");inspector.SelectedTab=priorTab;
  }
 }
 static string SavedAttachmentMode(object project,string path,object component){
  var saved=ReadAttachmentProject(project,path);
  return (string)Field(((IList)Field(saved,"Components")).Cast<object>().Single(c=>Equals(Field(c,"Id"),Field(component,"Id"))),"FrameAttachment");
 }
 static void CheckFrameAttachments(Control panel,ModelDoc2 model){
  var workflow=(Control)Field(panel,"components");var project=Prop(workflow,"CurrentProject");
  var path=(string)Prop(project,"FilePath");var original=File.ReadAllBytes(path);
  var inspector=(TabControl)Named(workflow,"JointInspector");var priorTab=inspector.SelectedTab;
  var fasteners=inspector.TabPages.Cast<TabPage>().Single(p=>p.Text=="Fasteners");
  var opener=All(fasteners).OfType<Button>().Single(b=>b.Text.StartsWith("Frame attachments",StringComparison.Ordinal));
  var savedConnections=(ListBox)Named(workflow,"MountConnections");
  var configuration=model.ConfigurationManager.ActiveConfiguration.Name;
  var frame=((IList)Field(project,"Components")).Cast<object>().Single(c=>(string)Field(c,"Template")=="calibrated_frame");
  AssignChecklistFixture(project,frame,configuration);
  var first=ChecklistGroup(project,"Matched fixture alpha","accessory",configuration);
  SetField(first,"MassPolicy","exclude");
  var twin=ChecklistGroup(project,"Matched fixture seat","accessory",configuration);
  var chosen=ChecklistGroup(project,"Matched fixture seat","accessory",configuration);
  var plate=ChecklistGroup(project,"Matched fixture z plate","panel_floor",configuration);
  SetField(plate,"Template","panel");
  var bolted=ChecklistGroup(project,"Bolted fixture panel","panel_floor",configuration);
  SetField(bolted,"Template","panel");
  var bolt=ChecklistFastener(project,frame,bolted,true);
  SetField(bolt,"Name","Fixture plate bolt");
  const string separate="Separate component",fixedMode="Fixed to frame",welded="Weld to frame";
  Form window=null;
  try{
   Call(workflow,"Save");Call(workflow,"RefreshLists");inspector.SelectedTab=fasteners;Pump(50);
   savedConnections.SelectedItem=bolt;
   window=OpenFrameAttachments(opener);
   var rows=(ListView)Named(window,"AttachmentChecklistRows");var search=(TextBox)Named(window,"AttachmentChecklistSearch");
   var filter=(ComboBox)Named(window,"AttachmentChecklistFilter");var mode=(ComboBox)Named(window,"FrameAttachmentMode");
   var save=(Button)Named(window,"FrameAttachmentSave");
   var feedback=Named(window,"FrameAttachmentFeedback");
   Check(!window.Modal&&filter.Text=="Needs attention"&&rows.Items.Count==4&&rows.SelectedItems[0]==AttachmentItem(rows,first),
    "Frame attachments opens modeless on Needs attention when the selected fastener belongs to a completed group");
   Check(ReferenceEquals(OpenFrameAttachments(opener),window)&&!Application.OpenForms.Cast<Form>().Any(f=>f.Text=="Frame attachment"||f.Text=="Attachment checklist"),
    "the toolbar reuses a single frame attachments window");
   search.Text="MATCHED fixture";
   Check(rows.Items.Count==4&&rows.Items.Cast<ListViewItem>().All(i=>i.SubItems[1].Text=="Unjoined"),"the name search shows unjoined fixture groups");
   Check(save.Text.Replace("&","").StartsWith("Save all",StringComparison.OrdinalIgnoreCase)&&!save.Enabled,
    "the batch save starts disabled with no pending changes");
   Func<object,bool> pending=component=>AttachmentItem(rows,component).SubItems[1].Text.StartsWith("Pending",StringComparison.OrdinalIgnoreCase);
   var beforeValidation=File.ReadAllBytes(path);
   SelectAttachment(rows,chosen);
   Check(mode.Items.Cast<object>().Select(mode.GetItemText).SequenceEqual(new[]{separate,fixedMode}),
    "a static accessory offers separate and fixed modes");
   ChooseAttachmentMode(mode,fixedMode);
   SelectAttachment(rows,twin);
   Check(pending(chosen)&&!pending(twin)&&mode.GetItemText(mode.SelectedItem)==separate&&save.Enabled,
    "a draft marks the correct duplicate-named group and Save all remains available on a clean row");
   SelectAttachment(rows,first);
   ChooseAttachmentMode(mode,fixedMode);save.PerformClick();Pump(50);
   Check(File.ReadAllBytes(path).SequenceEqual(beforeValidation)&&feedback.Text.Contains("require CAD mass")&&
    feedback.Text.Contains((string)Field(first,"Name"))&&pending(first)&&pending(chosen)&&save.Enabled,
    "an invalid attachment reports its group and keeps the entire batch and saved project intact");
   SelectAttachment(rows,first);ChooseAttachmentMode(mode,separate);
   Check(!pending(first)&&pending(chosen)&&save.Enabled,"returning a group to its saved value clears its draft only");
   SelectAttachment(rows,plate);
   Check(mode.Items.Cast<object>().Select(mode.GetItemText).SequenceEqual(new[]{separate,fixedMode,welded}),
    "a panel offers separate, fixed, and welded modes inline");
   ChooseAttachmentMode(mode,welded);SelectAttachment(rows,chosen);
   Check(mode.GetItemText(mode.SelectedItem)==fixedMode&&pending(plate),"switching rows restores each group's pending mode");
   filter.SelectedItem="All";
   SelectAttachment(rows,plate);
   Check(mode.GetItemText(mode.SelectedItem)==welded&&pending(chosen),"changing filters preserves pending modes");
   filter.SelectedItem="Needs attention";
   search.Text="No matching fixture name";
   Check(rows.Items.Count==0&&save.Enabled&&File.ReadAllBytes(path).SequenceEqual(beforeValidation),
    "search can hide all pending rows while Save all remains available");
   save.PerformClick();Pump(50);
   Check(SavedAttachmentMode(project,path,chosen)=="fixed"&&SavedAttachmentMode(project,path,plate)=="welded"&&
    SavedAttachmentMode(project,path,twin)==null&&SavedAttachmentMode(project,path,first)==null&&!save.Enabled,
    "one Save all persists both pending modes by group ID and leaves other groups alone");
   Check(feedback.Text.Contains("Saved 2 attachment changes.")&&search.Text=="No matching fixture name"&&filter.Text=="Needs attention",
    "a completed batch reports the saved count and keeps the current search and filter");
   search.Text="MATCHED fixture";
   Check(rows.Items.Count==3&&AttachmentItem(rows,plate).SubItems[1].Text=="Review welds",
    "a newly welded group needs approval while the saved fixed group leaves Needs attention");
   var savedGroups=((IList)Field(ReadAttachmentProject(project,path),"Components")).Cast<object>().ToArray();
   Func<object,object> savedGroup=source=>savedGroups.Single(candidate=>Equals(Field(candidate,"Id"),Field(source,"Id")));
   Check(Equals(Field(savedGroup(plate),"WeldReviewFingerprint"),"review-required")&&
    Field(savedGroup(chosen),"WeldReviewFingerprint")==null&&Field(savedGroup(twin),"WeldReviewFingerprint")==null,
    "the weld review requirement is persisted only for the newly welded group");
   filter.SelectedItem="All";SelectAttachment(rows,plate);
   Check(rows.Items.Count==4&&AttachmentItem(rows,chosen).SubItems[1].Text==fixedMode&&
    AttachmentItem(rows,plate).SubItems[1].Text=="Review welds"&&mode.GetItemText(mode.SelectedItem)==welded,
    "All includes both saved groups and shows their committed attachment modes");

   search.Text="Bolted fixture";
   Check(rows.Items.Count==1&&AttachmentItem(rows,bolted).SubItems[1].Text=="Saved fasteners","All includes the attached panel and its saved fastener status");
   Func<string> boltLabel=()=>savedConnections.GetItemText(savedConnections.Items.Cast<object>()
    .Single(connection=>Equals(Field(connection,"Id"),Field(bolt,"Id"))));
   SelectAttachment(rows,bolted);ChooseAttachmentMode(mode,fixedMode);save.PerformClick();Pump(50);
   Check(AttachmentItem(rows,bolted).SubItems[1].Text==fixedMode&&boltLabel().Contains("inactive"),
    "fixing the panel keeps its saved fastener inactive");
   ChooseAttachmentMode(mode,separate);save.PerformClick();Pump(50);
   var restored=ReadAttachmentProject(project,path);
   Check(AttachmentItem(rows,bolted).SubItems[1].Text=="Saved fasteners"&&!boltLabel().Contains("inactive")&&
    ((IList)Field(restored,"Connections")).Cast<object>().Any(connection=>Equals(Field(connection,"Id"),Field(bolt,"Id"))),
    "marking the panel separate reactivates its original saved fastener");

   var dependentBolt=ChecklistFastener(project,twin,bolted,true);
   SetField(dependentBolt,"Name","Fixture dependent bolt");
   Call(workflow,"Save");Call(workflow,"RefreshLists");
   search.Clear();SelectAttachment(rows,twin);ChooseAttachmentMode(mode,fixedMode);
   var beforeDependentBatch=File.ReadAllBytes(path);
   save.PerformClick();Pump(50);
   Check(File.ReadAllBytes(path).SequenceEqual(beforeDependentBatch)&&feedback.Text.Contains("Reassign")&&pending(twin),
    "an active child fastener blocks fixing only its parent");
   SelectAttachment(rows,bolted);ChooseAttachmentMode(mode,fixedMode);
   save.PerformClick();Pump(50);
   Check(SavedAttachmentMode(project,path,twin)=="fixed"&&SavedAttachmentMode(project,path,bolted)=="fixed"&&
    boltLabel().Contains("inactive"),
    "fixing both ends in one batch validates the final attachment modes");
   SelectAttachment(rows,bolted);ChooseAttachmentMode(mode,separate);
   var beforeReactivation=File.ReadAllBytes(path);
   save.PerformClick();Pump(50);
   Check(File.ReadAllBytes(path).SequenceEqual(beforeReactivation)&&feedback.Text.Contains("Fixture dependent bolt")&&pending(bolted),
    "bringing back a child fastener requires a separate parent");
   SelectAttachment(rows,twin);ChooseAttachmentMode(mode,separate);
   save.PerformClick();Pump(50);
   Check(SavedAttachmentMode(project,path,twin)==null&&SavedAttachmentMode(project,path,bolted)==null&&!boltLabel().Contains("inactive"),
    "returning both groups to Separate restores the existing fasteners");

   var beforeDraft=File.ReadAllBytes(path);
   SelectAttachment(rows,bolted);ChooseAttachmentMode(mode,fixedMode);
   SelectAttachment(rows,plate);ChooseAttachmentMode(mode,separate);
   window.Close();
   Check(File.ReadAllBytes(path).SequenceEqual(beforeDraft),"closing Frame attachments discards all pending choices");

   const string alternateName="FrameAttachmentFixtureAlternate";
   model.ConfigurationManager.AddConfiguration2(alternateName,"","",(int)swConfigurationOptions2_e.swConfigOption_DontActivate,"","",false);
   var available=(model.GetConfigurationNames() as Array??new string[0]).Cast<string>().ToArray();
   Check(available.Contains(alternateName),"created an alternate configuration in the owned assembly (available: "+string.Join(", ",available)+")");
   if(model.ConfigurationManager.ActiveConfiguration.Name!=configuration)model.ShowConfiguration2(configuration);
   Check(model.ConfigurationManager.ActiveConfiguration.Name==configuration,"opened the original fixture configuration");
   window=OpenFrameAttachments(opener);
   rows=(ListView)Named(window,"AttachmentChecklistRows");mode=(ComboBox)Named(window,"FrameAttachmentMode");
   SelectAttachment(rows,twin);ChooseAttachmentMode(mode,fixedMode);
   model.ShowConfiguration2(alternateName);
   Check(model.ConfigurationManager.ActiveConfiguration.Name==alternateName,"activated the alternate fixture configuration");
   Pump(500);
   Check(window.IsDisposed&&File.ReadAllBytes(path).SequenceEqual(beforeDraft),"changing configuration closes the editor and discards its stale draft");
   model.ShowConfiguration2(configuration);
   Check(model.ConfigurationManager.ActiveConfiguration.Name==configuration,"restored the original fixture configuration");
   window=OpenFrameAttachments(opener);
   rows=(ListView)Named(window,"AttachmentChecklistRows");mode=(ComboBox)Named(window,"FrameAttachmentMode");
   SelectAttachment(rows,twin);ChooseAttachmentMode(mode,fixedMode);
   var replacement=Fresh(model.GetPathName(),"attachment-switch-project");
   var replacementPath=(string)Prop(replacement,"FilePath");var replacementBytes=File.ReadAllBytes(replacementPath);
   Call(workflow,"SwitchProject",replacement);Pump(500);
   Check(window.IsDisposed&&File.ReadAllBytes(path).SequenceEqual(beforeDraft)&&File.ReadAllBytes(replacementPath).SequenceEqual(replacementBytes),
    "switching projects closes Frame attachments without saving the stale choice to either project");
  }finally{
   if(window!=null&&!window.IsDisposed)window.Close();
   if(model.ConfigurationManager.ActiveConfiguration.Name!=configuration)model.ShowConfiguration2(configuration);
   File.WriteAllBytes(path,original);
   if((string)Prop(Prop(workflow,"CurrentProject"),"FilePath")!=path)
    Call(workflow,"SwitchProject",ReadAttachmentProject(project,path));
   else Call(workflow,"ReloadProject");
   inspector.SelectedTab=priorTab;
  }
 }
 static void CheckHardpointMirroring(Control panel){
  var workflow=Field(panel,"components");var project=Prop(workflow,"CurrentProject");var workspace=Field(project,"JointWorkspace");
  var bindings=(IList)Field(workspace,"Bindings");var anchors=(IList)Field(project,"Anchors");
  var components=((IList)Field(project,"Components")).Cast<object>().ToArray();
  foreach(var request in new[]{"FR.hub","FR.hub_axis","FL.hub_axis","FR.shock_top"}){
   var role=request.EndsWith("shock_top")?"fr_spring_damper":request.Substring(0,2).ToLowerInvariant()+"_wheel";
   var owner=Field(components.Single(c=>(string)Field(c,"MvpRole")==role),"Id");
   var anchor=New("Preparation.MountAnchor");SetField(anchor,"ComponentId",owner);SetField(anchor,"Status","resolved");
   SetField(anchor,"Position",new double[]{-.6,1,.3});anchors.Add(anchor);
   var binding=New("Preparation.HardpointBinding");SetField(binding,"Request",request);SetField(binding,"ComponentId",owner);
   SetField(binding,"AnchorId",Field(anchor,"Id"));bindings.Add(binding);
  }
  Call(workflow,"Save");Call(workflow,"RefreshLists");
  var joints=Named(panel,"JointWorkspace");var rows=(ListBox)Named(joints,"JointRequests");
  rows.SelectedItem=rows.Items.Cast<object>().Single(r=>r.ToString().StartsWith("FL shock top |"));
  rows.TopIndex=rows.SelectedIndex-1;
  var scrollTop=rows.TopIndex;
  var mirror=(Button)Field(joints,"mirrorAction");
  Check(mirror.Visible,"an empty hardpoint offers to mirror a captured opposite point");
  mirror.PerformClick();Pump(40);
  Check(rows.SelectedItem.ToString()=="FL shock top | mirrored"&&Named(joints,"JointDetail").Text.Contains("Mirrored from FR shock top")&&rows.TopIndex==scrollTop,
   "single-row mirroring shows its source and keeps the visible list rows");
  ((Button)Named(joints,"MirrorHardpointsRightToLeft")).PerformClick();Pump(40);
  Call(workflow,"ReloadProject");
  var saved=(IList)Field(Field(Prop(workflow,"CurrentProject"),"JointWorkspace"),"Bindings");
  var hub=saved.Cast<object>().Single(b=>(string)Field(b,"Request")=="FL.hub");
  var axis=saved.Cast<object>().Single(b=>(string)Field(b,"Request")=="FL.hub_axis");
  Check((string)Field(hub,"MirrorRequest")=="FR.hub"&&Field(hub,"AnchorId")==null&&
   Field(axis,"MirrorRequest")==null&&Field(axis,"AnchorId")!=null,"batch mirroring persists links and preserves direct captures");
  ((Button)Field(joints,"removeMirrorAction")).PerformClick();Pump(40);
  Check(rows.SelectedItem.ToString()=="FL shock top | needs CAD"&&rows.TopIndex==scrollTop,
   "removing a mirrored point restores the empty row without moving the list");
 }
 static void CheckHalfshaftMirroring(Control panel){
  var workflow=Field(panel,"components");var project=Prop(workflow,"CurrentProject");
  SetField(project,"Driveline",null);
  var components=(IList)Field(project,"Components");var owners=new Dictionary<string,string>();
  foreach(var corner in new[]{"fl","fr","rl","rr"}){
   var component=New("Preparation.ComponentDefinition");var role=corner+"_halfshaft";
   SetField(component,"Name",corner.ToUpperInvariant()+" halfshaft");SetField(component,"MvpRole",role);
   owners.Add(corner,(string)Field(component,"Id"));components.Add(component);
  }
  var workspace=Field(project,"JointWorkspace");var bindings=(IList)Field(workspace,"Bindings");var anchors=(IList)Field(project,"Anchors");
  foreach(var side in new[]{new[]{"fl","inner_joint"},new[]{"fl","outer_joint"},new[]{"rr","outer_joint"}}){
   var owner=owners[side[0]];
   var anchor=New("Preparation.MountAnchor");SetField(anchor,"ComponentId",owner);SetField(anchor,"Status","resolved");
   SetField(anchor,"Position",new double[]{.3,1,.3});anchors.Add(anchor);
   var binding=New("Preparation.HardpointBinding");SetField(binding,"Request",owner+"."+side[1]);SetField(binding,"ComponentId",owner);
   SetField(binding,"AnchorId",Field(anchor,"Id"));bindings.Add(binding);
  }
  Call(workflow,"Save");Call(workflow,"RefreshLists");
  var joints=Named(panel,"JointWorkspace");var rows=(ListBox)Named(panel,"JointRequests");
  var mirror=(Button)Field(joints,"mirrorAction");
  rows.SelectedItem=rows.Items.Cast<object>().Single(r=>r.ToString()=="RR halfshaft inner joint | needs CAD");
  Check(!mirror.Visible,"a front endpoint cannot supply an unmatched rear halfshaft endpoint");
  rows.SelectedItem=rows.Items.Cast<object>().Single(r=>r.ToString()=="FR halfshaft inner joint | needs CAD");
  var detail=Named(joints,"JointDetail");
  Check(mirror.Visible&&detail.Text.Contains("FL halfshaft inner joint"),"a halfshaft inner joint offers to mirror the matching endpoint");
  mirror.PerformClick();Pump(40);
  Check(rows.SelectedItem.ToString()=="FR halfshaft inner joint | mirrored","the halfshaft mirror uses the existing per-row action");
  var fromLeft=(Button)Named(joints,"MirrorHardpointsLeftToRight");var fromRight=(Button)Named(joints,"MirrorHardpointsRightToLeft");
  Check(fromLeft.Enabled&&fromRight.Enabled,"both batch directions use the shaft's corner rather than its component ID");
  fromLeft.PerformClick();fromRight.PerformClick();Pump(40);Call(workflow,"ReloadProject");
  var saved=((IList)Field(Field(Prop(workflow,"CurrentProject"),"JointWorkspace"),"Bindings")).Cast<object>().ToDictionary(b=>(string)Field(b,"Request"));
  Check((string)Field(saved[owners["fr"]+".inner_joint"],"MirrorRequest")==owners["fl"]+".inner_joint"&&
   (string)Field(saved[owners["fr"]+".outer_joint"],"MirrorRequest")==owners["fl"]+".outer_joint"&&
   (string)Field(saved[owners["rl"]+".outer_joint"],"MirrorRequest")==owners["rr"]+".outer_joint"&&
   Field(saved[owners["rr"]+".outer_joint"],"AnchorId")!=null,"batch mirroring saves matching halfshaft links and preserves the direct capture");
 }
 static void CheckSketchPointTools(Control panel,ISldWorks app,ModelDoc2 model){
  const int sketches=(int)swUserPreferenceToggle_e.swDisplaySketches;
  const int shadedEdges=(int)swViewDisplayMode_e.swViewDisplayMode_ShadedWithEdges;
  int error=0,warning=0;
  var part=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
  part.SketchManager.Insert3DSketch(true);
  var partPoint=part.SketchManager.CreatePoint(.018,.027,.032);
  var partLine=(SketchLine)part.SketchManager.CreateLine(.01,.03,.04,.02,.05,.04);
  var partEnd=(SketchPoint)partLine.GetEndPoint2();
  part.SketchManager.Insert3DSketch(true);
  var partSketch=(Feature)part.FirstFeature();
  while(partSketch!=null&&partSketch.GetTypeName2()!="3DProfileFeature")partSketch=(Feature)partSketch.GetNextFeature();
  part.ClearSelection2(true);partSketch.Select2(false,0);part.UnblankSketch();part.ClearSelection2(true);
  var partPath=Path.Combine(output,"sketch-point-component.SLDPRT");
  Check(part.Extension.SaveAs(partPath,0,1,null,ref error,ref warning),"save the owned component sketch fixture");
  app.ActivateDoc3(model.GetTitle(),false,0,ref error);
  var component=((AssemblyDoc)model).AddComponent5(partPath,0,"",false,"",0,0,0);
  Check(component!=null,"insert the visible component sketch");
  model.ClearSelection2(true);component.Select4(false,null,false);((AssemblyDoc)model).UnfixComponent();model.ClearSelection2(true);
  var math=(MathUtility)app.GetMathUtility();
  component.Transform2=(MathTransform)math.CreateTransform(new double[]{1,0,0,0,1,0,0,0,1,.12,0,0,1,0,0,0});
  var view=(ModelView)model.ActiveView;
  var extension=model.Extension;
  model.SketchManager.Insert3DSketch(true);
  var point=model.SketchManager.CreatePoint(.05,.015,0);
  var line=(SketchLine)model.SketchManager.CreateLine(-.05,0,0,.05,0,0);
  var second=(SketchLine)model.SketchManager.CreateLine(.05,0,0,.07,-.018,0);
  ((SketchSegment)second).ConstructionGeometry=true;
  if(app.IsSame(line.GetEndPoint2(),second.GetStartPoint2())!=(int)swObjectEquality.swObjectSame)
   model.SketchManager.ActiveSketch.RelationManager.AddRelation(new[]{line.GetEndPoint2(),second.GetStartPoint2()},(int)swConstraintType_e.swConstraintType_MERGEPOINTS);
  Check(app.IsSame(line.GetEndPoint2(),second.GetStartPoint2())==(int)swObjectEquality.swObjectSame,"the sketch fixture shares one persistent endpoint between two lines");
  var lineEnd=(SketchPoint)line.GetStartPoint2();
  var circle=(SketchArc)model.SketchManager.CreateCircleByRadius(0,.05,0,.015);
  var centre=(SketchPoint)circle.GetCenterPoint2();
  model.SketchManager.Insert3DSketch(true);
  var feature=(Feature)model.FirstFeature();
  while(feature!=null&&feature.GetTypeName2()!="3DProfileFeature")feature=(Feature)feature.GetNextFeature();
  model.ClearSelection2(true);feature.Select2(false,0);model.UnblankSketch();model.ClearSelection2(true);
  extension.SetUserPreferenceToggle(sketches,0,true);
  model.ShowNamedView2("*Front",(int)swStandardViews_e.swFrontView);model.ViewZoomtofit2();view.DisplayMode=shadedEdges;
  Check(extension.GetUserPreferenceToggle(sketches,0)&&view.DisplayMode==shadedEdges,"the fixture starts with sketches and shaded edges shown");
  var tools=Field(Field(panel,"components"),"sketchPointTools");
  Call(Named(panel,"ShowSketchPoints"),"OnClick",EventArgs.Empty);Pump(110);
  Check(!(bool)Prop(tools,"Showing")&&view.DisplayMode==shadedEdges&&extension.GetUserPreferenceToggle(sketches,0),
   "an out-of-process workspace preserves the native display when it cannot draw synchronized markers");
  Call(tools,"ReadMarkers");SetField(tools,"stamp",model.GetUpdateStamp());
  var markers=(IList)Field(tools,"markers");
  var baseMarkers=markers.Cast<object>().Where(m=>(bool)Call(tools,"IsIncluded",m)).ToArray();
  Check(baseMarkers.Length==3,"the default view includes standalone points and circle centres");
  Check(markers.Count==8,"line endpoints include the construction line and the shared endpoint appears once");
  var marker=baseMarkers.Single(m=>((double[])Field(m,"Position"))[0]==point.X);
  var partMarker=baseMarkers.Single(m=>Math.Abs(((double[])Field(m,"Position"))[0]-.138)<1e-8);
  Check(Math.Abs(((double[])Field(partMarker,"Position"))[1]-partPoint.Y)<1e-8,"a component sketch point uses its assembly placement");
  app.SetSelectionFilter((int)swSelectType_e.swSelFACES,true);app.SetApplySelectionFilter(false);
  var oldFilters=((int[])app.GetSelectionFilters()).OrderBy(x=>x).ToArray();
  Call(Named(panel,"SelectSketchPointsOnly"),"OnClick",EventArgs.Empty);Pump(70);
  Check(app.GetApplySelectionFilter()&&((int[])app.GetSelectionFilters()).OrderBy(x=>x).SequenceEqual(new[]{11,25}),
   "point-only picking applies the native sketch-point filters");
  Call(tools,"Pick",marker,false);
  var selections=(SelectionMgr)model.SelectionManager;
  Check(selections.GetSelectedObjectCount2(-1)==1&&app.IsSame(selections.GetSelectedObject6(1,-1),point)==(int)swObjectEquality.swObjectSame,
   "picking a captured marker selects the original SolidWorks sketch point");
  var centreMarker=baseMarkers.Single(m=>((double[])Field(m,"Position"))[1]==centre.Y);
  Call(tools,"Pick",centreMarker,true);
  Check(selections.GetSelectedObjectCount2(-1)==2&&app.IsSame(selections.GetSelectedObject6(2,-1),centre)==(int)swObjectEquality.swObjectSame,
   "adding a centre selects the original circular sketch point");
  Call(tools,"Pick",partMarker,false);
  Check(selections.GetSelectedObjectCount2(-1)==1&&app.IsSame(selections.GetSelectedObjectsComponent4(1,-1),component)==(int)swObjectEquality.swObjectSame,
   "a component marker selects the point in its owning instance");
  var endpoints=(CheckBox)Named(panel,"IncludeLineEndpoints");
  Call(endpoints,"OnClick",EventArgs.Empty);
  Check(endpoints.Checked&&markers.Cast<object>().All(m=>(bool)Call(tools,"IsIncluded",m)),"the checkbox includes all collected line endpoints");
  var lineMarker=markers.Cast<object>().Single(m=>((double[])Field(m,"Position"))[0]==lineEnd.X);
  Call(tools,"Pick",lineMarker,false);
  Check(selections.GetSelectedObjectCount2(-1)==1&&app.IsSame(selections.GetSelectedObject6(1,-1),lineEnd)==(int)swObjectEquality.swObjectSame,
   "picking an endpoint selects the original sketch point with the point filter enabled");
  var partEndMarker=markers.Cast<object>().Single(m=>Math.Abs(((double[])Field(m,"Position"))[0]-(.12+partEnd.X))<1e-8);
  Check(Math.Abs(((double[])Field(partEndMarker,"Position"))[1]-partEnd.Y)<1e-8,"a component line endpoint uses its assembly placement");
  Call(tools,"Pick",partEndMarker,true);
  Check(selections.GetSelectedObjectCount2(-1)==2&&app.IsSame(selections.GetSelectedObjectsComponent4(2,-1),component)==(int)swObjectEquality.swObjectSame,
   "appending a component endpoint selects its owning instance");
  Check((bool)Call(panel,"Navigate","Components"),"leave Joints with point selection filtering enabled");
  Check(!(bool)Prop(tools,"Showing")&&!(bool)Prop(tools,"Filtering")&&view.DisplayMode==shadedEdges&&extension.GetUserPreferenceToggle(sketches,0),
   "leaving Joints clears the point tools and preserves the native display");
  Check(!app.GetApplySelectionFilter()&&((int[])app.GetSelectionFilters()).OrderBy(x=>x).SequenceEqual(oldFilters),
   "leaving Joints restores the previous selection filters and apply state");
  Check((bool)Call(panel,"Navigate","Joints"),"return to Joints after point picking");
  Call(Named(panel,"SelectSketchPointsOnly"),"OnClick",EventArgs.Empty);Pump(110);
  Check((bool)Prop(tools,"Filtering"),"point selection filtering can run on its own before saving");
  Check(model.Save3(1,ref error,ref warning),"save the isolated assembly with point filtering");Pump(140);
  Check(!(bool)Prop(tools,"Filtering")&&!app.GetApplySelectionFilter()&&((int[])app.GetSelectionFilters()).OrderBy(x=>x).SequenceEqual(oldFilters),
   "saving a native document restores the previous selection filters");
  CheckMountPointBatchCapture(panel,app,model,new[]{point,centre,lineEnd,(SketchPoint)second.GetEndPoint2()},circle,line);
 }
 static void CheckMountPointBatchCapture(Control panel,ISldWorks app,ModelDoc2 model,SketchPoint[] points,SketchArc circle,SketchLine line){
  var workflow=Field(panel,"components");var project=Prop(workflow,"CurrentProject");
  var path=(string)Prop(project,"FilePath");var original=File.ReadAllBytes(path);
  var inspector=(TabControl)Named(panel,"JointInspector");var previous=inspector.SelectedTab;
  var cadPoints=inspector.TabPages.Cast<TabPage>().Single(p=>p.Text=="CAD points");
  var capture=All(cadPoints).OfType<Button>().Single(b=>b.Text.StartsWith("Capture",StringComparison.Ordinal));
  var tank=ChecklistGroup(project,"Fuel Tank fixture","accessory",model.ConfigurationManager.ActiveConfiguration.Name);
  var tankId=(string)Field(tank,"Id");var manager=(SelectionMgr)model.SelectionManager;
  Func<object[]> saved=()=>((IList)Field(ReadAttachmentProject(project,path),"Anchors")).Cast<object>()
   .Where(a=>Equals(Field(a,"ComponentId"),tankId)).ToArray();
  Func<object,double[],bool> at=(anchor,expected)=>((double[])Field(anchor,"Position")).Zip(expected,(a,b)=>Math.Abs(a-b)).Max()<1e-8;
  Func<SketchPoint,double[]> position=point=>new[]{point.X,-point.Z,point.Y};
  Action<SketchPoint[]> select=items=>{
   model.ClearSelection2(true);
   foreach(var point in items)Check(point.Select4(true,manager.CreateSelectData()),"selected a native mounting datum");
  };
  Func<string,string,string,bool> submit=(title,name,modeChoice)=>{
   bool seen=false;Exception dialogError=null;
   using(var timer=new System.Windows.Forms.Timer{Interval=30}){
    timer.Tick+=(s,e)=>{
     var dialog=Application.OpenForms.Cast<Form>().FirstOrDefault(f=>f.Modal&&f.Text.StartsWith("Capture CAD point",StringComparison.Ordinal));
     if(dialog==null)return;
     seen=true;timer.Stop();
     try{
      if(title==null){dialog.Close();return;}
      Check(dialog.Text==title,"capture prompt describes the number of mounting points");
      var selector=All(dialog).OfType<ComboBox>().SingleOrDefault(c=>c.Name=="CadPointCaptureMode");
      if(modeChoice!=null){
       Check(selector!=null&&selector.Text=="Midpoint"&&selector.Items.Cast<object>().Select(selector.GetItemText)
        .SequenceEqual(new[]{"Midpoint","Separate points"}),"two picks offer midpoint and separate points with midpoint as the default");
       if(modeChoice=="Separate points")selector.SelectedItem=selector.Items.Cast<object>().Single(value=>selector.GetItemText(value)==modeChoice);
      }
      else Check(selector==null,"one or several mounting sites need no midpoint choice");
      All(dialog).OfType<TextBox>().Single().Text=name;
      All(dialog).OfType<Button>().Single(b=>b.Text=="Capture").PerformClick();
     }catch(Exception error){dialogError=error;dialog.Close();}
    };
    timer.Start();capture.PerformClick();timer.Stop();
   }
   if(dialogError!=null)throw dialogError;
   return seen;
  };
  try{
   Call(workflow,"Save");Call(workflow,"RefreshLists");inspector.SelectedTab=cadPoints;Call(workflow,"SelectMountOwner",tank);Pump(40);
   select(points);
   Check(manager.GetSelectedObjectCount2(-1)==4,"four assembly sketch points are selected for the Fuel Tank");
   var clone=Path.Combine(output,"mount-api-project.json");File.Copy(path,clone);
   var pin=File.ReadAllBytes(clone);
   var serializer=new System.Web.Script.Serialization.JavaScriptSerializer();
   var pickFixture=serializer.Serialize(points.Select(position).ToArray());
   Check(submit("Capture CAD points","Tank mounts",null),"four mounting sites open one capture prompt");
   Check(Equals(Prop(Prop(workflow,"CurrentProject"),"OpenedRevision"),Prop(ReadAttachmentProject(project,path),"OpenedRevision")),
    "Capture advances the project revision used for the next mount edit");
   var batch=saved();
   Check(batch.Length==4&&batch.Select(a=>(string)Field(a,"Id")).Distinct().Count()==4&&batch.Zip(points,(anchor,point)=>
    (string)Field(anchor,"Kind")=="point"&&((IList)Field(anchor,"References")).Count==1&&at(anchor,position(point))).All(match=>match),
    "the Fuel Tank receives four separate persistent points at the selected positions");

   var api=code.GetType("BeamNG.Cad.Preparation.MountPointCapture",true);
   var begin=api.GetMethod("Begin");
   var config=model.ConfigurationManager.ActiveConfiguration.Name;
   Func<string,object> prepare=configuration=>begin.Invoke(null,new object[]{app,clone,model.GetPathName(),configuration,tankId});
   Action<Action,string> blocked=(action,codePrefix)=>{
    try{action();}catch(TargetInvocationException ex){
     Check(ex.InnerException.Message.StartsWith(codePrefix),"mount capture returns actionable "+codePrefix);return;
    }
    throw new Exception("Expected mount capture to block with "+codePrefix);
   };
   select(points);
   blocked(()=>prepare(config+"-wrong"),"wrong_configuration:");
   var stale=prepare(config);
   var secondDoc=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
   if(secondDoc==null)throw new Exception("Could not open disposable second document");
   try{
    blocked(()=>Call(stale,"Commit","Wrong document",false),"wrong_document:");
    Check(File.ReadAllBytes(clone).SequenceEqual(pin)&&!secondDoc.GetSaveFlag(),"switched document and pinned project receive no mount result");
   }finally{app.CloseDoc(secondDoc.GetTitle());}
   int activation=0;app.ActivateDoc3(model.GetTitle(),false,(int)swRebuildOnActivation_e.swDontRebuildActiveDoc,ref activation);
   select(points);
   var resolutionAnchor=Call(batch[0],"CopyForResolution");
   var occurrence=((object[])((AssemblyDoc)model).GetComponents(false)).Cast<Component2>().First();
   SetField(resolutionAnchor,"ComponentReference",Convert.ToBase64String((byte[])model.Extension.GetPersistReference3(occurrence)));
   SetField(resolutionAnchor,"CoordinateSpace","component");
   var resolver=New("Preparation.MountAnchors",app,model);
   var positionBefore=Field(resolutionAnchor,"Position");var statusBefore=Field(resolutionAnchor,"Status");
   try { Call(resolver,"Update",resolutionAnchor);throw new Exception("Accepted assembly datum as component geometry"); }
   catch(TargetInvocationException ex){Check(ex.GetBaseException().Message.Contains("occurrence"),"assembly datum rejects a false component occurrence");}
   Check(Object.ReferenceEquals(positionBefore,Field(resolutionAnchor,"Position")) && Equals(statusBefore,Field(resolutionAnchor,"Status")) &&
       manager.GetSelectedObjectCount2(-1)==points.Length && File.ReadAllBytes(clone).SequenceEqual(pin),
       "datum rejection preserves geometry, status, current selection and project bytes");
   var staleProject=prepare(config);
   var other=ReadAttachmentProject(project,clone);
   SetField(((IList)Field(other,"Components"))[0],"CustomMassKg",17d);
   Call(other,"Save");
   var changed=File.ReadAllBytes(clone);
   blocked(()=>Call(staleProject,"Commit","Stale mount",false),"stale_project:");
   Check(File.ReadAllBytes(clone).SequenceEqual(changed),"refused capture preserves a concurrent physical input");
   File.WriteAllBytes(clone,pin);
   var plan=prepare(config);var receipt=Call(plan,"Commit","Tank mounts",false);
   var ids=(string[])Prop(receipt,"AnchorIds");
   ((string[])Prop(receipt,"AnchorIds"))[0]="changed-by-client";
   Check(((string[])Prop(receipt,"AnchorIds"))[0]==ids[0],"returned mount receipt retains its anchor identities");
   blocked(()=>Call(plan,"Commit","Duplicate",false),"already_saved:");
   var apiBatch=((IList)Field(ReadAttachmentProject(project,clone),"Anchors")).Cast<object>().Where(a=>ids.Contains((string)Field(a,"Id"))).ToArray();
   Func<object,string> facts=a=>serializer.Serialize(a.GetType().GetFields().Where(f=>f.Name!="Id").OrderBy(f=>f.Name)
    .ToDictionary(f=>f.Name,f=>f.GetValue(a)));
   Check(apiBatch.Length==4&&batch.Select(facts).SequenceEqual(apiBatch.Select(facts)),
    "component.captureMountPoints and the Capture button save the same names, owner, references, positions and units");
   using(var hash=System.Security.Cryptography.SHA256.Create()){
    Func<byte[],string> digest=b=>BitConverter.ToString(hash.ComputeHash(b)).Replace("-","").ToLowerInvariant();
    File.WriteAllText(Path.Combine(output,"mount-capture-receipt.json"),serializer.Serialize(new {version=1,
     operation="component.captureMountPoints",button="capture",configuration=config,component=tankId,
     fixtureSha256=digest(pin),selectionSha256=digest(System.Text.Encoding.UTF8.GetBytes(pickFixture)),apiReceipt=receipt,
     uiAnchorIds=batch.Select(a=>(string)Field(a,"Id")).ToArray(),apiAnchorIds=ids,
     uiFactsSha256=digest(System.Text.Encoding.UTF8.GetBytes(serializer.Serialize(batch.Select(facts).ToArray()))),
     apiFactsSha256=digest(System.Text.Encoding.UTF8.GetBytes(serializer.Serialize(apiBatch.Select(facts).ToArray()))),
     wrongDocument=true,wrongConfiguration=true}));
   }
   select(points.Take(2).ToArray());
   Check(submit("Capture CAD points","Tank midpoint","Midpoint"),"two selected points open the capture mode prompt");
   var midpoint=saved().Last();
   Check(saved().Length==5&&(string)Field(midpoint,"Kind")=="midpoint"&&((IList)Field(midpoint,"References")).Count==2&&
    at(midpoint,position(points[0]).Zip(position(points[1]),(a,b)=>(a+b)/2).ToArray()),"the default two-point mode still captures a midpoint");
   select(points.Skip(2).ToArray());
   Check(submit("Capture CAD points","Additional tank mounts","Separate points"),"the same two-point prompt supports separate sites");
   batch=saved();
   Check(batch.Length==7&&batch.Skip(5).Zip(points.Skip(2),(anchor,point)=>
    (string)Field(anchor,"Kind")=="point"&&at(anchor,position(point))).All(match=>match),"choosing Separate points saves both sites individually");

   model.ClearSelection2(true);
   Check(((SketchSegment)circle).Select4(false,manager.CreateSelectData()),"selected the whole native 3D sketch circle");
   Check(submit("Capture CAD point","Tank circle center",null),"an entire sketch circle opens single-point capture");
   batch=saved();
   Check(batch.Length==8&&at(batch.Last(),position(points[1])),"a selected sketch circle contributes its actual center");

   var beforeInvalid=File.ReadAllBytes(path);
   select(points.Take(1).ToArray());
   Check(((SketchSegment)line).Select4(true,manager.CreateSelectData()),"added an unsupported sketch line to a mounting datum");
   Check(!submit(null,null,null)&&File.ReadAllBytes(path).SequenceEqual(beforeInvalid),"an unsupported pick blocks the prompt and saves none of the selection");

   model.ClearSelection2(true);
   Check(model.Extension.SelectByID2("Right Plane","PLANE",0,0,0,false,0,null,0),"selected the assembly Right Plane");
   const double planeOffset=.064;
   Func<Feature[]> planes=()=>((object[])model.FeatureManager.GetFeatures(true)).OfType<Feature>().Where(f=>f.GetTypeName2()=="RefPlane").ToArray();
   var priorPlanes=new HashSet<string>(planes().Select(f=>f.Name));
   Check(model.FeatureManager.InsertRefPlane((int)swRefPlaneReferenceConstraints_e.swRefPlaneReferenceConstraint_Distance,planeOffset,0,0,0,0)!=null,
    "created an offset plane for planar fuel tank datums");
   var plane=planes().Single(f=>!priorPlanes.Contains(f.Name));
   model.ClearSelection2(true);
   Check(model.Extension.SelectByID2(plane.Name,"PLANE",0,0,0,false,0,null,0)&&
    manager.GetSelectedObjectType3(1,-1)==(int)swSelectType_e.swSelDATUMPLANES,"selected the new offset plane as a native planar sketch support");
   model.SketchManager.InsertSketch(true);
   var planar=model.SketchManager.ActiveSketch??model.IGetActiveSketch2();
   Check(planar!=null&&!planar.Is3D(),"the offset plane hosts a planar assembly sketch");
   var planarPoint=model.SketchManager.CreatePoint(.011,.057,0);
   var planarCircles=new[]{(SketchArc)model.SketchManager.CreateCircleByRadius(.022,.031,0,.004),
    (SketchArc)model.SketchManager.CreateCircleByRadius(.052,.031,0,.004),
    (SketchArc)model.SketchManager.CreateCircleByRadius(.022,.071,0,.004)};
   model.SketchManager.InsertSketch(true);model.ClearSelection2(true);
   ((Feature)planar).Select2(false,0);model.UnblankSketch();model.ClearSelection2(true);
   var sketchToModel=planar.ModelToSketchTransform.IInverse();var math=(MathUtility)app.GetMathUtility();
   Func<SketchPoint,double[]> planarPosition=point=>{
    var p=(MathPoint)math.CreatePoint(new[]{point.X,point.Y,point.Z});
    var xyz=(double[])((MathPoint)p.MultiplyTransform(sketchToModel)).ArrayData;
    return new[]{xyz[0],-xyz[2],xyz[1]};
   };
   var expected=new[]{planarPoint}.Concat(planarCircles.Select(a=>(SketchPoint)a.GetCenterPoint2())).Select(planarPosition).ToArray();
   Check(expected.All(p=>Math.Abs(Math.Abs(p[0])-planeOffset)<1e-8)&&expected.Select(p=>string.Join(",",p)).Distinct().Count()==4,
    "the planar fixture has four distinct sites on a translated plane");
   select(new[]{planarPoint});
   foreach(var arc in planarCircles)Check(((SketchSegment)arc).Select4(true,manager.CreateSelectData()),"selected a planar sketch circle");
   Check(submit("Capture CAD points","Planar tank mounts",null),"planar sketch point and whole circles open one capture prompt");
   batch=saved();
   Check(batch.Length==12&&batch.Skip(8).Zip(expected,at).All(match=>match),
    "planar sketch points and circle centers use the transformed mounting positions");
  }finally{
   model.ClearSelection2(true);File.WriteAllBytes(path,original);Call(workflow,"ReloadProject");inspector.SelectedTab=previous;
  }
 }
 static void ClickMountRow(ListBox list,int index,Keys modifier){
  var bounds=list.GetItemRectangle(index);
  var position=new IntPtr(((bounds.Y+bounds.Height/2)<<16)|(bounds.X+6));
  var original=new byte[256];
  if(!GetKeyboardState(original))throw new Exception("Cannot read the fixture's keyboard state");
  var state=(byte[])original.Clone();
  foreach(var key in new[]{Keys.ShiftKey,Keys.LShiftKey,Keys.RShiftKey,Keys.ControlKey,Keys.LControlKey,Keys.RControlKey})state[(int)key]=0;
  if(modifier!=Keys.None)state[(int)modifier]=128;
  int flags=modifier==Keys.ShiftKey?4:modifier==Keys.ControlKey?8:0;
  try{
   if(!SetKeyboardState(state))throw new Exception("Cannot set the fixture's keyboard state");
   SendMessage(list.Handle,0x0201,new IntPtr(flags|1),position);SendMessage(list.Handle,0x0202,new IntPtr(flags),position);
  }finally{SetKeyboardState(original);}
  Pump(40);
 }
 static void CheckSavedMountPoints(Control panel,ModelDoc2 model){
  var workflow=(Control)Field(panel,"components");var project=Prop(workflow,"CurrentProject");
  var path=(string)Prop(project,"FilePath");var original=File.ReadAllBytes(path);
  var inspector=(TabControl)Named(workflow,"JointInspector");var priorTab=inspector.SelectedTab;
  var page=JointTab(inspector,"CAD points");var list=(ListBox)Named(page,"MountAnchors");
  var edit=(Button)Named(page,"EditMountPoint");var remove=(Button)Named(page,"RemoveMountPoints");
  var configuration=model.ConfigurationManager.ActiveConfiguration.Name;
  var owner=ChecklistGroup(project,"Point selection fixture","accessory",configuration);
  var other=ChecklistGroup(project,"Point selection support","accessory",configuration);
  var first=PreviewAnchor(owner,"First site",new[]{.011,.012,.013},"resolved");
  var middle=PreviewAnchor(owner,"Middle site",new[]{.021,.022,.023},"resolved");
  var last=PreviewAnchor(owner,"Last site",new[]{.031,.032,.033},"resolved");
  var support=PreviewAnchor(other,"Support site",new[]{.041,.042,.043},"resolved");
  var firstCad=new[]{.011,.013,-.012};var middleCad=new[]{.021,.023,-.022};var lastCad=new[]{.031,.033,-.032};
  var firstLink=PreviewConnection("First site fastener",first,support);
  var lastLink=PreviewConnection("Last site fastener",support,last);
  var middleLink=PreviewConnection("Retained fastener",support,middle);
  try{
   foreach(var point in new[]{first,middle,last,support})((IList)Field(project,"Anchors")).Add(point);
   foreach(var link in new[]{firstLink,lastLink,middleLink})((IList)Field(project,"Connections")).Add(link);
   Call(workflow,"Save");Call(workflow,"RefreshLists");Call(workflow,"SelectMountOwner",owner);inspector.SelectedTab=page;Pump(40);
   Check(list.SelectionMode==SelectionMode.MultiExtended&&list.Items.Count==3,"CAD points shows the owner's rows with extended selection");
   list.ClearSelected();
   Check(!edit.Enabled&&!remove.Enabled&&PreviewPointsMatch(workflow),"clearing CAD point selection releases the preview and point actions");
   ClickMountRow(list,0,Keys.None);
   Check(list.SelectedItem==first&&PreviewPointsMatch(workflow,firstCad)&&edit.Enabled&&remove.Enabled,
    "clicking a CAD point previews its saved assembly location and enables editing");
   ClickMountRow(list,2,Keys.ShiftKey);
   Check(list.SelectedItems.Count==3&&PreviewPointsMatch(workflow,firstCad,middleCad,lastCad)&&!edit.Enabled&&remove.Enabled,
    "Shift-click previews the whole point range and disables single-point editing");
   list.ClearSelected();ClickMountRow(list,0,Keys.None);ClickMountRow(list,2,Keys.ControlKey);
   Check(list.SelectedItems.Cast<object>().SequenceEqual(new[]{first,last})&&PreviewPointsMatch(workflow,firstCad,lastCad),
    "Ctrl-click previews noncontiguous CAD points");
   Call(workflow,"RefreshLists");Pump(40);
   Check(list.SelectedItems.Cast<object>().SequenceEqual(new[]{first,last})&&PreviewPointsMatch(workflow,firstCad,lastCad),
    "refreshing CAD points preserves their selection and markers");
   inspector.SelectedTab=JointTab(inspector,"Joints");Pump(40);
   Check(Field(workflow,"savedAttachmentPreview")==null,"leaving CAD points releases the saved point renderer");
   inspector.SelectedTab=page;Pump(40);
   remove.PerformClick();Pump(40);
   var saved=ReadAttachmentProject(project,path);
   var savedPoints=((IList)Field(saved,"Anchors")).Cast<object>().Select(point=>Field(point,"Id")).ToArray();
   var savedLinks=((IList)Field(saved,"Connections")).Cast<object>().Select(link=>Field(link,"Id")).ToArray();
   Check(!savedPoints.Contains(Field(first,"Id"))&&!savedPoints.Contains(Field(last,"Id"))&&
    savedPoints.Contains(Field(middle,"Id"))&&savedPoints.Contains(Field(support,"Id"))&&
    !savedLinks.Contains(Field(firstLink,"Id"))&&!savedLinks.Contains(Field(lastLink,"Id"))&&savedLinks.Contains(Field(middleLink,"Id")),
    "Remove saves deletion of all selected points and their fasteners while retaining unrelated points and connections");
   Check(list.Items.Count==1&&list.SelectedItems.Count==0&&PreviewPointsMatch(workflow),"removing selected CAD points clears their list selection and markers");
  }finally{
   inspector.SelectedTab=priorTab;File.WriteAllBytes(path,original);Call(workflow,"ReloadProject");
  }
 }
 static void CheckDefinitionSetup(Control panel){
  Check((bool)Call(panel,"Navigate","Project"),"workspace opens Project setup");
  Call(panel,"OpenProjectTools");
  var workflow=(Control)Field(panel,"components");
  var link=(LinkLabel)Named(workflow,"OpenJointDefinition");
  var inspector=(TabControl)Named(workflow,"JointInspector");var definition=JointTab(inspector,"Definition");
  Check(link.Visible&&link.TabStop,"Project tools offers a keyboard-accessible link to Definition");
  Call(link,"OnLinkClicked",new LinkLabelLinkClickedEventArgs(link.Links[0]));Pump(70);
  Check((string)Field(panel,"stage")=="Joints"&&inspector.SelectedTab==definition&&definition.Visible,
   "Project tools opens the docked Definition tab directly");
  var mode=(ComboBox)Named(definition,"JointDefinitionMode");
  try{
   var parameters=All(definition).OfType<Button>().Single(b=>b.Text=="Physical parameters");
   Check(DismissCommandDialog(parameters,"Physical template parameters"),"Definition opens the existing physical parameters editor");
   mode.SelectedIndex=1;Call(mode,"OnSelectionChangeCommitted",EventArgs.Empty);Pump(40);
   Call(workflow,"ReloadProject");Pump(40);
   var workspace=Field(Prop(workflow,"CurrentProject"),"JointWorkspace");
   Check((string)Field(workspace,"Mode")=="legacy"&&mode.Text=="Reviewed template definition",
    "the reviewed definition mode persists after reopening the project");
  }finally{
   mode.SelectedIndex=0;Call(mode,"OnSelectionChangeCommitted",EventArgs.Empty);Pump(40);
   inspector.SelectedTab=JointTab(inspector,"Joints");Pump(40);
  }
 }
 static void CheckAutoConnectCancellation(Control panel){
  var workflow=(Control)Field(panel,"components");var project=Prop(workflow,"CurrentProject");
  var inspector=(TabControl)Named(workflow,"JointInspector");var priorTab=inspector.SelectedTab;
  var fasteners=JointTab(inspector,"Fasteners");var command=(Button)Named(fasteners,"AutoConnectFasteners");
  var document=(string)Prop(project,"FilePath");var original=File.ReadAllBytes(document);
  var json=new System.Web.Script.Serialization.JavaScriptSerializer {MaxJsonLength=int.MaxValue};
  Func<string> savedFasteners=()=>{
   var data=(Dictionary<string,object>)json.DeserializeObject(File.ReadAllText(document));
   return json.Serialize(new[]{data["Anchors"],data["Connections"]});
  };
  try{
   var groups=((IList)Field(project,"Components")).Cast<object>().Take(2).ToArray();
   ChecklistFastener(project,groups[0],groups[1],true);Call(workflow,"Save");Call(workflow,"RefreshLists");
   var saved=savedFasteners();
   inspector.SelectedTab=fasteners;Pump(40);
   Check(DismissCommandDialog(command,"Auto-connect"),"the Fasteners button opens Auto-connect settings");
   Check(savedFasteners()==saved,"cancelling Auto-connect preserves the saved anchors and fasteners");
  }finally{
   inspector.SelectedTab=priorTab;File.WriteAllBytes(document,original);Call(workflow,"ReloadProject");Pump(40);
  }
 }
 static void CheckAutoConnectAfterDialog(Control panel){
  var workflow=Field(panel,"components");var project=Prop(workflow,"CurrentProject");
  var connections=((IList)Field(project,"Connections")).Count;
  var previous=System.Threading.SynchronizationContext.Current;
  using(var cancel=new System.Threading.CancellationTokenSource())
  using(var timer=new System.Windows.Forms.Timer{Interval=30}){
   var closed=false;
   timer.Tick+=(s,e)=>{
    var dialog=Application.OpenForms.Cast<Form>().FirstOrDefault(f=>f.Text.StartsWith("Auto-connect")&&All(f).OfType<Button>().Any(b=>b.Text=="Generate preview"));
    if(dialog==null)return;
    timer.Stop();
    dialog.FormClosed+=(sender,args)=>{
     // Reproduce the native host clearing the dispatcher when its modal loop closes.
     System.Threading.SynchronizationContext.SetSynchronizationContext(null);
     closed=true;
    };
    All(dialog).OfType<Button>().Single(b=>b.Text=="Generate preview").PerformClick();
   };
   SetField(workflow,"cancel",cancel);
   try{
    System.Threading.SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
    timer.Start();
    var task=(System.Threading.Tasks.Task)Call(workflow,"AutoConnect");
    var deadline=DateTime.UtcNow.AddSeconds(45);
    while(!task.IsCompleted&&DateTime.UtcNow<deadline)Pump(25);
    Check(closed&&task.IsCompleted,"Auto-connect settings closed and the worker returned");
    try{task.GetAwaiter().GetResult();throw new Exception("Empty fixture unexpectedly exported geometry");}
    catch(InvalidOperationException error){
     Check(error.Message.Contains("saved configuration"),"Auto-connect refreshes on the UI thread before checking the unassigned CAD ("+error.Message+")");
    }
    var path=(string)Prop(project,"FilePath");
    var saved=project.GetType().GetMethod("Load").Invoke(null,new object[]{path});
    Check(!string.IsNullOrEmpty((string)Field(Field(saved,"JointWorkspace"),"ScanHash"))&&((IList)Field(saved,"Connections")).Count==connections,
     "the scan is saved and no fasteners are applied before the review dialog");
   }finally{
    cancel.Cancel();SetField(workflow,"cancel",null);System.Threading.SynchronizationContext.SetSynchronizationContext(previous);
   }
  }
 }
 static void CheckSteeringWheelSetup(ISldWorks app,ModelDoc2 model,string document){
  const string savedReference="AQID";
  var project=Fresh(document,"steering-wheel-project");
  var path=(string)Prop(project,"FilePath");
  var configuration=model.ConfigurationManager.ActiveConfiguration.Name;
  var rack=((IList)Field(project,"Components")).Cast<object>().Single(c=>Equals(Field(c,"MvpRole"),"steering_rack"));
  var rackId=(string)Field(rack,"Id");
  var seat=ChecklistGroup(project,"Seat","accessory",configuration);SetField(seat,"FrameAttachment","fixed");
  var wheel=ChecklistGroup(project,"Steering Wheel","accessory",configuration);var wheelId=(string)Field(wheel,"Id");
  var reference=((IList)Field(wheel,"Selections"))[0];
  SetField(reference,"Kind","body");SetField(reference,"Reference",savedReference);
  var mismatch=ChecklistGroup(project,"Other configuration wheel","accessory",configuration+" (inactive)");SetField(mismatch,"Method","rigid");
  var welded=ChecklistGroup(project,"Welded accessory","accessory",configuration);SetField(welded,"FrameAttachment","welded");SetField(welded,"Method","rigid");
  var visual=ChecklistGroup(project,"Visual accessory","accessory",configuration);SetField(visual,"Representation","visual_only");SetField(visual,"Method","rigid");
  var moving=ChecklistGroup(project,"Moving accessory","accessory",configuration);SetField(moving,"Method","rigid");
  var member=New("Preparation.MovingMember");SetField(member,"ComponentId",Field(moving,"Id"));
  ((IList)Field(Field(project,"JointWorkspace"),"Members")).Add(member);
  var legacy=ChecklistGroup(project,"Previously configured wheel","accessory",configuration);SetField(legacy,"Representation","visual_only");
  var appearance=New("Preparation.SteeringAppearance");SetField(appearance,"Enabled",true);SetField(legacy,"SteeringAppearance",appearance);
  Call(project,"Save");
  var settings=Settings("steering-wheel-settings");Call(settings,"SelectProject",project);Call(settings,"Save");
  Func<object,object> readGroup=id=>((IList)Field(ReadAttachmentProject(project,path),"Components")).Cast<object>()
   .Single(c=>Equals(Field(c,"Id"),id));
  using(var form=(Form)New("UI.ComponentWorkflow",app,model,settings)){
   Show(form);Call(form,"ShowStage","Joints");Call(form,"SelectSuspensionSetup",rackId);
   var picker=(ComboBox)Named(form,"SteeringWheelGroup");
   var hint=Named(form,"SteeringWheelStatus");
   var axis=(Button)Named(form,"CaptureSteeringAxis");
   var points=(Button)Named(form,"CaptureSteeringPoints");
   var toggle=(Button)Named(form,"ToggleSteeringWheel");
   Func<object,object> pickerItem=group=>picker.Items.Cast<object>().SingleOrDefault(c=>Equals(Field(c,"Id"),Field(group,"Id")));
   var item=pickerItem(wheel);
   Check(picker.Visible&&item!=null&&picker.GetItemText(item)=="Steering Wheel"&&Equals(Field(item,"Method"),"auto")&&
    Field(item,"GeometryDirectory")==null&&pickerItem(seat)!=null,"assigned Auto steering wheel appears alongside a fixed accessory before CAD export");
   Check(new[]{rack,welded,visual,moving}.All(group=>pickerItem(group)==null),
    "the steering picker excludes the rack, welded, visual-only and moving groups without saved animation");
   var beforeSelection=File.ReadAllBytes(path);
   picker.SelectedItem=item;
   Check(!axis.Enabled&&!points.Enabled&&hint.Text.Contains("Bulk method to rigid")&&hint.Text.Contains("Apply component changes")&&
    hint.Text.Contains("Fixed to frame")&&File.ReadAllBytes(path).SequenceEqual(beforeSelection),
    "selecting an Auto wheel explains both setup paths and leaves capture disabled without saving changes");
   picker.SelectedItem=pickerItem(mismatch);
   Check(picker.SelectedItem!=null&&!axis.Enabled&&!points.Enabled,"a rigid wheel saved for a different configuration cannot capture an axis");
   picker.SelectedItem=pickerItem(legacy);
   Check(picker.SelectedItem!=null&&toggle.Visible&&toggle.Enabled&&toggle.Text=="Disable animation"&&!axis.Enabled&&!points.Enabled,
    "an unsupported group with saved animation still offers Disable animation");
   toggle.PerformClick();Pump(40);
   Check(Equals(Field(Field(readGroup(Field(legacy,"Id")),"SteeringAppearance"),"Enabled"),false),
    "disabling the existing animation saves the disabled state");
   picker.SelectedItem=pickerItem(wheel);
   Call(form,"ShowStage","Components");Call(form,"FocusComponent",wheelId);
   var details=(TabControl)Named(form,"ComponentDetails");details.SelectedTab=JointTab(details,"Hull preview");
   var method=(ComboBox)Field(form,"method");method.SelectedItem="rigid";
   ((Button)Named(form,"ApplyComponentChanges")).PerformClick();
   var saved=readGroup(wheelId);var selections=(IList)Field(saved,"Selections");
   Check(Equals(Field(saved,"Method"),"rigid")&&Equals(Field(saved,"CadSourceDocument"),document)&&
    Equals(Field(saved,"Configuration"),configuration)&&selections.Count==1&&Equals(Field(selections[0],"Reference"),savedReference)&&
    ((IList)Field(saved,"BodyIds")).Cast<string>().SequenceEqual(new[]{"fixture-"+wheelId}),
    "applying the rigid method preserves the wheel's saved CAD assignment");
   Call(form,"ShowStage","Joints");Call(form,"SelectSuspensionSetup",rackId);
   Check(Equals(Field(picker.SelectedItem,"Id"),wheelId)&&axis.Enabled&&points.Enabled,
    "the selected wheel survives refreshing and both capture actions enable after applying rigid");
  }
 }
 static void CheckSavedShaftRole(ISldWorks app,ModelDoc2 model,string document){
  const string oldRole="front_propshaft";
  const string name="Front fixture propshaft";
  const string savedReference="AQID";
  var project=Fresh(document,"shaft-role-project");SetField(project,"Driveline",null);
  var configuration=model.ConfigurationManager.ActiveConfiguration.Name;
  var component=ChecklistGroup(project,name,oldRole,configuration);
  var corner=ChecklistGroup(project,"FR fixture halfshaft","fr_halfshaft",configuration);
  var unassign=ChecklistGroup(project,"Unassign shaft fixture",oldRole,configuration);
  var reference=((IList)Field(component,"Selections"))[0];
  SetField(reference,"Kind","body");SetField(reference,"Reference",savedReference);
  var id=(string)Field(component,"Id");
  Call(project,"Save");
  Func<object,object> readGroup=groupId=>{
   var saved=ReadAttachmentProject(project,(string)Prop(project,"FilePath"));
   return ((IList)Field(saved,"Components")).Cast<object>().Single(item=>Equals(Field(item,"Id"),groupId));
  };
  Action<string,string> checkSaved=(expectedRole,context)=>{
   var updated=readGroup(id);
   var selections=((IList)Field(updated,"Selections")).Cast<object>().ToList();
   Check(Equals(Field(updated,"MvpRole"),expectedRole)&&Equals(Field(updated,"Name"),name)&&
    Equals(Field(updated,"CadSourceDocument"),document)&&Equals(Field(updated,"Configuration"),configuration)&&
    ((IList)Field(updated,"BodyIds")).Cast<string>().SequenceEqual(new[]{"fixture-"+id})&&
    selections.Count==1&&Equals(Field(selections[0],"Kind"),"body")&&Equals(Field(selections[0],"Reference"),savedReference),
    context+" preserves the saved group identity, name and CAD references");
  };
  var settings=Settings("shaft-role-settings");Call(settings,"SelectProject",project);Call(settings,"Save");
  using(var form=(Form)New("UI.ComponentWorkflow",app,model,settings)){
   Show(form);Call(form,"ShowStage","Components");
   var list=(ListBox)Named(form,"Components");
   Action<object> selectGroup=groupId=>list.SelectedItem=list.Items.Cast<object>().Single(item=>Equals(Field(item,"Id"),groupId));
   var role=(ComboBox)Named(form,"MvpRole");
   var hint=Named(form,"FrontShaftRoleHint");
   var apply=(Button)Named(form,"ApplyComponentChanges");
   selectGroup(Field(corner,"Id"));
   CheckShaftRoleChoices(role.Items,"Role for a saved corner shaft","fr_halfshaft");
   Check(Equals(Field(role.SelectedItem,"Id"),"fr_halfshaft")&&!hint.Visible,"a saved corner shaft keeps its existing role selection");
   selectGroup(id);
   CheckShaftRoleChoices(role.Items,"Role for the saved front propshaft");
   Check(role.SelectedIndex==-1&&hint.Visible&&hint.Text.Contains("Driveshaft")&&!(bool)Prop(form,"HasPendingChanges"),
    "the saved front propshaft opens with a blank Role, a Driveshaft hint and a clean draft");
   CheckNewGroupDialog(form,"",null,null);
   ((NumericUpDown)Named(form,"SurfaceThickness")).Value=2;
   apply.PerformClick();
   checkSaved(oldRole,"Applying a thickness change");
   Check(Math.Abs((double)Field(readGroup(id),"Thickness")-.002)<1e-9&&role.SelectedIndex==-1&&hint.Visible,
    "the unrelated edit persists while the role picker stays blank");
   role.SelectedItem=role.Items.Cast<object>().Single(item=>(string)Field(item,"Id")=="drive_shaft");
   Check((bool)Prop(form,"HasPendingChanges")&&!hint.Visible,"choosing Driveshaft creates a pending role change");
   ((Button)Named(form,"DiscardComponentChanges")).PerformClick();
   Check(role.SelectedIndex==-1&&hint.Visible&&!(bool)Prop(form,"HasPendingChanges"),"Discard restores the saved front shaft's blank role state");
   checkSaved(oldRole,"Discarding the replacement role");
   selectGroup(Field(unassign,"Id"));
   role.SelectedItem=role.Items.Cast<object>().Single(item=>Equals(Field(item,"Id"),""));
   Check((bool)Prop(form,"HasPendingChanges"),"choosing Unassigned explicitly changes a saved front shaft");
   apply.PerformClick();
   Check(Equals(Field(readGroup(Field(unassign,"Id")),"MvpRole"),"")&&Equals(Field(role.SelectedItem,"Id"),"")&&!hint.Visible,
    "the explicit Unassigned selection is saved and reselected without the replacement hint");
   selectGroup(id);
   role.SelectedItem=role.Items.Cast<object>().Single(item=>Equals(Field(item,"Id"),"drive_shaft"));
   apply.PerformClick();
   CheckShaftRoleChoices(role.Items,"Role after retagging");
   Check(Equals(Field(role.SelectedItem,"Id"),"drive_shaft")&&!hint.Visible,"the saved Driveshaft group shows its role normally");
   checkSaved("drive_shaft","Retagging as Driveshaft");
   CheckDrivelineCapture(form,model,project,id);
  }
 }
 static void CheckDrivelineCapture(Form form,ModelDoc2 model,object project,string shaftGroup){
  Call(form,"ShowStage","Driveline");
  var panel=Named(form,"DrivelineWorkspace");
  var items=All(panel).OfType<ToolStrip>().SelectMany(strip=>strip.Items.Cast<ToolStripItem>()).ToList();
  items.Single(item=>item.Name=="DrivelineSample").PerformClick();
  var sample=Prop(panel,"Draft");
  var rear=((IList)Prop(sample,"Shafts")).Cast<object>().Single(s=>(string)Prop(s,"Name")=="Rear propshaft section");
  var centre=(string)Prop(rear,"B");
  Call(panel,"SelectItem",Prop(rear,"Id"));
  var owner=(ComboBox)Named(panel,"DrivelineShaftOwner");
  owner.SelectedItem=owner.Items.Cast<object>().Single(choice=>Equals(Prop(choice,"Value"),shaftGroup));
  var apply=items.Single(item=>item.Name=="DrivelineApply");
  var editorProject=Field(panel,"project");
  var previous=Field(editorProject,"Driveline");
  using(File.Open((string)Prop(editorProject,"FilePath"),FileMode.Open,FileAccess.Read,FileShare.None))apply.PerformClick();
  Check(ReferenceEquals(previous,Field(editorProject,"Driveline"))&&(bool)Prop(panel,"HasChanges"),
   "a failed graph save preserves the committed graph and the pending draft for retry");
  apply.PerformClick();
  Call(panel,"SelectItem",centre);
  var sketch=model.SketchManager;
  sketch.Insert3DSketch(true);
  var point=sketch.CreatePoint(.011,.024,.037);
  sketch.Insert3DSketch(true);
  model.ClearSelection2(true);
  Check(point.Select4(false,((SelectionMgr)model.SelectionManager).CreateSelectData()),"selected the fixture's CAD point for the shared shaft centre");
  var capture=(Button)Named(panel,"DrivelineCaptureCentre");
  var deadline=DateTime.UtcNow.AddSeconds(5);
  while(!capture.Enabled&&DateTime.UtcNow<deadline)Pump(30);
  Check(capture.Enabled,"the native selection probe enables shaft centre capture");
  model.ClearSelection2(true);
  deadline=DateTime.UtcNow.AddSeconds(5);
  while(capture.Enabled&&DateTime.UtcNow<deadline)Pump(30);
  Check(!capture.Enabled,"clearing the CAD selection disables shaft centre capture again");
  Check(point.Select4(false,((SelectionMgr)model.SelectionManager).CreateSelectData()),"reselected the shaft centre");
  deadline=DateTime.UtcNow.AddSeconds(5);
  while(!capture.Enabled&&DateTime.UtcNow<deadline)Pump(30);
  Check(capture.Enabled,"the next CAD selection re-enables capture after the probe returns");
  capture.PerformClick();
  Pump(80);
  var saved=ReadAttachmentProject(project,(string)Prop(project,"FilePath"));
  var savedRear=((IList)Prop(Field(saved,"Driveline"),"Shafts")).Cast<object>().Single(s=>Equals(Prop(s,"Id"),Prop(rear,"Id")));
  Check(Equals(Prop(savedRear,"Component"),shaftGroup),"the 4WD sample's rear shaft wire saves the retagged Driveshaft group as its owner");
  var endpoint=((IList)Prop(Field(saved,"Driveline"),"Endpoints")).Cast<object>().Single(e=>(string)Prop(e,"Id")==centre);
  var anchor=((IList)Field(saved,"Anchors")).Cast<object>().Single(a=>Equals(Field(a,"Id"),Prop(endpoint,"Anchor")));
  var position=(double[])Field(anchor,"Position");
  Check(Equals(Field(anchor,"ComponentId"),shaftGroup)&&Equals(Field(anchor,"Status"),"resolved")&&
   ((IList)Field(anchor,"References")).Count==1&&position.Zip(new[]{.011,-.037,.024},(a,b)=>Math.Abs(a-b)).Max()<1e-8,
   "the graph inspector saves a resolved shared shaft centre from the native SolidWorks selection");
  model.ClearSelection2(true);
 }
 public static void Native(int pid,bool jointsOnly,string autoConnectPython){
  var app=Find(pid);var model=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly),0,0,0);
  if(model==null)throw new Exception("No assembly template");var document=Path.Combine(output,"native-fixture.SLDASM");int err=0,warn=0;
  Check(model.Extension.SaveAs(document,0,1,null,ref err,ref warn),"owned native assembly saved");
  var project=Fresh(document,"native-project");var settings=Settings("native-settings");Call(settings,"SelectProject",project);
  if(!string.IsNullOrEmpty(autoConnectPython)){
   settings.GetType().GetProperty("CalibrationPythonExecutable").SetValue(settings,autoConnectPython,null);
   settings.GetType().GetProperty("FrameOutput").SetValue(settings,Path.Combine(output,"auto-connect-worker"),null);
  }
  Call(settings,"Save");
  if(jointsOnly){
   CheckSteeringWheelSetup(app,model,document);
   using(var form=new Form {Width=500,Height=850}){
    var panel=(Control)New("UI.ProjectWorkspace",app,settings);form.Controls.Add(panel);Show(form);Call(panel,"SelectProject",project,model);
    Check((bool)Call(panel,"Navigate","Joints"),"workspace routes Joints for an active SolidWorks model");
    CheckDockedJoints(panel,form);
    CheckDefinitionSetup(panel);
    CheckAutoConnectCancellation(panel);
    CheckHardpointMirroring(panel);
    CheckHalfshaftMirroring(panel);
    CheckSketchPointTools(panel,app,model);
    CheckSavedMountPoints(panel,model);
    CheckSavedFastenerPreview(panel,app,model,false);
    CheckFrameAttachments(panel,model);
    CheckFastenerEditor(panel,app,model);
    if(!string.IsNullOrEmpty(autoConnectPython))CheckAutoConnectAfterDialog(panel);
    var pane=app.CreateTaskpaneView2("","beamng.cad isolated Joints test");
    try{Check(pane.DisplayWindowFromHandlex64(panel.Handle.ToInt64()),"native SolidWorks Task Pane accepts the Joints workspace");pane.ShowView();Pump(100);}
    finally{pane.DeleteView();}
   }
   return;
  }
  CheckSavedShaftRole(app,model,document);
  using(var form=(Form)New("UI.ComponentWorkflow",app,model,settings)){
   Show(form);Call(form,"ShowStage","Components");
   var list=(ListBox)Named(form,"Components");list.SelectedIndex=1;var original=list.SelectedItem;var name=(TextBox)Named(form,"ComponentName");var originalName=name.Text;name.Text="Pending engine";
   Check((bool)Prop(form,"HasPendingChanges"),"component edits are visibly pending");Answer(2,()=>list.SelectedIndex=2);
   Check(list.SelectedItem==original&&name.Text=="Pending engine","cancelled selection change preserves owner and draft");
   var thickness=(NumericUpDown)Named(form,"SurfaceThickness");thickness.Value=2;
   ((Button)Named(form,"ApplyComponentChanges")).PerformClick();
   Check(!(bool)Prop(form,"HasPendingChanges")&&(string)Field(list.SelectedItem,"Name")=="Pending engine"&&Math.Abs((double)Field(list.SelectedItem,"Thickness")-.002)<1e-9,"Apply commits the complete named component draft");
   name.Text="Discard me";((Button)Named(form,"DiscardComponentChanges")).PerformClick();Check(name.Text=="Pending engine","Discard restores saved component fields");
   name.Text="Keep me";var search=(TextBox)Named(form,"ComponentSearch");Answer(2,()=>search.Text="no-match");Check(search.Text==""&&name.Text=="Keep me","cancelled search retains selection and pending edit");
   Answer(7,()=>list.SelectedIndex=2);Check(list.SelectedItem!=original&&!(bool)Prop(form,"HasPendingChanges"),"discard permits selection change");
   name.Text="";((Button)Named(form,"ApplyComponentChanges")).PerformClick();Check((bool)Prop(form,"HasPendingChanges"),"invalid Apply preserves the draft");((Button)Named(form,"DiscardComponentChanges")).PerformClick();
   var previousCount=list.Items.Count;var previousOwner=list.SelectedItem;var previousName=(string)Field(previousOwner,"Name");
   CheckNewGroupDialog(form,"","panel","Manual panel");
   Check(list.Items.Count==previousCount+1&&(string)Field(previousOwner,"Name")==previousName,"new-group dialog creates a separate owner without renaming the old group");
   Check((string)Field(list.SelectedItem,"Name")=="Manual panel"&&(string)Field(list.SelectedItem,"MvpRole")=="panel","new group saves the chosen repeatable role and name");
   list.SelectedItem=previousOwner;
   CheckNewGroupDialog(form,"panel","engine",null);
   Check(list.Items.Count==previousCount+1,"cancelling the new-group dialog creates no group");
   CheckNewGroupDialog(form,"panel",null,"Second panel");
   Check((string)Field(list.SelectedItem,"MvpRole")=="panel","new group uses the remembered role when confirmed as-is");
   form.MinimumSize=Size.Empty;form.Size=new Size(450,800);Pump(100);
   var footer=(Control)Field(form,"draftFooter");Check(footer.Visible&&footer.Height>0&&footer.Bottom<=form.ClientSize.Height,"draft footer remains reachable at narrow width");Capture(form,"components-narrow");
  }
  using(var form=(Form)New("UI.ComponentWorkflow",app,model,settings)){
   Show(form);Call(form,"ShowStage","Components");
   var list=(ListBox)Named(form,"Components");
   var assignmentButtons=new[]{"AssignCurrentSelection","AddToGroup","AssignWholeComponents"}.Select(id=>(Button)Named(form,id)).ToArray();
   model.ClearSelection2(true);
   CheckNewGroupDialog(form,"","drive_shaft","Fixture driveshaft");
   Check(Equals(Field(list.SelectedItem,"MvpRole"),"drive_shaft")&&Equals(Field(list.SelectedItem,"Name"),"Fixture driveshaft"),
    "creating a Driveshaft selects the new source group");
   foreach(var button in assignmentButtons)Check(button.Enabled,button.Text+" is ready immediately after creating a Driveshaft with no CAD selection");
   CheckNewGroupDialog(form,"drive_shaft","brake","Fixture centre brake caliper");
   var caliper=list.SelectedItem;
   Check(Equals(Field(caliper,"MvpRole"),"brake")&&Equals(Field(caliper,"Template"),"bulk"),"new brake hardware saves its generic physical role");
   CheckNewGroupDialog(form,"brake",null,"Fixture centre brake rotor");
   Check(Equals(Field(list.SelectedItem,"MvpRole"),"brake")&&!Equals(Field(list.SelectedItem,"Id"),Field(caliper,"Id")),
    "rotor and caliper use distinct component owners with the same brake role");
   foreach(var button in assignmentButtons)Check(button.Enabled,button.Text+" is ready for new Brake hardware");
   list.SelectedItem=list.Items.Cast<object>().Single(group=>Equals(Field(group,"Template"),"calibrated_frame"));
   Check(assignmentButtons.All(button=>!button.Enabled),"the calibrated frame disables all three generic CAD assignment commands");
  }
  using(var form=(Form)New("UI.FrameWorkflow",app,model)){
   Show(form);var diagnostics=All(form).OfType<Button>().Single(b=>b.Text=="Run diagnostics in BeamNG");Check(!diagnostics.Enabled,"empty Frame disables diagnostics immediately");
  }
  using(var form=new Form {Width=500,Height=850}){
   var panel=(Control)New("UI.ProjectWorkspace",app,settings);form.Controls.Add(panel);Show(form);Call(panel,"SelectProject",project,model);
   foreach(var stage in new[]{"Components","Joints","Build","Verify","Frame","Delivery","Overview"}){
    Check((bool)Call(panel,"Navigate",stage),"workspace routes "+stage);
    if(stage=="Joints")CheckDockedJoints(panel,form);
    Capture(form,"workspace-"+stage);
   }
   Capture(form,"native-workspace-overview");
   var pane=app.CreateTaskpaneView2("","beamng.cad isolated UI test");
   try{Check(pane.DisplayWindowFromHandlex64(panel.Handle.ToInt64()),"native SolidWorks Task Pane accepts the workspace control");pane.ShowView();Pump(100);CheckHostedDriveline(panel);}
   finally{pane.DeleteView();}
  }
 }
 public static void Finish(){
  try{
   if(uiErrors.Count>0)throw new Exception(string.Join("\n",uiErrors));
   File.WriteAllText(Path.Combine(output,"results.local.json"),new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(new {passed=passed,scope="Isolated UI fixtures; no geometry export, calibration, game launch, package installation or user project changes"}));
  }finally{FinishDiagnostics();}
 }
}
'@
[ProjectWorkspaceTest]::Init((Join-Path $OutputDirectory 'beamng.cad.dll'),$Destination)
try{
 [ProjectWorkspaceTest]::Offline()
 [ProjectWorkspaceTest]::CheckDefaultDiagnosticSessionUnused()
 if($Native -or $NativeJoints){
  $existing=@(Get-Process SLDWORKS -ErrorAction SilentlyContinue | ForEach-Object Id)
  $ownedProcess=$null;$ownedApp=$null
  try{
   $ownedProcess=Start-OwnedSolidWorks
   if($existing -contains $ownedProcess.Id){$ownedProcess=$null;throw 'Refusing an existing SolidWorks process'}
   $deadline=(Get-Date).AddSeconds(90)
   do{$ownedApp=[ProjectWorkspaceTest]::Find($ownedProcess.Id);if(-not $ownedApp){Start-Sleep -Milliseconds 500}}while(-not $ownedApp -and (Get-Date) -lt $deadline)
   if(-not $ownedApp){throw 'Owned SolidWorks process unavailable'}
   [ProjectWorkspaceTest]::Native($ownedProcess.Id,[bool]$NativeJoints,$AutoConnectPython)
  }finally{
   if($ownedProcess){if($ownedApp){try{$ownedApp.ExitApp()}catch{}};$ownedProcess.Refresh();if(-not $ownedProcess.HasExited){$ownedProcess.Kill()}}
  }
 }
}finally{[ProjectWorkspaceTest]::Finish()}
} finally { Exit-SolidWorksSlot $BeamNGSolidWorksLease }
