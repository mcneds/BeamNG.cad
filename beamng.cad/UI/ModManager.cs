using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.Preparation;
using ISldWorks = SolidWorks.Interop.sldworks.ISldWorks;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ModManager : HandbookForm
    {
        private readonly ExporterSettings settings;
        private string profilePath;
        private VehicleProject project;
        private bool explicitBuild;
        private Button applyButton,installButton;
        private readonly TextBox receipt=new TextBox {Name="ModReceipt",Dock=DockStyle.Fill,ReadOnly=true};
        private readonly TextBox name=new TextBox {Name="ModName",Dock=DockStyle.Fill};
        private readonly TextBox brand=new TextBox {Name="ModBrand",Dock=DockStyle.Fill};
        private readonly TextBox author=new TextBox {Name="ModAuthor",Dock=DockStyle.Fill};
        private readonly TextBox description=new TextBox {Name="ModDescription",Dock=DockStyle.Fill};
        private readonly TextBox configuration=new TextBox {Name="ModConfiguration",Dock=DockStyle.Fill};
        private readonly Label selector=new Label {AutoSize=true,Dock=DockStyle.Top};
        private readonly Label status=new Label {Name="ModStatus",AutoSize=true,Dock=DockStyle.Top};
        private readonly PictureBox picture=new PictureBox {Name="ModPreview",SizeMode=PictureBoxSizeMode.Zoom,Height=180,Dock=DockStyle.Top,BackColor=Color.FromArgb(35,40,46)};
        private readonly TextBox log=new TextBox {Name="ModLog",Dock=DockStyle.Fill,Multiline=true,ReadOnly=true,ScrollBars=ScrollBars.Vertical};
        private readonly Panel inputs=new Panel {Dock=DockStyle.Top,AutoSize=true};
        private readonly CheckBox reinstall=new CheckBox {Name="ReinstallMod",Text="Reinstall / overwrite the installed ZIP, even if this build already matches (backup kept)",AutoSize=true};
        private string imagePath="";
        private bool busy;
        private bool unappliedEdits;
        private bool metadataDirty;
        internal bool IsBusy=>busy;
        internal VehicleProject CurrentProject=>project;
        internal event Action ProjectChanged;
        internal string TaskMessage=>status.Text;
        internal string TaskLog=>log.Text;
        internal void RefreshForWorkspace(){if(!busy)Guard(RefreshStatus);}
        internal bool ResolveChanges()
        {
            if(busy)return false;
            if(!metadataDirty)return true;
            var answer=MessageBox.Show(this,"Save these metadata edits for future builds before continuing?\r\nThis does not change a generated package. Use Apply to selected build to create a metadata revision.","Pending vehicle metadata",MessageBoxButtons.YesNoCancel,MessageBoxIcon.Question);
            if(answer==DialogResult.Cancel)return false;
            if(answer==DialogResult.Yes){try{SaveProfile();metadataDirty=false;return true;}catch(Exception error){status.Text=error.Message;return false;}}
            LoadProfile();
            return true;
        }
        public ISldWorks SolidWorksApplication { get; set; }
        public ModManager(ExporterSettings settings,string profilePath)
            :this(settings,profilePath,null) {}
        public ModManager(ExporterSettings settings,string profilePath,VehicleProject project)
        {
            this.settings=settings;this.project=project;this.profilePath=project?.ProfilePath??profilePath??ModProfile.DefaultPath;
            Text="beamng.cad - Manage Mod";Width=820;Height=850;MinimumSize=new Size(650,700);ShowInTaskbar=false;
            var layout=new TableLayoutPanel {Dock=DockStyle.Fill,ColumnCount=1,RowCount=4,Padding=new Padding(12)};
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));layout.RowStyles.Add(new RowStyle(SizeType.Percent,100));Controls.Add(layout);
            var fields=new TableLayoutPanel {Dock=DockStyle.Top,AutoSize=true,ColumnCount=2};
            fields.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute,135));fields.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
            AddField(fields,"Selected build",receipt);AddField(fields,"Vehicle name",name);AddField(fields,"Brand (optional)",brand);
            AddField(fields,"Author",author);AddField(fields,"Description",description);AddField(fields,"Configuration",configuration);
            var actions=new FlowLayoutPanel {Dock=DockStyle.Top,AutoSize=true};
            actions.Controls.Add(RegisteredButton.ChooseBuild(this));
            actions.Controls.Add(RegisteredButton.FollowLatestPackage(this));
            actions.Controls.Add(RegisteredButton.CreateIndependentCopy(this));
            actions.Controls.Add(RegisteredButton.ChooseImage(this));
            actions.Controls.Add(RegisteredButton.UseHullImage(this));
            actions.Controls.Add(RegisteredButton.CaptureViewport(this));
            Button(actions,"Remove image",()=>SetImage(""));
            var edit=new TableLayoutPanel {Dock=DockStyle.Top,AutoSize=true,ColumnCount=1};edit.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
            edit.Controls.Add(fields);edit.Controls.Add(selector);edit.Controls.Add(picture);edit.Controls.Add(actions);
            var buttons=new FlowLayoutPanel {Dock=DockStyle.Top,AutoSize=true};
            buttons.Controls.Add(RegisteredButton.SaveModProfile(this));
            applyButton=RegisteredButton.ApplySelectedBuild(this);
            buttons.Controls.Add(applyButton);
            installButton=RegisteredButton.InstallSelectedBuild(this);
            buttons.Controls.Add(installButton);
            buttons.Controls.Add(RegisteredButton.RefreshStatus(this));
            Button(buttons,"Open build folder",()=>Open(Path.GetDirectoryName(receipt.Text)));
            Button(buttons,"Open mods folder",()=>Open(settings.ModsDirectory));
            Button(buttons,"Open calibration report",()=>Process.Start(new ProcessStartInfo(ModPackage.CalibrationReport(receipt.Text)){UseShellExecute=true}));
            edit.Controls.Add(reinstall);edit.Controls.Add(buttons);inputs.Controls.Add(edit);layout.Controls.Add(inputs,0,0);
            layout.Controls.Add(new Label {AutoSize=true,Text="Package the generated mod before applying edits. Apply creates a new revision; Install replaces only this project's package.\r\nDisplay names can change. The package identity stays stable across rebuilds. Installation checks compare files on disk."},0,1);
            layout.Controls.Add(status,0,2);layout.Controls.Add(log,0,3);
            receipt.Text=project?.LastBuildReceipt??settings.LastBuildReceipt;
            LoadProfile();
            unappliedEdits=false;metadataDirty=false;
            foreach(var input in new[]{name,brand,author,description,configuration})input.TextChanged+=(s,e)=>{pendingSelection=null;unappliedEdits=true;metadataDirty=true;UpdateTitle();};
            UpdateTitle();
            Shown+=(s,e)=>Guard(RefreshStatus);
            // A delayed activation after a picker must not replace the refusal or update
            // the reviewed project behind it. Refresh status remains an explicit retry.
            Activated+=(s,e)=>{if(!busy&&!choosingBuild&&status.Text!=commandRefusal)Guard(RefreshStatus);};
            FormClosing+=(s,e)=> {
                if (viewportCancellation != null) { viewportCancellation.Cancel();e.Cancel=true;return; }
                if(busy||!ResolveChanges())e.Cancel=true;
            };
            FormClosed+=(s,e)=>picture.Image?.Dispose();
        }
        private void UpdateTitle()=>selector.Text="Vehicle selector label: "+(brand.Text.Trim()+" "+name.Text.Trim()).Trim();
        internal Func<string> CopyPicker { get; set; }
        internal PackageCopyReceipt LastCopy { get; private set; }

        private void CreateIndependentCopy()
        {
            LastCopy=null;
            if(project==null)throw new InvalidOperationException("missing_project: open a saved assembly's vehicle project first.");
            choosingBuild=true;
            try
            {
                var review=ReviewProfile();
                string path;
                if(CopyPicker!=null)path=CopyPicker();
                else
                {
                    using var picker=new SaveFileDialog {Filter="Vehicle project|*.beamng-project.json",FileName="vehicle-copy.beamng-project.json"};
                    path=picker.ShowDialog(this)==DialogResult.OK?picker.FileName:null;
                }
                if(path==null)return;
                LastCopy=PackageCopy.Create(review,WorkstationPreferences.Review(settings),path,
                    name.Text,brand.Text,author.Text,description.Text,configuration.Text,imagePath,imagePin,CancellationToken.None);
                project=LastCopy.Copy.Project;
                profilePath=project.ProfilePath;
                profilePin=LastCopy.Copy.ProfileSha256;
                LastProfileSave=LastCopy.SourceProfile;
                LastSelection=null;LastRevision=null;LastPreview=null;LastViewport=null;
                receipt.Clear();explicitBuild=false;pendingSelection=null;
                LoadProfile();
                unappliedEdits=false;
                RefreshStatus();
                if(LastCopy.CleanupPending.Length>0)
                    WriteLog("Copy saved. Inspect retained files "+string.Join(", ",LastCopy.CleanupPending));
                ProjectChanged?.Invoke();
            }
            finally {choosingBuild=false;}
        }

        private CancellationTokenSource viewportCancellation;
        internal ViewportReceipt LastViewport { get; private set; }
        private void CaptureViewport()
        {
            LastViewport=null;
            var review=project==null?null:ReviewProfile();
            var application=SolidWorksApplication;
            if(application==null && review==null)
            {
                try { application=(ISldWorks)Marshal.GetActiveObject("SldWorks.Application"); }
                catch(COMException error){throw new InvalidOperationException("Open SolidWorks and activate the model view to capture.",error);}
            }
            var model=application?.ActiveDoc as SolidWorks.Interop.sldworks.ModelDoc2;
            if(model==null)throw new InvalidOperationException("wrong_document: activate the model view to capture.");
            var document=review?.SourceDocument??model.GetPathName();
            var configurationName=model.ConfigurationManager.ActiveConfiguration.Name;
            var stamp=model.GetUpdateStamp();
            bool restore=Visible;
            using var capture=new CancellationTokenSource();
            viewportCancellation=capture;
            choosingBuild=true;
            try
            {
                if(restore)Hide();
                var result=ViewportThumbnail.Capture(application,review,document,configurationName,stamp,capture.Token,
                    defaultsModel:review==null?model:null, defaultsPath:review==null?profilePath:null,
                    defaultsSha256:review==null?profilePin:null);
                try
                {
                    using var image=File.OpenRead(result.PreviewImage);
                    if(ModPackage.Hash(image)!=result.PreviewSha256)
                        throw new InvalidDataException("stale_preview: the generated preview changed. Capture it again.");
                    capture.Token.ThrowIfCancellationRequested();
                    SetImage(result.PreviewImage);
                }
                catch(Exception error)
                {
                    PackagePreview.Discard(result.PreviewImage,result.PreviewSha256,error);
                    throw;
                }
                LastViewport=result;
                if(result.CleanupPending!=null)WriteLog("Remove the retained bitmap "+result.CleanupPending);
                status.Text="Current SolidWorks view captured. Apply to selected build, then install to update the thumbnail.";
            }
            finally
            {
                viewportCancellation=null;
                try { if(restore){Show();Activate();} }
                finally {choosingBuild=false;}
            }
        }
        internal Func<string> ImagePicker { get; set; }
        internal PackagePreviewReceipt LastPreview { get; private set; }

        private void ChooseImage()
        {
            LastPreview=null;
            string path;
            if(ImagePicker!=null)path=ImagePicker();
            else
            {
                using var picker=new OpenFileDialog {Filter="Images|*.jpg;*.jpeg;*.png;*.bmp"};
                path=picker.ShowDialog(this)==DialogResult.OK?picker.FileName:null;
            }
            if(path!=null)CreatePreview(path,null);
        }

        private void UseHullImage()
        {
            LastPreview=null;
            if(displayedBuild==null||displayedBuild.ReceiptPath!=receipt.Text)
                throw new InvalidOperationException("missing_build: refresh the selected package before rendering.");
            var build=PackageDeliveryInspection.Open(receipt.Text,null,project?.FilePath,displayedBuild.ReceiptSha256,project?.Identity.Id);
            using var lineage=new HullLineage();
            CreatePreview(lineage.Resolve(build),build);
        }

        private void CreatePreview(string file,PackageDeliveryInspection build)
        {
            if(!File.Exists(file))throw new FileNotFoundException("missing_preview: choose an available image.",file);
            string hash=ModPackage.Hash(file);
            var result=project==null
                ? PackagePreview.Render(null,profilePath,file,hash,build)
                : PackagePreview.Create(ReviewProfile(),file,hash,build);
            using var image=File.OpenRead(result.PreviewImage);
            if(ModPackage.Hash(image)!=result.PreviewSha256)
                throw new InvalidDataException("stale_preview: the generated preview changed. Create it again.");
            SetImage(result.PreviewImage);
            LastPreview=result;
            status.Text="Preview prepared. Save the profile to keep it for future builds.";
        }

        private void SetImage(string file)
        {
            using var input=string.IsNullOrEmpty(file)?null:File.OpenRead(file);
            var pin=input==null?null:ModPackage.Hash(input);
            Image next=null;
            if(input!=null){input.Position=0;using var original=Image.FromStream(input);next=new Bitmap(original);}
            imagePin=pin;
            pendingSelection=null;
            var previous=picture.Image;picture.Image=next;previous?.Dispose();imagePath=file;unappliedEdits=true;metadataDirty=true;
        }
        private string profilePin, imagePin;
        internal PackageProfileReceipt LastProfileSave { get; private set; }

        private void LoadProfile()
        {
            using var pin=File.Exists(profilePath)?File.OpenRead(profilePath):null;
            var profile=ModProfile.Load(profilePath);
            profilePin=pin==null?null:ModPackage.Hash(pin);
            name.Text=profile.Name;brand.Text=profile.Brand;author.Text=profile.Author;
            description.Text=profile.Description;configuration.Text=profile.Configuration;
            try { SetImage(profile.PreviewImage??""); }
            catch(Exception error)
            {
                SetImage("");
                imagePath=profile.PreviewImage;
                WriteLog("Saved preview unavailable. Choose or remove the image before saving. "+error.Message);
            }
            metadataDirty=false;
        }

        private void SaveForFutureBuilds()
        {
            SaveProfile();
            metadataDirty=false;
            status.Text="Name and image saved for future builds. Apply to update the selected build.";
        }

        private SavedProjectOpening ReviewProfile()
        {
            var review=SavedProjectOpening.Open(project.FilePath,project.Identity.Id,
                BitConverter.ToString(project.OpenedSha256()).Replace("-","").ToLowerInvariant(),
                profilePin,project.SourceDocument,project.Identity.Namespace);
            if(review.ProfileSha256!=profilePin)throw PackageProfile.Stale();
            return review;
        }

        private void SaveProfile()
        {
            LastProfileSave=null;
            if(project==null)
                LastProfileSave=PackageProfile.Commit(null,profilePath,profilePin,name.Text,brand.Text,
                    author.Text,description.Text,configuration.Text,imagePath,imagePin);
            else
            {
                var review=ReviewProfile();
                LastProfileSave=PackageProfile.Save(review,name.Text,brand.Text,author.Text,
                    description.Text,configuration.Text,imagePath,imagePin);
            }
            profilePin=LastProfileSave.ProfileSha256;
            if(LastProfileSave.CleanupPending.Length!=0)
                WriteLog("Profile saved. Inspect retained files "+string.Join(", ",LastProfileSave.CleanupPending));
        }
        internal PackageRevisionReceipt LastRevision { get; private set; }
        private PackageRevisionReceipt pendingSelection;
        private async Task Apply()
        {
            LastRevision=null;
            LastSelection=null;
            if(!InspectDelivery(!explicitBuild,recoverMissing:false))throw new InvalidOperationException(status.Text);
            var parent=displayedBuild;
            var mods=settings.ModsDirectory;
            var output=string.IsNullOrWhiteSpace(settings.FrameOutput)?null:settings.FrameOutput;
            PackageRevision.ValidateWorker(settings.PythonExecutable,output);
            var progress=new Progress<string>(WriteLog);
            using(new PackageDeliveryInputs(parent))
            {
                SaveProfile();
                metadataDirty=false;
                var saved=LastProfileSave.ProfileSha256;
                var preview=LastProfileSave.PreviewSha256;
                LastRevision=project!=null
                    ? await PackageRevision.ApplyAsync(parent,settings.PythonExecutable,output,saved,preview,progress)
                    : await PackageRevision.CreateAsync(parent,settings.PythonExecutable,output,profilePath,saved,preview,
                        progress,CancellationToken.None);
            }
            var child=LastRevision.Child;
            pendingSelection=LastRevision;
            unappliedEdits=true;
            Action accept=null;
            try
            {
                LastSelection=PackageBuildSelection.CommitWithPreferences(child,1,
                    files=>accept=settings.PlanBuildSelection(files,child.ReceiptPath,child.ProjectPath,mods));
            }
            catch(Exception error)
            {
                throw new InvalidOperationException("revision_unselected: inspect the completed child before using Choose build. "+
                    child.ReceiptPath+" "+error.Message,error);
            }
            accept();
            pendingSelection=null;
            unappliedEdits=false;
            DisplayDelivery(child,!explicitBuild,LastSelection.SavedProject);
            if(LastSelection.CleanupPending.Length>0)
                WriteLog("Selection saved. Check retained files "+string.Join(", ",LastSelection.CleanupPending));
            ProjectChanged?.Invoke();
        }
        internal PackageInstallationReceipt LastInstallation { get; private set; }
        private async Task Install()
        {
            LastInstallation=null;
            if(!InspectDelivery(!explicitBuild,recoverMissing:false))throw new InvalidOperationException(status.Text);
            if(unappliedEdits)throw new InvalidOperationException("Apply the edited name/image to the selected build before installing it.");
            LastInstallation=await PackageInstallation.InstallAsync(displayedBuild,settings.PythonExecutable,
                settings.GameDirectory,reinstall.Checked,new Progress<string>(WriteLog));
            RefreshStatus();
            WriteLog("Installed ZIP verified. Reopen the vehicle selector; if it still shows the previous entry, reload the mod in BeamNG's Mod Manager or restart BeamNG.");
        }
        private async void Run(Func<Task> work)
        {
            if(busy)return;busy=true;inputs.Enabled=false;
            try{await work();}catch(Exception e){status.Text=e.Message;WriteLog(e.Message);}finally{busy=false;inputs.Enabled=true;}
        }
        private bool choosingBuild;
        internal Func<string> BuildPicker { get; set; }
        internal PackageBuildSelectionReceipt LastSelection { get; private set; }
        private void PickBuild()
        {
            if(busy||choosingBuild)return;
            LastSelection=null;
            choosingBuild=true;
            try
            {
                string path;
                if(BuildPicker!=null)path=BuildPicker();
                else
                {
                    using var picker=new OpenFileDialog {Filter="Build receipt|static_frame_build.json",InitialDirectory=settings.FrameOutput};
                    path=picker.ShowDialog(this)==DialogResult.OK?picker.FileName:null;
                }
                if(path!=null)ChooseBuild(path);
            }
            finally {choosingBuild=false;}
        }
        private void ChooseBuild(string path)
        {
            var mods=settings.SelectionModsDirectory(settings.Reload());
            var selected=PackageDeliveryInspection.Open(path,mods,project?.FilePath,expectedProjectId:project?.Identity.Id);
            if(project!=null && selected.Project.Identity.Namespace!=project.Identity.Namespace)
                throw new InvalidDataException("wrong_identity: reopen the expected vehicle project.");
            if(project!=null && selected.ProjectSha256!=BitConverter.ToString(project.OpenedSha256()).Replace("-","").ToLowerInvariant())
                throw new InvalidDataException("stale_project: refresh the manager before choosing a build.");
            var pending=pendingSelection;
            var recover=pending!=null && !metadataDirty && selected.ReceiptPath==pending.Child.ReceiptPath &&
                selected.ReceiptSha256==pending.Child.ReceiptSha256 && selected.ArchiveSha256==pending.Child.ArchiveSha256 &&
                selected.ProjectId==pending.Child.ProjectId && selected.ProjectSha256==pending.Child.ProjectSha256 &&
                pending.ProfilePath==profilePath && pending.ProfileSha256==profilePin && pending.PreviewSha256==imagePin &&
                SavedFileBatch.Pin(profilePath)==profilePin && (imagePin==null || SavedFileBatch.Pin(imagePath)==imagePin);
            Action accept=null;
            LastSelection=PackageBuildSelection.CommitWithPreferences(selected,1,
                files=>accept=settings.PlanBuildSelection(files,selected.ReceiptPath,selected.ProjectPath,mods));
            accept();
            if(recover){pendingSelection=null;unappliedEdits=false;}
            DisplayDelivery(selected,false,LastSelection.SavedProject);
            if(LastSelection.CleanupPending.Length>0)
                WriteLog("Selection saved. Check retained files "+string.Join(", ",LastSelection.CleanupPending));
            ProjectChanged?.Invoke();
        }
        private PackageDeliveryInspection InspectBuild(string path)=>
            PackageDeliveryInspection.Open(path,settings.ModsDirectory,project?.FilePath,expectedProjectId:project?.Identity.Id);
        private void RefreshStatus()=>InspectDelivery(!explicitBuild);
        private PackageDeliveryInspection displayedBuild;
        // Report validity independently of the input panel's temporary busy state.
        private bool InspectDelivery(bool followLatest,bool recoverMissing=true)
        {
            if(recoverMissing)displayedBuild=null;
            applyButton.Enabled=installButton.Enabled=false;
            PackageDeliveryInspection result;
            try
            {
                result=followLatest && project!=null
                    ? PackageDeliveryInspection.Latest(project.FilePath,settings.ModsDirectory,expectedProjectId:project.Identity.Id)
                    : InspectBuild(receipt.Text);
            }
            catch(FileNotFoundException error) when(error.Message.StartsWith("missing_build:",StringComparison.Ordinal))
            {
                if(recoverMissing && project!=null)
                {
                    project=project.ReloadSameProject();
                    if(followLatest){receipt.Text=project.LastBuildReceipt??"";explicitBuild=false;}
                }
                status.Text="No package available. Use Package calibrated mod, or choose an existing build receipt.";
                return false;
            }
            if(!recoverMissing)
            {
                if(displayedBuild==null||result.ReceiptPath!=displayedBuild.ReceiptPath||
                    result.ReceiptSha256!=displayedBuild.ReceiptSha256||result.ArchiveSha256!=displayedBuild.ArchiveSha256)
                    throw new InvalidDataException("stale_receipt: refresh the selected package and review the revision again.");
                if(project!=null&&result.ProjectSha256!=BitConverter.ToString(project.OpenedSha256()).Replace("-","").ToLowerInvariant())
                    throw new InvalidDataException("stale_project: reopen the saved project before changing its package.");
                if(result.InstalledPath!=displayedBuild.InstalledPath||result.InstalledSha256!=displayedBuild.InstalledSha256)
                    throw new InvalidDataException("stale_installation: refresh the mods directory before continuing.");
            }
            DisplayDelivery(result,followLatest);
            return true;
        }
        private void DisplayDelivery(PackageDeliveryInspection result,bool followLatest,VehicleProject saved=null)
        {
            displayedBuild=result;
            if(result.Project!=null)project=saved??result.Project;
            receipt.Text=result.ReceiptPath;explicitBuild=!followLatest;
            status.Text=result.Description;
            applyButton.Enabled=installButton.Enabled=true;
        }
        private void WriteLog(string message)=>log.AppendText(message+Environment.NewLine);
        private string commandRefusal;
        private void Guard(Action action)
        {
            try { action(); }
            catch(Exception error)
            {
                if(action==(Action)PickBuild||action==(Action)SaveForFutureBuilds||
                    action==(Action)CaptureViewport||action==(Action)CreateIndependentCopy||
                    action==(Action)ChooseImage||action==(Action)UseHullImage)commandRefusal=error.Message;
                status.Text=error.Message;
                WriteLog(error.Message);
            }
        }
        private Button Button(Control parent,string text,Action action)
        {var button=new Button {Text=text,AutoSize=true};button.Click+=(s,e)=>Guard(action);parent.Controls.Add(button);return button;}
        private static void AddField(TableLayoutPanel fields,string label,Control input)
        {var row=fields.RowCount++;fields.RowStyles.Add(new RowStyle(SizeType.AutoSize));fields.Controls.Add(new Label {Text=label,AutoSize=true,Margin=new Padding(3,6,3,6)},0,row);fields.Controls.Add(input,1,row);}
        private static void Open(string folder)
        {if(!Directory.Exists(folder))throw new DirectoryNotFoundException("Select an existing folder first.");Process.Start(new ProcessStartInfo(folder){UseShellExecute=true});}
    }
}
