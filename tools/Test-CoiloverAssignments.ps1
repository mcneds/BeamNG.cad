param([Parameter(Mandatory=$true)][string]$OutputDirectory,[Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference='Stop'
$OutputDirectory=(Resolve-Path -LiteralPath $OutputDirectory).Path
[void][IO.Directory]::CreateDirectory($Destination)
Add-Type -ReferencedAssemblies 'System.Core','System.Windows.Forms','System.Drawing','System.Runtime.Serialization','System.Xml' -TypeDefinition @'
using System;
using System.IO;
using System.Linq;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using System.Windows.Forms;
using System.Drawing;
public static class CoiloverAssignmentsTest {
 static object Get(object o,string n){return o.GetType().GetField(n).GetValue(o);}
 static void Put(object o,string n,object v){o.GetType().GetField(n).SetValue(o,v);}
 static object New(Assembly a,string n){return Activator.CreateInstance(a.GetType("BeamNG.Cad.Preparation."+n),true);}
 static void Check(bool value,string message){if(!value)throw new Exception(message);Console.WriteLine("PASS "+message);}
 static Control Find(Control parent,string name){return parent.Controls.Find(name,true).Single();}
 static bool Exposed(Control control){
  var bounds=control.RectangleToScreen(control.ClientRectangle);
  for(var parent=control.Parent;parent!=null;parent=parent.Parent){
   if(!parent.RectangleToScreen(parent.ClientRectangle).Contains(bounds))return false;
  }
  return control.Visible&&bounds.Width>0&&bounds.Height>0;
 }
 static Rectangle GuideHighlight(Control diagram){
  using(var image=new Bitmap(diagram.Width,diagram.Height)){
   diagram.DrawToBitmap(image,diagram.ClientRectangle);
   int left=image.Width,top=image.Height,right=-1,bottom=-1;
   for(int y=0;y<image.Height;y++)for(int x=0;x<image.Width;x++){
    var color=image.GetPixel(x,y);
    if(color.R<150||color.R-color.G<65||color.G-color.B<28)continue;
    left=Math.Min(left,x);top=Math.Min(top,y);right=Math.Max(right,x);bottom=Math.Max(bottom,y);
   }
   return right<0?Rectangle.Empty:Rectangle.FromLTRB(left,top,right+1,bottom+1);
  }
 }
 static double HighlightHeight(Control diagram){
  var bounds=GuideHighlight(diagram);
  Check(!bounds.IsEmpty,"spring highlight is visible");
  return (bounds.Top+bounds.Height/2d)/diagram.Height;
 }
 static void SelectReference(ComboBox picker,string label){
  picker.SelectedItem=picker.Items.Cast<object>().Single(item=>picker.GetItemText(item).StartsWith(label,StringComparison.Ordinal));
  Application.DoEvents();
 }
 static void ReviewSpring(Control editor,Form owner,string key,object measured,string decision,bool estimate=false,bool variablePitch=false){
  var measurement=Activator.CreateInstance(measured.GetType().Assembly.GetType("BeamNG.Cad.Preparation.CoiloverMeasuredGeometry"),
   BindingFlags.Instance|BindingFlags.NonPublic,null,new[]{measured,(object)estimate,(object)variablePitch},null);
  var prompted=false;
  var defaultKept=false;
  var compared=false;
  string feedback;
  using(var timer=new Timer {Interval=30}){
   timer.Tick+=(sender,args)=>{
    var review=Application.OpenForms["ReviewCoiloverMeasurement"];
    if(review==null)return;
    prompted=true;
    defaultKept=review.AcceptButton==Find(review,"KeepSpringGeometry")&&review.CancelButton==review.AcceptButton;
    var table=review.Controls.OfType<TableLayoutPanel>().Single();
    var measuredTurns=table.GetControlFromPosition(2,3).Text;
    var displaysTurns=(double)Get(measured,"Turns")==0 ? measuredTurns=="Keep current value" :
     measuredTurns.EndsWith(" (estimated)",StringComparison.Ordinal)==estimate;
    var spacingNotice=review.Controls.Find("CoiloverMeasurementApproximation",true).SingleOrDefault();
    var describesSpacing=variablePitch ? spacingNotice!=null&&spacingNotice.Visible&&spacingNotice.Text.Contains("even spacing") : spacingNotice==null;
    compared=table.GetControlFromPosition(1,0).Text=="Current"&&table.GetControlFromPosition(2,0).Text=="Measured"&&
     table.GetControlFromPosition(1,1).Text!=table.GetControlFromPosition(2,1).Text&&displaysTurns&&describesSpacing;
    (decision==null ? (Button)Find(review,"KeepSpringGeometry") : (Button)Find(review,decision)).PerformClick();
   };
   timer.Start();
   feedback=(string)editor.GetType().GetMethod("ReviewMeasurement",BindingFlags.NonPublic|BindingFlags.Instance)
    .Invoke(editor,new[]{(object)owner,key,measurement});
  }
  Check(decision==null ? !prompted : prompted&&defaultKept&&compared,
   decision==null ? "measurement applies without confirmation when blank or already matched" : "measurement compares both sets and defaults to keeping values");
  if(variablePitch&&decision!="KeepSpringGeometry")
   Check(feedback.Contains("even spacing"),"variable pitch measurement explains the generated appearance approximation");
 }
 static void CheckGuideLayout(Control appearance,Form form,Size size,string imagePath){
  form.Size=size;
  var scroll=(ScrollableControl)Find(appearance,"CoiloverSettingsScroll");
  var guide=Find(appearance,"CoiloverReferenceGuide");
  var picker=Find(appearance,"CoiloverGeometryReference");
  var capture=Find(appearance,"CaptureCoiloverReference");
  scroll.AutoScrollPosition=Point.Empty;
  form.PerformLayout();Application.DoEvents();
  var guideBounds=guide.RectangleToScreen(guide.ClientRectangle);
  Check(guideBounds.Left>=scroll.RectangleToScreen(scroll.ClientRectangle).Right&&
   scroll.VerticalScroll.Visible&&!scroll.HorizontalScroll.Visible&&Exposed(guide),
   "guide fits to the right of the vertical settings scroller at "+size.Width+" x "+size.Height);
  scroll.ScrollControlIntoView(capture);Application.DoEvents();
  Check(scroll.AutoScrollPosition.Y<0&&Exposed(picker)&&Exposed(capture)&&Exposed(Find(guide,"CoiloverGuideInstruction"))&&
   Exposed(Find(guide,"CoiloverGuideDiagram"))&&guideBounds==guide.RectangleToScreen(guide.ClientRectangle),
   "reference controls scroll into view while guide stays pinned at "+size.Width+" x "+size.Height);
  using(var image=new Bitmap(form.Width,form.Height)){
   form.DrawToBitmap(image,new Rectangle(Point.Empty,image.Size));image.Save(imagePath);
  }
 }
 public static void Run(string dll,string root){
  var code=Assembly.LoadFrom(dll);var document=Path.Combine(root,"fixture.SLDASM");File.WriteAllText(document,"Never opened in CAD");
  var type=code.GetType("BeamNG.Cad.Preparation.VehicleProject");var project=type.GetMethod("Open").Invoke(null,new object[]{document});
  var component=New(code,"ComponentDefinition");Put(component,"MvpRole","fl_spring_damper");((IList)Get(project,"Components")).Add(component);
  var service=code.GetType("BeamNG.Cad.Preparation.CoiloverAppearance");
  foreach(var kind in new[]{"housing","shaft","spring"}){
   var selection=New(code,"FrameAssignment");Put(selection,"Configuration","Default");var reference=New(code,"SelectionReference");Put(reference,"Kind","body");Put(reference,"Reference",kind);((IList)Get(selection,"Selections")).Add(reference);
   service.GetMethod("Assign").Invoke(null,new object[]{component,kind,selection,new List<string>{kind},document});
   Put(reference,"Reference","changed-source");
  }
  service.GetMethod("Validate").Invoke(null,new object[]{component,document});
  Check(((IList)Get(component,"Selections")).Count==0&&((IList)Get(component,"BodyIds")).Count==0,"visual pieces do not add physical ownership");
  Put(Get(component,"AppearanceCoilover"),"HousingMount","bottom");
  var spring=New(code,"CoiloverSpring");Put(spring,"Mode","dual_rate");Put(spring,"MainRateNPerM",45000d);Put(spring,"TenderRateNPerM",20000d);Put(spring,"CrossoverCompressionM",.0125d);Put(component,"CoiloverSpring",spring);
  type.GetMethod("Save").Invoke(project,null);
  var path=(string)type.GetProperty("FilePath").GetValue(project);var restored=type.GetMethod("Load").Invoke(null,new object[]{path});var saved=((IList)Get(restored,"Components"))[0];var split=Get(saved,"AppearanceCoilover");
  Check((string)Get(split,"HousingMount")=="bottom"&&((IList)Get(split,"Pieces")).Count==3,"inverted mount and all three pieces survive restart");
  Check((string)Get(Get(saved,"CoiloverSpring"),"Mode")=="dual_rate"&&(double)Get(Get(saved,"CoiloverSpring"),"MainRateNPerM")==45000,"dual-rate physics settings survive restart");
  foreach(var piece in (IEnumerable)Get(split,"Pieces"))Check((string)Get(((IList)Get(piece,"Selections"))[0],"Reference")== (string)Get(piece,"Kind"),"durable reference is copied for "+Get(piece,"Kind"));
  var duplicate=New(code,"FrameAssignment");Put(duplicate,"Configuration","Default");((IList)Get(duplicate,"Selections")).Add(New(code,"SelectionReference"));
  bool rejected=false;try{service.GetMethod("Assign").Invoke(null,new object[]{saved,"shaft",duplicate,new List<string>{"housing"},document});}catch(TargetInvocationException e){rejected=e.InnerException is InvalidOperationException;}
  Check(rejected&&((IList)Get(split,"Pieces")).Count==3,"duplicate moving-body assignment rejected atomically");
  var pieces=(IList)Get(split,"Pieces");
  var housing=pieces.Cast<object>().Single(piece=>Equals(Get(piece,"Kind"),"housing"));
  var pinned=File.ReadAllBytes(path);
  var malformed=New(code,"FrameAssignment");Put(malformed,"Configuration","Default");
  ((IList)Get(malformed,"Selections")).Add(null);
  try{
   service.GetMethod("Assign").Invoke(null,new object[]{saved,"housing",malformed,new List<string>{"hole"},document});
   throw new Exception("Accepted a missing coilover body reference");
  }catch(TargetInvocationException ex){Check(ex.InnerException is InvalidOperationException,"missing coilover reference refused");}
  Check(Object.ReferenceEquals(pieces,Get(split,"Pieces"))&&pieces.Count==3&&pieces.Contains(housing)&&
   pinned.SequenceEqual(File.ReadAllBytes(path)),"failed replacement preserves saved bytes and the original housing object");
  using(var appearance=(Control)Activator.CreateInstance(code.GetType("BeamNG.Cad.UI.CoiloverAppearancePanel"),true))
  using(var form=new Form {Text="Default spring appearance",Width=620,Height=650}){
   form.Controls.Add(appearance);form.Show();Application.DoEvents();
   appearance.GetType().GetMethod("SetComponent",BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance).Invoke(appearance,new[]{saved});
   Check(new[]{"CoiloverPieces","CoiloverHousingMount","AssignCoiloverAppearancePiece"}.All(name=>appearance.Controls.Find(name,true).Length==0),
    "appearance dialog has no separate shock body assignments or housing orientation control");
   var generate=(CheckBox)appearance.Controls.Find("GenerateCoiloverSprings",true).Single();
   Check(generate.Visible&&!generate.Checked&&!appearance.Controls.Find("CoiloverGeometryReference",true).Single().Visible&&
    (bool)service.GetMethod("Active").Invoke(null,new[]{saved}),"existing legacy split remains compatible while the generated setup defaults to off");
   var guide=Find(appearance,"CoiloverReferenceGuide");
   Check(Exposed(guide)&&Find(guide,"CoiloverGuideInstruction").Text.Contains("Generate spring geometry")&&
    GuideHighlight(Find(guide,"CoiloverGuideDiagram")).IsEmpty,"generation off shows an unhighlighted guide with an enable prompt");
   form.Close();
  }
  var panel=(Control)Activator.CreateInstance(code.GetType("BeamNG.Cad.UI.CoiloverPanel"),true);
  panel.GetType().GetMethod("SetComponent").Invoke(panel,new[]{saved});
  using(var form=new Form {Text="Coilover spring settings",Width=620,Height=650}){
   form.Controls.Add(panel);form.Show();Application.DoEvents();
   Check(panel.Controls.Find("CoiloverPieces",true).Length==0&&panel.Controls.Find("CoiloverHousingMount",true).Length==0,
    "spring settings keep the moving-pieces opener and leave appearance controls to its dialog");
   var main=(NumericUpDown)panel.Controls.Find("MainSpringRate",true).Single();var tender=(NumericUpDown)panel.Controls.Find("TenderSpringRate",true).Single();var crossover=(NumericUpDown)panel.Controls.Find("CrossoverCompression",true).Single();
   Check(main.Value==45&&tender.Value==20&&crossover.Value==12.5m&&main.Enabled,"saved SI values shown as N/mm and mm");
   main.Value=50;crossover.Value=15;var settings=panel.GetType().GetProperty("SpringSettings").GetValue(panel);
   Check((double)Get(settings,"MainRateNPerM")==50000&&(double)Get(settings,"CrossoverCompressionM")==.015,"edited display values convert back to SI");
   using(var image=new Bitmap(form.Width,form.Height)){form.DrawToBitmap(image,new Rectangle(Point.Empty,image.Size));image.Save(Path.Combine(root,"coilover-ui.png"));}
   ((ComboBox)panel.Controls.Find("CoiloverSpringMode",true).Single()).SelectedIndex=0;
   Check(!main.Enabled&&!tender.Enabled&&!crossover.Enabled&&(string)Get(panel.GetType().GetProperty("SpringSettings").GetValue(panel),"Mode")=="auto","automatic spring mode disables dual-rate inputs");
   form.Close();
  }
  ((IList)Get(split,"Pieces")).RemoveAt(2);rejected=false;try{service.GetMethod("Validate").Invoke(null,new object[]{saved,document});}catch(TargetInvocationException e){rejected=e.InnerException.Message.Contains("spring");}
  Check(rejected,"incomplete split names missing spring and keeps saved pieces");
  var procedure=New(code,"CoiloverProcedure");Put(procedure,"Enabled",true);Put(procedure,"TenderSide","shaft");
  var mainSpec=Get(procedure,"Main");Put(mainSpec,"MeanDiameterM",.0625d);Put(mainSpec,"WireDiameterM",.00525d);Put(mainSpec,"Turns",8.5d);
  Put(mainSpec,"Winding","left");Put(mainSpec,"CopyAppearance",true);
  var tenderSpec=Get(procedure,"Tender");Put(tenderSpec,"MeanDiameterM",.061d);Put(tenderSpec,"WireDiameterM",.005d);Put(tenderSpec,"Turns",5d);
  var datum=New(code,"CoiloverReference");Put(datum,"Name","Test separator datum");Put(datum,"Document",document);Put(datum,"Configuration","Default");
  var faceRef=New(code,"SelectionReference");Put(faceRef,"Kind","face");Put(faceRef,"Reference","separator-face-reference");Put(datum,"Selection",faceRef);
  ((IDictionary)Get(procedure,"Picks")).Add("separator_datum",datum);Put(split,"Procedure",procedure);
  type.GetMethod("Save").Invoke(restored,null);
  var reloaded=type.GetMethod("Load").Invoke(null,new object[]{path});var generated=((IList)Get(reloaded,"Components"))[0];
  var savedProcedure=Get(Get(generated,"AppearanceCoilover"),"Procedure");
  var savedDatum=((IDictionary)Get(savedProcedure,"Picks"))["separator_datum"];
  Check((bool)Get(savedProcedure,"Enabled")&&(string)Get(savedProcedure,"TenderSide")=="shaft"&&
   (double)Get(Get(savedProcedure,"Main"),"MeanDiameterM")==.0625d&&
   (string)Get(Get(savedDatum,"Selection"),"Reference")=="separator-face-reference","generated spring settings and typed references survive restart");
  var privateMembers=BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance;
  var staticMembers=BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Static;
  ((IList)Get(Get(generated,"AppearanceCoilover"),"Pieces")).Clear();
  Func<bool> configured=()=>(bool)service.GetMethod("IsConfigured",staticMembers).Invoke(null,new[]{generated});
  Func<bool> active=()=>(bool)service.GetMethod("Active").Invoke(null,new[]{generated});
  Check(!configured()&&!active(),"incomplete generated spring setup uses the modelled appearance");
  var picks=(IDictionary)Get(savedProcedure,"Picks");
  using(var appearance=(Control)Activator.CreateInstance(code.GetType("BeamNG.Cad.UI.CoiloverAppearancePanel"),true))
  using(var form=new Form {Text="Generated spring appearance settings",Width=740,Height=580}){
   var tabs=new TabControl {Dock=DockStyle.Fill};
   var appearancePage=new TabPage("Coilover appearance");
   appearancePage.Controls.Add(appearance);tabs.TabPages.Add(appearancePage);form.Controls.Add(tabs);
   form.Show();Application.DoEvents();
   var setComponent=appearance.GetType().GetMethod("SetComponent",privateMembers);setComponent.Invoke(appearance,new[]{generated});
   var picker=(ComboBox)appearance.Controls.Find("CoiloverGeometryReference",true).Single();
   var springStatus=appearance.Controls.Find("CoiloverSpringAppearanceStatus",true).Single();
   Check(new[]{"Housing separator datum face (optional)","Separator datum face (optional) (saved)",
    "Original main spring body (required)","Original tender spring body (required)"}
    .All(label=>picker.Items.Cast<object>().Any(item=>picker.GetItemText(item)==label))&&springStatus.Visible,
    "dual spring setup labels blank and saved crossover datums optional and original coils required");
   var request=Find(appearance,"CoiloverGuideRequest");
   var instruction=Find(appearance,"CoiloverGuideInstruction");
   var diagram=Find(appearance,"CoiloverGuideDiagram");
   var requests=new[]{"Housing spring seat face","Shaft spring seat face","Shock axis","Housing separator datum face",
    "Separator datum face","Housing concentric reference","Separator concentric reference","Separator seat toward housing",
    "Separator seat toward shaft","Original main spring body","Original tender spring body","Main spring appearance donor","Tender spring appearance donor"};
   var highlights=new HashSet<Rectangle>();
   var instructions=new HashSet<string>();
   foreach(var label in requests){
    SelectReference(picker,label);
    var highlight=GuideHighlight(diagram);
    Check(request.Text==label&&!string.IsNullOrWhiteSpace(instruction.Text)&&instructions.Add(instruction.Text)&&
     !highlight.IsEmpty&&highlights.Add(highlight),"cutaway shows a distinct selection instruction and highlight for "+label);
   }
   Check(picker.Items.Count==requests.Length,"two-stage guide covers every available reference");
   var tenderSide=(ComboBox)Find(appearance,"CoiloverTenderSide");
   foreach(var side in new[]{0,1}){
    tenderSide.SelectedIndex=side;
    SelectReference(picker,"Housing spring seat face");
    var housingSeat=HighlightHeight(diagram);
    SelectReference(picker,"Shaft spring seat face");
    Check(housingSeat<HighlightHeight(diagram),"housing seat highlight sits above shaft seat for tender side "+side);
   }
   SelectReference(picker,"Original main spring body");
   var mainAtHousing=HighlightHeight(diagram);
   tenderSide.SelectedIndex=0;Application.DoEvents();
   var mainAtShaft=HighlightHeight(diagram);
   SelectReference(picker,"Original tender spring body");
   var tenderAtHousing=HighlightHeight(diagram);
   tenderSide.SelectedIndex=1;Application.DoEvents();
   var tenderAtShaft=HighlightHeight(diagram);
   Check(mainAtShaft-mainAtHousing>.15&&tenderAtShaft-tenderAtHousing>.15&&
    (string)Get(savedProcedure,"TenderSide")=="shaft","both spring highlights follow the tender-side control before saving");
   SelectReference(picker,"Shock axis");
   Check(instruction.Text.IndexOf("reference axis",StringComparison.OrdinalIgnoreCase)>=0&&
    instruction.Text.IndexOf("cylindrical face",StringComparison.OrdinalIgnoreCase)>=0,"shock axis guide describes both supported selections");
   CheckGuideLayout(appearance,form,new Size(740,580),Path.Combine(root,"coilover-reference-guide.png"));
   SelectReference(picker,"Main spring appearance donor");
   CheckGuideLayout(appearance,form,new Size(680,440),Path.Combine(root,"coilover-reference-guide-minimum.png"));
   foreach(var key in new[]{"housing_seat","shaft_seat","main_original","axis","housing_concentric","separator_concentric",
    "separator_housing_seat","separator_shaft_seat","tender_original"})picks.Add(key,savedDatum);
   setComponent.Invoke(appearance,new[]{generated});
   Check(configured()&&active()&&!springStatus.Visible,"complete spring picks activate generated appearance without piece assignments or classifications");
   var mean=(NumericUpDown)appearance.Controls.Find("MainMeanDiameter",true).Single();
   var wire=(NumericUpDown)appearance.Controls.Find("MainWireDiameter",true).Single();
   var turns=(NumericUpDown)appearance.Controls.Find("MainTurns",true).Single();
   var winding=(ComboBox)appearance.Controls.Find("MainWinding",true).Single();
   var copy=(CheckBox)appearance.Controls.Find("MainCopySpringAppearance",true).Single();
   Check(mean.Value==62.5m&&wire.Value==5.25m&&turns.Value==8.5m&&winding.SelectedIndex==1&&copy.Checked,
    "spring geometry controls show saved millimetres, turns, handedness and finish choice");
   mean.Value=64.75m;wire.Value=6m;
   var editor=appearance.GetType().GetProperty("ProcedureEditor",privateMembers).GetValue(appearance);
   var displayed=New(code,"CoiloverProcedure");editor.GetType().GetMethod("ReadSettings",privateMembers).Invoke(editor,new[]{displayed});
   Check((double)Get(Get(displayed,"Main"),"MeanDiameterM")==.06475d&&(double)Get(Get(displayed,"Main"),"WireDiameterM")==.006d,
    "edited spring geometry dimensions convert back to SI");
   var measured=New(code,"CoiloverHelixSpec");
   Put(measured,"MeanDiameterM",.068d);Put(measured,"WireDiameterM",.0055d);Put(measured,"Turns",7.375d);Put(measured,"Winding","right");
   var tenderMean=(NumericUpDown)Find(appearance,"TenderMeanDiameter");
   var beforeMeasurementChoice=File.ReadAllBytes(path);
   ReviewSpring((Control)editor,form,"main_original",measured,"KeepSpringGeometry");
   Check(mean.Value==64.75m&&wire.Value==6m&&winding.SelectedIndex==1&&tenderMean.Value==61m,
    "keeping current values preserves both stages and manual edits");
   Check(beforeMeasurementChoice.SequenceEqual(File.ReadAllBytes(path))&&
    (double)Get(Get(savedProcedure,"Main"),"MeanDiameterM")==.0625d&&
    (double)Get(Get(savedProcedure,"Tender"),"MeanDiameterM")==.061d,
    "Keep current values closes measurement review without changing either saved spring or the project file");
   ReviewSpring((Control)editor,form,"main_original",measured,"UseMeasuredSpringGeometry");
   Check(mean.Value==68m&&wire.Value==5.5m&&turns.Value==7.375m&&winding.SelectedIndex==0&&copy.Checked&&tenderMean.Value==61m,
    "confirmed measurements update only the requested stage and preserve appearance copying");
   ReviewSpring((Control)editor,form,"main_original",measured,null);
   tenderMean.Value=0;((NumericUpDown)Find(appearance,"TenderWireDiameter")).Value=0;((NumericUpDown)Find(appearance,"TenderTurns")).Value=0;
   Put(measured,"MeanDiameterM",.059d);Put(measured,"WireDiameterM",.0045d);Put(measured,"Turns",3.25d);Put(measured,"Winding","left");
   ReviewSpring((Control)editor,form,"tender_original",measured,null,true,true);
   Check(tenderMean.Value==59m&&((ComboBox)Find(appearance,"TenderWinding")).SelectedIndex==1&&mean.Value==68m&&
    (double)Get(Get(savedProcedure,"Main"),"MeanDiameterM")==.0625d&&(double)Get(Get(savedProcedure,"Tender"),"MeanDiameterM")==.061d&&
    Find(appearance,"TenderTurnsLabel").Text=="Turns (estimated)"&&Find(appearance,"MainTurnsLabel").Text=="Turns",
    "a blank stage fills automatically and marks its estimated turns in the draft");
   Put(measured,"MeanDiameterM",.070d);Put(measured,"WireDiameterM",.006d);Put(measured,"Turns",0d);Put(measured,"Winding","left");
   ReviewSpring((Control)editor,form,"main_original",measured,"UseMeasuredSpringGeometry");
   Check(mean.Value==70m&&wire.Value==6m&&turns.Value==7.375m&&winding.SelectedIndex==1&&copy.Checked,
    "a confirmed partial measurement keeps the existing turn count");
   Put(measured,"MeanDiameterM",.071d);Put(measured,"Turns",7.25d);
   ReviewSpring((Control)editor,form,"main_original",measured,"KeepSpringGeometry",true,true);
   Check(mean.Value==70m&&turns.Value==7.375m&&Find(appearance,"MainTurnsLabel").Text=="Turns",
    "keeping current values discards the estimated turns and its label");
   ReviewSpring((Control)editor,form,"main_original",measured,"UseMeasuredSpringGeometry",true,true);
   Check(mean.Value==71m&&turns.Value==7.25m&&turns.AccessibleName=="Turns (estimated)"&&Find(appearance,"MainTurnsLabel").Text==turns.AccessibleName,
    "confirmation applies and labels the estimate");
   turns.Value=7.5m;
   Check(turns.AccessibleName=="Turns"&&Find(appearance,"TenderTurnsLabel").Text=="Turns (estimated)",
    "editing turns clears the estimate label for that stage alone");
   editor.GetType().GetMethod("ReadSettings",privateMembers).Invoke(editor,new[]{savedProcedure});
   type.GetMethod("Save").Invoke(reloaded,null);
   var measuredProject=type.GetMethod("Load").Invoke(null,new object[]{path});
   var measuredProcedure=Get(Get(((IList)Get(measuredProject,"Components"))[0],"AppearanceCoilover"),"Procedure");
   Check((double)Get(Get(measuredProcedure,"Main"),"Turns")==7.5d&&(double)Get(Get(measuredProcedure,"Tender"),"Turns")==3.25d,
    "edited measured geometry persists through the existing settings save path");
   SelectReference(picker,"Separator seat toward shaft");
   Put(Get(generated,"CoiloverSpring"),"Mode","auto");picks.Remove("tender_original");picks.Remove("axis");
   setComponent.Invoke(appearance,new[]{generated});Application.DoEvents();
   Check(configured()&&picker.Items.Cast<object>().Any(item=>picker.GetItemText(item).StartsWith("Shaft spring seat face"))&&
    !picker.Items.Cast<object>().Any(item=>picker.GetItemText(item).Contains("Separator")||picker.GetItemText(item).StartsWith("Shock axis"))&&
    !appearance.Controls.Find("TenderTurns",true).Single().Visible,"single visual layout only needs the outer seats and main spring setup");
   Check(picker.Items.Count==4&&request.Text=="Housing spring seat face"&&
    !(bool)diagram.GetType().GetProperty("IsDual",privateMembers).GetValue(diagram,null)&&!GuideHighlight(diagram).IsEmpty,
    "single-stage guide drops the separator and follows the picker's valid fallback selection");
   form.Close();
  }
  File.WriteAllText(Path.Combine(root,"result.txt"),"PASS");
 }
}
'@
[CoiloverAssignmentsTest]::Run((Join-Path $OutputDirectory 'beamng.cad.dll'),[IO.Path]::GetFullPath($Destination))
