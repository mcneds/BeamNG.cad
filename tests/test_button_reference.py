import json
from copy import deepcopy
from runpy import run_path
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "beamng.cad/UI"
GENERATOR = run_path(str(ROOT / "tools/generate-action-buttons.py"))
ADAPTERS = (UI / "RegisteredButton.cs").read_text(encoding="utf-8-sig")


class ButtonReferenceTests(unittest.TestCase):
    def setUp(self):
        self.buttons = json.loads((UI / "button_help.json").read_bytes())
        self.labels = {entry["label"] for entry in self.buttons}

    def test_planned_buttons_have_traceable_owners_and_acceptance_cases(self):
        register = json.loads((ROOT / "tools/api_campaign/control-routes.json").read_bytes())
        self.assertEqual(register["version"], 1)
        inventory = {button["id"]: button["coverage"] for button in self.buttons}
        contexts = {}
        for route in register["routes"]:
            with self.subTest(controls=route["controls"]):
                for field in ("effect", "check"):
                    self.assertTrue(route[field].strip())
                self.assertTrue(route["sites"])
                self.assertTrue(route["controls"])
                for site in route["sites"]:
                    owner, symbol = site.split(":", 1)
                    self.assertRegex(owner, r"^(?:(?:UI|Preparation|FramePipeline)/)?[A-Za-z]+(?:\.[A-Za-z]+)*$")
                    self.assertTrue(symbol.strip())
                    source = (UI.parent / (owner + ".cs")).read_text(encoding="utf-8-sig")
                    self.assertIn(symbol, source, site)
                for anchor in route["controls"]:
                    self.assertIn(anchor, inventory)
                    contexts.setdefault(anchor, []).append(route["sites"])
        planned = {key for key, coverage in inventory.items() if coverage == "planned"}
        self.assertEqual(planned - contexts.keys(), set())
        self.assertEqual({key for key, sites in contexts.items() if len(sites) > 1},
                         {"bind-reviewed-joint"})
        commands = {b["id"]: b for b in self.buttons}
        self.assertEqual(commands["bind-reviewed-joint"]["operations"], ["joint.bindReviewed", "driveline.bindJoint"])
        self.assertEqual(commands["bind-selected-joint"]["operations"], ["joint.bindReviewed"])
        self.assertEqual(commands["bind-joint-centre-and-axis"]["operations"], ["driveline.bindJoint"])
        for key in ("mirror-from-opposite-side", "remove-mirrored-point", "mirror-left-to-right", "mirror-right-to-left"):
            self.assertEqual(commands[key]["operations"], ["joint.mirrorPoints"])
        joint_sites = contexts["bind-reviewed-joint"]
        self.assertEqual(len(joint_sites), 2)
        self.assertTrue(any("UI/ComponentWorkflow.Driveline:BindRequested" in sites for sites in joint_sites))
        self.assertTrue(any("UI/ComponentWorkflow.Joints:BindJointCenter" in sites for sites in joint_sites))

    def test_shared_captions_retain_distinct_persistence_and_cancellation_paths(self):
        routes = json.loads((ROOT / "tools/api_campaign/control-routes.json").read_bytes())["routes"]
        required = {
            "set-sheet-thickness": ("MaterialsPage.PhysicalProperties:SelectPhysicalGroup",
                "MaterialsPage.PhysicalProperties:ResolvePropertiesDraft", "MaterialsPage.PhysicalProperties:properties.FocusThickness()",
                "ProjectWorkspace.Materials:SaveMaterialProperties", "ProjectWorkspace.Materials:SaveSheetThickness"),
            "accept-visual-only-with-excluded-mass": (
                "ComponentWorkflow:AcknowledgeVisualMass", "MaterialsPage.PhysicalProperties:ApplyPhysicalChanges()",
                "ProjectWorkspace.Materials:SaveMaterialProperties", "ProjectWorkspace.Materials:ReviewMaterialVisualMass"),
            "remove": ("ComponentWorkflow.Attachments:RemoveMountPoints", "ComponentWorkflow:RemoveConnection"),
            "refresh": ("ComponentWorkflow:ResolveAnchors();Save();RefreshLists()",),
            "check-definition": ("ComponentWorkflow.RackSetup:CheckJointDefinition", "ComponentWorkflow.Joints:ScanJoints"),
            "stop": ("ProjectWorkspace:StopTask", "FrameWorkflow:StopTask", "ComponentWorkflow.Drafts:StopTask",
                     "FrameWorkflow:()=>cancellation?.Cancel()"),
            "stop-search-check": ("FramePreviewWindow.Search:StopSearch",),
            "stop-update": ("FramePreviewWindow:CancelUpdate()", "FramePreviewWindow:pending?.Cancel()"),
            "approve-orientation-and-fixtures": ("FrameWorkflow:ReviewFixtures", "FixtureReview:review.Save(path)",
                "ComponentWorkflow.AutoConnect:new FixtureReview", "ComponentWorkflow.AutoConnect:SelectFrameBuild"),
            "prepare-actual-hull": ("FrameWorkflow:private async void Prepare()", "FrameWorkflow:SaveHullSettings"),
            "refit-on-existing-frame-graph": ("FrameWorkflow:requestedFixedGeneration", "FrameWorkflow:settings.Save()"),
            "use-current-selection": ("FrameWorkflow:CaptureSelection", "FrameWorkflow:BeginDefinition", "FrameWorkflow:SaveDefinition"),
            "remove-assignment": ("FrameWorkflow:RemoveFrameAssignment", "FrameWorkflow:BeginDefinition", "FrameWorkflow:SaveDefinition"),
            "reset-hull-defaults": ("HullOptionsPanel:ResetHullSettings", "FrameWorkflow:OptionsChanged", "FrameWorkflow:SaveHullSettings"),
            "stop-task": ("ComponentWorkflow:StopComponentTask", "ComponentWorkflow.Drafts:StopTask"),
            "capture-selection": ("ComponentWorkflow.Joints:geometry.CaptureRequested", "ComponentWorkflow.Joints:PersistProject()"),
            "clear-selection": ("ComponentWorkflow.Joints:geometry.ClearRequested", "ComponentWorkflow.Joints:PersistProject()"),
            "keep-current-values": ("CoiloverProcedurePanel:ReviewMeasurement",),
            "use-measured-values": ("CoiloverProcedurePanel:fields.ApplyMeasurement",),
            "save-spring-geometry-settings": ("ComponentWorkflow.Joints:geometry.ReadSettings",),
        }
        for anchor, expected in required.items():
            with self.subTest(anchor=anchor):
                sites = {site for route in routes if anchor in route["controls"] for site in route["sites"]}
                self.assertFalse({"UI/" + owner for owner in expected} - sites)
        joints = (UI / "ComponentWorkflow.Joints.cs").read_text(encoding="utf-8-sig")
        save = joints.index("message=change(owner);")
        self.assertLess(joints.index("PersistProject();", save), joints.index("afterSave?.Invoke(owner)", save))
        materials = (UI / "MaterialsPage.PhysicalProperties.cs").read_text(encoding="utf-8-sig")
        self.assertIn("if (physicalOwner != null && ApplyPhysicalChanges()) ReviewVisualMassRequested?.Invoke", materials)

    def test_material_actions_resolve_pending_properties_before_checking_the_audit(self):
        routes = json.loads((ROOT / "tools/api_campaign/control-routes.json").read_bytes())["routes"]
        for key in ("apply-thickness", "set-sheet-thickness", "coilover-mass-material",
                    "use-solidworks-material-for-selected-bodies", "reset-selected-coilover-groups-to-solidworks-materials",
                    "steel-7-850-kg-m", "6061-aluminum-2-700-kg-m"):
            sites = next(route["sites"] for route in routes if key in route["controls"])
            self.assertIn("UI/MaterialsPage.PhysicalProperties:ResolvePropertiesDraft", sites)
            self.assertIn("UI/ProjectWorkspace.Materials:SaveMaterialProperties", sites)
            if "thickness" not in key:
                self.assertIn("UI/ProjectWorkspace.Materials:MarkMaterialsStale", sites)
        workspace = (UI / "ProjectWorkspace.Materials.cs").read_text(encoding="utf-8-sig")
        apply = workspace.split("private bool SaveMaterialProperties(", 1)[1].split("private void SaveCoiloverMassMaterials(", 1)[0]
        self.assertLess(apply.index("context.Project.Save()"), apply.index("MarkMaterialsStale("))
        invalidate = workspace.split("private void MarkMaterialsStale(", 1)[1].split("}", 1)[0]
        self.assertIn("materialsStamp = null", invalidate)
        override = workspace.split("private void SaveCoiloverMassMaterials(", 1)[1].split("private bool SaveSheetThickness(", 1)[0]
        self.assertLess(override.index("materials.ResolvePropertiesDraft()"), override.index("RequireMaterialAudit(rows)"))
        self.assertLess(override.index("RequireMaterialAudit(rows)"), override.index("ProjectMassEdit.SetCoiloverMaterial("))
        audit = workspace.split("private string RequireMaterialAudit(", 1)[1].split("private void ShowMassChange(", 1)[0]
        for guard in ("materialsStamp != session.Model.GetUpdateStamp()", "row.AssemblyConfiguration != session.Configuration",
                      "SameDocument(row.Document, session.Project.SourceDocument)", "materialAuditRows.Contains(row)",
                      "row.ProjectId != materialAuditProject.Identity.Id", "materialAuditProject.OpenedSha256()"):
            self.assertIn(guard, audit)
        sheet = workspace.split("private bool SaveSheetThickness(", 1)[1].split("catch(", 1)[0]
        self.assertLess(sheet.index("RequireMaterialAudit(rows)"), sheet.index("ProjectMassEdit.SetSheetThickness("))
        self.assertNotIn("context.Project.Save()", sheet + override)
        editor = (UI / "MaterialsPage.PhysicalProperties.cs").read_text(encoding="utf-8-sig")
        dialog = editor.split("if(!ResolvePropertiesDraft())return;", 1)[1]
        self.assertLess(dialog.index("RegisteredButton.ApplyThickness()"), dialog.index("SheetThicknessRequested?.Invoke("))

    def test_frame_definition_edits_use_the_reviewed_selection_and_revision(self):
        self.assertEqual({row["id"] for row in self.buttons if "frame.editDefinition" in row.get("operations", [])},
                         {"use-current-selection", "remove-assignment", "reset-hull-defaults"})
        workflow = (UI / "FrameWorkflow.cs").read_text(encoding="utf-8-sig")
        self.assertIn("return FrameDefinitionEdit.Begin(app, sourceDocument, sourceConfiguration, stamp,", workflow)
        self.assertIn("preparation.Revision, frame?.Id, mode", workflow)
        self.assertIn("LastFrameEdit = edit.Commit()", workflow)
        self.assertIn('SaveDefinition(BeginDefinition("remove"))', workflow)
        self.assertIn('SaveDefinition(BeginDefinition("hull"))', workflow)
        start = workflow.index('var edit = BeginDefinition("capture")')
        confirm = workflow.index("MessageBox.Show(this,edit.Summary", start)
        self.assertLess(confirm, workflow.index("SaveDefinition(edit)", start))
        for bypass in ("preparation.Save(frame)", "preparation.Assignments.RemoveAll", "JsonFile.Write(PreparationFile.FileName"):
            self.assertNotIn(bypass, workflow)

    def test_frame_diagnostic_request_is_independent_of_the_verification_selection(self):
        workflow = (UI / "FrameWorkflow.cs").read_text(encoding="utf-8-sig")
        self.assertIn('"Verify in BeamNG",()=>RunCalibration(true)', workflow)
        self.assertIn('"Run diagnostics in BeamNG",()=>RunCalibration(true,true)', workflow)
        self.assertIn('diagnostic?"full":verificationMode.SelectedIndex==0?"quick":"full"', workflow)
        builder = (UI.parent / "FramePipeline/CalibrationBuilder.cs").read_text(encoding="utf-8-sig")
        self.assertIn('" --verification "+mode+(diagnostic?" --diagnostic":"")', builder)

    def test_driveline_draft_routes_and_effects(self):
        cases = {
            "driveline.prepareDraft": {"new-empty-graph", "load-4wd-sample", "import-reviewed-graph"},
            "driveline.editDraft": {"fill-missing-4wd-sample-ratios", "add-device", "save-settings",
                                    "add-launch-clutch", "use-a-wheel-halfshaft", "split-section",
                                    "remove-driveline-selection"},
        }
        for operation, controls in cases.items():
            self.assertEqual({row["id"] for row in self.buttons if operation in row.get("operations", [])}, controls)
        panel = (UI / "DrivelinePanel.cs").read_text(encoding="utf-8")
        drafts = (UI / "DrivelinePanel.Drafts.cs").read_text(encoding="utf-8")
        inspector = (UI / "DrivelinePanel.Inspector.cs").read_text(encoding="utf-8")
        palette = (UI / "DrivelinePanel.Palette.cs").read_text(encoding="utf-8")
        self.assertIn("RegisteredButton.LoadDrivelineSample(this).AsStripButton()", panel)
        for route in ("NewDrivelineGraph", "ImportDrivelineGraph", "FillSampleRatios"):
            self.assertIn(f"RegisteredButton.{route}(this).AsMenuItem()", panel)
        self.assertIn('Stage("add",', palette)
        self.assertIn('Stage("settings",', inspector)
        for action in ("clutch", "halfshaft", "split", "remove", "ratios"):
            self.assertIn(f'Stage("{action}",', drafts)
        for method in ("Prepare", "Edit"):
            self.assertEqual(drafts.count("DrivelineDraft." + method + "("), 1)
        self.assertEqual(drafts.count("project.Identity.Id, DraftProjectSha256"), 2)
        source = panel + inspector + palette + drafts
        for bypass in ("DrivelineTemplates.CreatePreAuditFourWheelDrive(", "DrivelineEditing.InsertLaunchClutch(",
                       "DrivelineEditing.AddDevice(", "DrivelineEditing.Remove(", "DrivelineEditing.Split("):
            self.assertNotIn(bypass, source)
        owner = (UI.parent / "Preparation/DrivelineDraft.cs").read_text(encoding="utf-8")
        for write in ("File.Write", ".Save(", ".PlanSave(", "DrivelineEdit.Apply("):
            self.assertNotIn(write, owner)

    def test_graph_commit_uses_the_reviewed_project_revision(self):
        row = next(b for b in self.buttons if b["id"] == "apply-driveline-changes")
        self.assertEqual(row["operations"], ["driveline.applyGraph"])
        panel = (UI / "DrivelinePanel.cs").read_text(encoding="utf-8-sig")
        self.assertIn("RegisteredButton.ApplyDrivelineChanges(this).AsStripButton()", panel)
        self.assertLess(panel.index("if (HasChanges && !force && !switched) return;"),
                        panel.index("DraftProjectSha256 = value?.OpenedRevision"))
        self.assertLess(panel.index("ApplyRequested(draft.Copy())"), panel.index("DrivelineCanvasLayout.Save("))
        source = (UI / "ComponentWorkflow.Driveline.cs").read_text(encoding="utf-8-sig")
        handler = source.split("private void ApplyDrivelineGraph(", 1)[1].split("private void RemoveUnused", 1)[0]
        self.assertEqual(handler.count("DrivelineEdit.Apply("), 1)
        self.assertIn("drivelinePanel.DraftProjectSha256", handler)
        self.assertIn("project = result.SavedProject", handler)
        for bypass in ("PersistProject(", ".Save(", "project.Driveline =", "File.Write", "ModPackage.Hash("):
            self.assertNotIn(bypass, handler)

    def test_graph_check_uses_the_saved_graph_and_owning_document(self):
        row = next(button for button in self.buttons if button["id"] == "check-graph")
        self.assertEqual(row["operations"], ["driveline.checkGraph"])
        panel = (UI / "DrivelinePanel.cs").read_text(encoding="utf-8-sig")
        self.assertIn("RegisteredButton.CheckDrivelineGraph(this).AsStripButton()", panel)
        self.assertIn("if (ResolveChanges() && !OfferLaunchClutchRepair()) CheckRequested?.Invoke();", panel)
        workflow = (UI / "ComponentWorkflow.Driveline.cs").read_text(encoding="utf-8-sig")
        self.assertIn("drivelinePanel.CheckRequested += CheckDrivelineGraph;", workflow)
        handler = workflow.split("private void CheckDrivelineGraph()", 1)[1].split("private void ObserveShaftSelection", 1)[0]
        self.assertEqual(handler.count("DrivelineCheck.RunAsync("), 1)
        self.assertIn("project.OpenedRevision, selection.Document, selection.Configuration, model.GetUpdateStamp()", handler)
        self.assertIn("project = receipt.SavedProject", handler)
        for bypass in ('WorkerRun("driveline-check"', "RefreshDrivelineReferences("):
            self.assertNotIn(bypass, workflow)
        for bypass in ("PersistProject(", ".Save(", "File.Write", "ModPackage.Hash("):
            self.assertNotIn(bypass, handler)

    def test_interface_choices_and_historical_links(self):
        inventory = {button["id"]: button["coverage"] for button in self.buttons}
        for anchor in ("open-suspension-setup", "inspect-device", "name-and-settings", "keep-current-values", "select-shown-missing-materials", "browse",
                       "discard-changes", "continue-with-imported-template", "refresh-companion-geometry"):
            self.assertEqual(inventory[anchor], "interface", anchor)
        for anchor in ("save-settings", "apply-driveline-changes", "use-measured-values",
                       "save-spring-geometry-settings", "components-mounts"):
            self.assertNotEqual(inventory[anchor], "interface", anchor)
        register = json.loads((ROOT / "tools/api_campaign/control-routes.json").read_bytes())
        page = (ROOT / "website/src/content/docs/reference/add-in-buttons.mdx").read_text(encoding="utf-8")
        self.assertEqual(set(register["retired"]), {"convert-current-layout", "capture-draft-points"})
        for anchor in register["retired"]:
            self.assertNotIn(anchor, inventory)
            self.assertEqual(page.count(f'<section id="{anchor}">'), 1)
        routes = json.loads((ROOT / "tools/campaigns/areas/architecture/commands.json").read_bytes())["routes"]
        self.assertEqual(routes["ConfirmCapture"]["variantOf"], "CaptureMountPoints")
        self.assertEqual(routes["ConfirmCapture"]["count"], 2)
        for name in ("CaptureMountPoints", "ConfirmCapture"):
            self.assertEqual(routes[name]["id"], "capture")
            self.assertEqual(routes[name]["operations"], ["component.captureMountPoints"])

    def test_open_saved_routes_through_public_loader(self):
        for key in ("open-saved-project", "resume-current-assembly", "open-saved-project-from-template"):
            button = next(row for row in self.buttons if row["id"] == key)
            self.assertEqual(button["operations"], ["project.openSaved"])
        for name in ("ComponentWorkflow", "ProjectWorkspace"):
            code = (UI / (name + ".cs")).read_text(encoding="utf-8-sig")
            start = code.index(" OpenProject()")
            handler = code[start:code.index("private ", start)]
            self.assertIn("SavedProjectOpening.Open(", handler)
            self.assertNotIn("VehicleProject.Load(", handler)
        self.assertIn("SavedProjectOpening.Resume(", code)

    def test_links_and_operation_mappings(self):
        catalog = json.loads((UI.parent / "FramePipeline/api_operations.json").read_bytes())
        operations = {op["id"] for op in catalog["operations"]}
        self.assertEqual(len(self.buttons), len({b["id"] for b in self.buttons}))
        for b in self.buttons:
            with self.subTest(button=b["id"]):
                self.assertRegex(b["id"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
                self.assertTrue(b["description"].strip())
                self.assertLessEqual(set(b.get("operations", [])), operations)
                self.assertIn(b["coverage"], ["public", "interface", "planned"])
                self.assertEqual(b["coverage"] == "public", bool(b.get("operations")))

    def test_fresh_project_dialogs_route_through_the_shared_owner(self):
        for anchor in ("choose-project-location", "new-from-cad", "start-fresh-from-cad"):
            row = next(b for b in self.buttons if b["id"] == anchor)
            self.assertEqual(row["operations"], ["project.createFresh"])
        for name, method in (("ProjectWorkspace.cs", "private void NewProject()"), ("ComponentWorkflow.cs", "private Task StartFreshProject()")):
            source = (UI / name).read_text(encoding="utf-8-sig")
            handler = source.split(method, 1)[1].split("\n        }", 1)[0]
            self.assertLess(handler.index("FreshProjectCreation.Review("), handler.index(".ShowDialog"))
            self.assertIn("creation.Create(", handler)
            self.assertNotIn("VehicleProject.CreateFresh(", handler)
            self.assertNotIn("seed.StartFresh(", handler)

    def test_template_import_pins_before_opening_picker_and_uses_offline_owner(self):
        row = next(b for b in self.buttons if b["id"] == "import-physics-template")
        self.assertEqual(row["operations"], ["project.importPhysicsTemplate"])
        source = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        handler = source.split("private async Task ImportPhysicsTemplate()", 1)[1].split("private async Task ", 1)[0]
        self.assertLess(handler.index("ModPackage.Hash(path)"), handler.index("dialog.ShowDialog"))
        self.assertIn("PhysicsTemplateImport.ApplyAsync(", handler)
        for private_route in ("WorkerRun", "File.WriteAllBytes", "project.Save"):
            self.assertNotIn(private_route, handler)

    def test_template_reset_routes_to_the_offline_owner(self):
        row = next(b for b in self.buttons if b["id"] == "reset-to-imported-template")
        self.assertEqual(row["operations"], ["project.resetImportedTemplate"])
        source = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        handler = source.split("private async Task ResetPhysicsTemplate()", 1)[1].split("private Task ", 1)[0]
        self.assertIn("ImportedTemplateReset.ApplyAsync(", handler)
        self.assertNotIn("WorkerRun", handler)
        self.assertNotIn("new TemplateProjectReset", handler)

    def test_both_packaging_buttons_use_the_native_owner(self):
        button = next(b for b in self.buttons if b["id"] == "package-saved-appearances")
        self.assertEqual(button["operations"], ["component.packageAppearances"])
        source = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        self.assertEqual(source.count("RegisteredButton.PackageSavedAppearances(this)"), 2)
        self.assertIn("PackageSavedAppearances() => Run(PackageAppearances)", ADAPTERS)
        handler = source.split("private async Task PackageAppearances()", 1)[1].split("private Task ", 1)[0]
        self.assertIn("AppearancePackaging.PackageAsync(", handler)
        for private_route in ("RunWorker", "ExportAsync", "CaptureSteeringAppearance", "ExportCoilover"):
            self.assertNotIn(private_route, handler)

    def test_alignment_dialog_submits_a_pinned_offline_edit(self):
        for row in ("align-appearance", "apply-alignment"):
            self.assertEqual(next(b for b in self.buttons if b["id"] == row)["operations"], ["component.alignAppearance"])
        source = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        handler = source.split("private Task AlignAppearance()", 1)[1].split("private async Task RecalibrateProperties()", 1)[0]
        self.assertLess(handler.index("ModPackage.Hash(path)"), handler.index("dialog.ShowDialog"))
        self.assertIn("AppearanceAlignment.Apply(path,pin,", handler)
        for private_write in ("component.AppearanceTransform=", "project.Save(", "Math.Cos("):
            self.assertNotIn(private_write, handler)

    def test_visual_assignment_button_uses_the_native_edit(self):
        row = next(b for b in self.buttons if b["id"] == "save-visual-assignment")
        self.assertEqual(row["operations"], ["component.saveVisualAssignment"])
        source = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        handler = source.split("private Task ReplaceAppearance()", 1)[1].split("private async Task PackageAppearances()", 1)[0]
        self.assertIn("VisualAssignmentEdit.Begin(", handler)
        self.assertIn(".Commit()", handler)
        self.assertNotIn("ComponentAssignments.Appearance(", handler)
        self.assertNotIn("project.Save(", handler)

    def test_new_component_dialog_uses_pinned_group_creation(self):
        for anchor in ("new-component", "create-new-group"):
            row = next(b for b in self.buttons if b["id"] == anchor)
            self.assertEqual(row["operations"], ["component.createGroup"])
        source = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        handler = source.split("private Task NewTaggedGroup()", 1)[1].split("private void LoadParameters()", 1)[0]
        self.assertIn("ComponentGroupCreation.Begin(", handler)
        self.assertIn("creation.Create(", handler)
        self.assertNotIn("ComponentAssignments.CreateNamedGroup(", handler)
        self.assertNotIn("project.Save(", handler)

    def test_delivery_manager_follows_the_latest_or_inspects_the_selected_receipt(self):
        entries = {item["id"]: item for item in self.buttons}
        for key in ("refresh-status", "follow-latest-package"):
            self.assertEqual(entries[key]["operations"], ["package.inspectDelivery"])
        manager = (UI / "ModManager.cs").read_text(encoding="utf-8-sig")
        self.assertIn("FollowLatestPackage() => Guard(() => InspectDelivery(true))", ADAPTERS)
        self.assertIn("RefreshStatus() => Guard(RefreshStatus)", ADAPTERS)
        self.assertEqual(entries["choose-build"]["operations"], ["package.selectBuild"])
        self.assertIn("ChooseBuild() => Guard(PickBuild)", ADAPTERS)
        self.assertIn("RegisteredButton.ChooseBuild(this)", manager)
        selection = manager.split("private void ChooseBuild(string path)", 1)[1].split("private PackageDeliveryInspection", 1)[0]
        self.assertIn("project.OpenedSha256()", selection)
        self.assertLess(selection.index("PackageBuildSelection.CommitWithPreferences("), selection.index("DisplayDelivery("))
        self.assertNotIn("RememberBuild()", selection)
        self.assertEqual(entries["install-selected-build"]["operations"], ["package.install"])
        self.assertIn("RegisteredButton.InstallSelectedBuild(this)", manager)
        self.assertIn("InstallSelectedBuild() => Run(Install)", ADAPTERS)
        install = manager.split("private async Task Install()", 1)[1].split("private async void Run(", 1)[0]
        self.assertLess(install.index("InspectDelivery("), install.index("PackageInstallation.InstallAsync(displayedBuild"))
        self.assertNotIn("RememberBuild()", install)
        self.assertNotIn("StaticFrameBuilder.InstallAsync(", manager)
        self.assertEqual(entries["apply-to-selected-build"]["operations"], ["package.saveProfile", "package.applyProfile", "package.selectBuild"])
        self.assertIn("RegisteredButton.ApplySelectedBuild(this)", manager)
        self.assertIn("ApplySelectedBuild() => Run(Apply)", ADAPTERS)
        apply = manager.split("private async Task Apply()", 1)[1].split("private async Task Install()", 1)[0]
        self.assertLess(apply.index("InspectDelivery("), apply.index("SaveProfile()"))
        self.assertLess(apply.index("PackageRevision.ApplyAsync("), apply.index("PackageBuildSelection.CommitWithPreferences("))
        self.assertNotIn("CustomizeForProjectAsync(", manager)
        self.assertNotIn("RememberBuild()", manager)
        self.assertNotIn("StaticFrameBuilder.InstallAsync(", (UI.parent / "MainSwAddIn.cs").read_text(encoding="utf-8-sig"))
        for fragment in ("RegisteredButton.FollowLatestPackage(this)", "RegisteredButton.RefreshStatus(this)",
                         "PackageDeliveryInspection.Latest(", "PackageDeliveryInspection.Open(", "status.Text=result.Description"):
            self.assertIn(fragment, manager)

    def test_manager_routes_project_copy_and_view_capture(self):
        buttons = {row["id"]: row for row in self.buttons}
        manager = (UI / "ModManager.cs").read_text(encoding="utf-8-sig")
        self.assertEqual(buttons["capture-solidworks-viewport"]["operations"], ["package.captureViewport"])
        self.assertEqual(buttons["create-independent-mod-copy"]["operations"], ["package.copyProject"])
        copy = manager.split("private void CreateIndependentCopy()", 1)[1].split("private void CaptureViewport()", 1)[0]
        self.assertIn("PackageCopy.Create(review,WorkstationPreferences.Review(settings)", copy)
        self.assertIn("ViewportThumbnail.Capture(application,review,document,configurationName,stamp", manager)
        self.assertIn("defaultsSha256:review==null?profilePin:null", manager)
        self.assertNotIn("ViewportThumbnail.CaptureDefaults", manager)
        for bypass in (".Fork(", "SaveProfile(", "settings.Save(", "File.Write"):
            self.assertNotIn(bypass, copy)
        self.assertNotIn(".SaveBMP(", manager)

    def test_manager_saves_reviewed_profiles_and_keeps_preview_removal_local(self):
        buttons = {row["id"]: row for row in self.buttons}
        self.assertEqual(buttons["remove-image"]["coverage"], "interface")
        self.assertEqual(buttons["save-for-future-builds"]["operations"], ["package.saveProfile"])
        manager = (UI / "ModManager.cs").read_text(encoding="utf-8-sig")
        self.assertIn('Button(actions,"Remove image",()=>SetImage(""));', manager)
        self.assertIn("RegisteredButton.SaveModProfile(this)", manager)
        self.assertIn("SaveModProfile() => Guard(SaveForFutureBuilds)", ADAPTERS)
        route = manager.split("private SavedProjectOpening ReviewProfile()", 1)[1].split("private async Task Apply()", 1)[0]
        self.assertIn("var review=ReviewProfile()", route)
        for key in ("choose-image", "use-hull-image"):
            self.assertEqual(buttons[key]["operations"], ["package.createPreview"])
        self.assertIn("PackagePreview.Create(ReviewProfile(),file,hash,build)", manager)
        self.assertIn("lineage.Resolve(build)", manager)
        self.assertIn("displayedBuild.ReceiptSha256", manager)
        self.assertNotIn("ModPackage.HullImage(", manager)
        self.assertNotIn("ModPackage.ImportImage(", manager)
        self.assertIn("SavedProjectOpening.Open(project.FilePath,project.Identity.Id,", route)
        self.assertIn("project.OpenedSha256()", route)
        self.assertIn("profilePin,project.SourceDocument,project.Identity.Namespace", route)
        self.assertIn("PackageProfile.Save(review,", route)
        self.assertIn("imagePath,imagePin", route)
        self.assertNotIn(".Save(profilePath)", manager)

    def test_open_companion_uses_the_lineage_checked_public_operation(self):
        entry = next(item for item in self.buttons if item["id"] == "open-companion")
        self.assertEqual(entry["operations"], ["companion.openLinked"])
        workflow = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        route = workflow.split("private Task OpenCompanion()", 1)[1].split("private Task RefreshCompanionAppearances", 1)[0]
        self.assertIn("CompanionOpening.Open(", route)
        self.assertIn("project.OpenedSha256()", route)
        self.assertIn("expectedProjectId:project.Identity.Id", route)
        self.assertIn("expectedNamespace:project.Identity.Namespace", route)
        self.assertIn("RequestOpenCompanion()=>Run(OpenCompanion,false,false)", workflow)
        self.assertNotIn("OpenDoc6(", route)
        self.assertNotIn("VehicleProject.Load(", route)

    def test_workspace_opens_the_reviewed_destination_through_registered_commands(self):
        entries = {item["id"]: item for item in self.buttons}
        for key in ("open-source-project", "open-current-companion"):
            self.assertEqual(entries[key]["operations"], ["companion.reviewWorkspace", "companion.openWorkspace"])
        for factory, destination in (("OpenSourceProject", "true"), ("OpenCurrentCompanion", "false"),
                                     ("OpenSelectedCompanion", "false")):
            self.assertIn(f"IProjectWorkspaceCommands.{factory}() => OpenLinkedPair({destination})", ADAPTERS)
        session = (UI / "ProjectSession.cs").read_text(encoding="utf-8-sig")
        self.assertIn("CompanionOpening.ReviewWorkspace(Project.FilePath, pin, destination", session)
        links = (UI / "ProjectWorkspace.Links.cs").read_text(encoding="utf-8-sig")
        route = links.split("private void OpenLinkedPair(", 1)[1].split("internal static class ProjectLinkDialog", 1)[0]
        self.assertIn("CompanionOpening.OpenWorkspace(app, review)", route)
        for bypass in ("OpenDoc6(", "ActivateDoc3(", "session.RefreshEdition()", "CheckProjectAssembly("):
            self.assertNotIn(bypass, route)

    def test_locate_companion_commits_only_the_reviewed_pair(self):
        entry = next(item for item in self.buttons if item["id"] == "locate-existing-companion")
        self.assertEqual(entry["operations"], ["companion.attach"])
        self.assertEqual(entry["coverage"], "public")
        page = (UI / "ProjectWorkspace.Links.cs").read_text(encoding="utf-8-sig")
        workflow = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        self.assertIn("companionLinks.Locate(this, project)", workflow)
        self.assertIn("companionLinks.Locate(this, session.Project)", page)
        self.assertIn("CompanionAttachment.Review(project.FilePath, pin, path, project.Identity.Id, project.Identity.Namespace)", page)
        self.assertIn("Confirm(owner, message) ? proposed.Commit() : null", page)
        for bypass in ("CompanionAssemblyLink.Attach(", "CompanionAssemblyLink.Register(", "JsonFile.Write("):
            self.assertNotIn(bypass, page)

    def test_driveline_datum_commands_use_the_pinned_assembly(self):
        buttons = {row["id"]: row for row in self.buttons}
        self.assertEqual(buttons["show-cad"]["operations"], ["component.showAssignment"])
        for operation, controls in {
            "driveline.editDatum": {"clear-axis-point", "capture-input", "capture-output", "capture-reaction-axis-point",
                                   "capture-port-centre", "capture-port-centre-as-midpoint", "capture-port-axis-point"},
            "driveline.measureShaft": {"measure-shaft", "capture-shaft-axis", "capture-input-cap", "capture-output-cap",
                                      "save-shaft-measurement", "cancel-measurement"},
        }.items():
            self.assertEqual({key for key, row in buttons.items() if operation in row.get("operations", [])}, controls)
        editor = (UI / "ComponentWorkflow.Driveline.cs").read_text(encoding="utf-8-sig")
        for route in ("ComponentAssignmentApi.Show(", "DrivelineDatums.Apply(", "ShaftMeasurementEdit.Begin(",
                      "RequireCurrentMeasurement().Preview(", "RequireCurrentMeasurement().ShaftId",
                      "shaftEdit.ProjectPath", "shaftEdit.ProjectId", "shaftEdit.VehicleNamespace",
                      "project.OpenedRevision == shaftEdit.InputProjectSha256",
                      "shaftEdit.Capture(", "shaftEdit.Commit()", "shaftEdit?.Cancel()"):
            self.assertIn(route, editor)
        for bypass in ("selection.Show(", ".CaptureShaftDatum(", "project.Anchors.Add", ".Measurement=",
                       ".AxisAnchor=", "Save();", "PersistProject(", "File.Write"):
            self.assertNotIn(bypass, editor)

    def test_workstation_edits_use_one_reviewed_writer(self):
        self.assertEqual({b["id"] for b in self.buttons if "settings.apply" in b.get("operations", [])},
                         {"apply-settings", "choose-build-directory"})
        panel = (UI / "SettingsPanel.cs").read_text(encoding="utf-8-sig")
        frame = (UI / "FrameWorkflow.cs").read_text(encoding="utf-8-sig")
        choose = frame.split("private void ChooseBuildDirectory()", 1)[1].split("private Button AddButton(", 1)[0]
        self.assertIn("WorkstationPreferences.Apply(review, edits)", panel)
        self.assertIn("var reviewed = outputReview;", choose)
        self.assertIn("ReferenceEquals(settings, reviewed.Owner)", choose)
        self.assertIn("WorkstationPreferences.Apply(reviewed,", choose)
        self.assertIn("checkBuildDirectory:true", choose)
        for bypass in (".Save()", "BuildStorage.EnsureDirectory", "File.Write", "settings.FrameOutput="):
            self.assertNotIn(bypass, panel)
            self.assertNotIn(bypass, choose)

    def test_joint_decisions_use_the_saved_revision(self):
        buttons = {row["id"]: row for row in self.buttons}
        editor = (UI / "ComponentWorkflow.Joints.cs").read_text(encoding="utf-8-sig")
        for key, method in (("capture-selected-cad-point", "CapturePoint"),
                            ("approve-joint", "Approve"), ("highlight-cad", "Show"), ("save-parameters", "SetParameters")):
            self.assertEqual(buttons[key]["operations"], ["joint." + method[0].lower() + method[1:]])
            self.assertIn("JointBindings." + method + "(", editor)
        for bypass in ("joint.Status=\"approved\"", "project.Anchors.Add(", "project.JointWorkspace.Parameters="):
            self.assertNotIn(bypass, editor)
        self.assertNotIn("project.JointWorkspace.Parameters=editor.Values",
                         (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig"))

    def test_removals_use_reviewed_project_and_companion_operations(self):
        entries = {row["id"]: row for row in self.buttons}
        for key in ("remove", "remove-component"):
            self.assertEqual(entries[key]["operations"], ["project.removeSelection"])
        workflow = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        mounts = (UI / "ComponentWorkflow.Attachments.cs").read_text(encoding="utf-8-sig")
        self.assertIn("ProjectRemoval.Apply(review,kind,selected,cancel.Token)", workflow)
        dispatch = workflow.split("private void RunRemoval(", 1)[1].split("private string[] ConnectionTarget", 1)[0]
        self.assertLess(dispatch.index("var requested=targets()"), dispatch.index("Run(()=>"))
        self.assertLess(dispatch.index("!requested.SequenceEqual(targets())"), dispatch.index("return action()"))
        self.assertEqual(ADAPTERS.count("=> RunRemoval("), 3)
        self.assertIn('RemoveSaved("component",', workflow)
        self.assertIn('RemoveSaved("connection",', workflow)
        self.assertIn('RemoveSaved("anchors",', mounts)
        review = (UI / "ComponentWorkflow.CompanionBodyRemoval.cs").read_text(encoding="utf-8-sig")
        for key in ("recover-and-hide", "remove-and-hide"):
            self.assertEqual(entries[key]["operations"], ["component.excludeCopiedBodies"])
        self.assertIn("CompanionBodyExclusion.Begin(app, project.FilePath, project.OpenedRevision", review)
        self.assertIn("recovery ? RegisteredButton.RecoverAndHide() : RegisteredButton.RemoveAndHide()", review)
        self.assertLess(review.index("if (!ConfirmBodyRemoval("), review.index("edit.Commit()"))

    def test_frame_moves_commit_the_reviewed_pair_of_files(self):
        self.assertEqual({b["id"] for b in self.buttons if "frame.moveBodies" in b.get("operations", [])},
                         {"move-selection-to-frame", "move-selection-to-tabs"})
        editor = (UI / "FrameWorkflow.cs").read_text(encoding="utf-8-sig")
        handler = editor.split("private void MoveFrameBodies(bool toTabs)", 1)[1].split("private void SaveOptions()", 1)[0]
        self.assertLess(handler.index("FrameBodyMove.Begin("), handler.index("MessageBox.Show("))
        self.assertLess(handler.index("MessageBox.Show("), handler.index("LastBodyMove = move.Commit()"))
        self.assertIn("frame.Id, preparation.Revision, current.FilePath, current.Identity.Id, current.OpenedRevision", handler)
        self.assertIn("settings.Reload().ResumeSaved(sourceDocument).Project", handler)
        self.assertNotIn("ProjectForDocument(", handler)
        for bypass in ("ComponentAssignments.Physical(", ".Save(", "File.Replace(", "File.Write", "JsonFile.Write("):
            self.assertNotIn(bypass, handler)

    def test_frame_attachment_drafts_and_fastener_parameters_have_separate_owners(self):
        buttons = {row["id"]: row for row in self.buttons}
        self.assertEqual(buttons["frame-attachments"]["operations"], ["frame.inspectAttachments"])
        self.assertEqual(buttons["save-all"]["operations"], ["frame.saveAttachments"])
        self.assertEqual(buttons["fastener-settings"]["coverage"], "interface")
        editor = (UI / "ComponentWorkflow.AttachmentChecklist.cs").read_text(encoding="utf-8-sig")
        self.assertIn("AttachmentModes.Inspect(app,", editor)
        self.assertIn("LastAttachmentSave = AttachmentModes.Save(review, choices)", editor)
        self.assertIn("project.AcceptFrameAttachments(LastAttachmentSave)", editor)
        for bypass in ("PersistProject(", ".Save()", ".FrameAttachment =", ".WeldReviewFingerprint =", "File.Write"):
            self.assertNotIn(bypass, editor)
        fasteners = (UI / "FastenerEditor.cs").read_text(encoding="utf-8-sig")
        toggle = fasteners.split("settings.Click +=", 1)[1].split("};", 1)[0]
        self.assertIn("advanced.Visible = !advanced.Visible;", toggle)
        self.assertNotIn("SaveRequested", toggle)
        self.assertIn("save.Click += (sender, args) => SaveRequested?.Invoke()", fasteners)

    def test_moving_body_commands_share_the_inspection_and_member_save(self):
        for operation, ids in {
            "member.inspect": {"moving-pieces-split-for-mates", "set-up-coilover-parts-and-springs",
                               "classify-steering-rack-parts"},
            "member.assignDraft": {"assign-to-selected-bodies"},
            "member.show": {"zoom-to-selected-bodies"},
            "member.save": {"save-classifications"},
        }.items():
            self.assertEqual({b["id"] for b in self.buttons if operation in b.get("operations", [])}, ids)
        panel = (UI / "MovingMembersPanel.cs").read_text(encoding="utf-8-sig")
        for call in ("MovingMembers.Inspect(", "MovingMembers.Assign(Reviewed()", "MovingMembers.Show(Reviewed()",
                     "MovingMembers.Save(Reviewed()", "Save();SplitRequested?.Invoke()"):
            self.assertIn(call, panel)
        for bypass in ("JointWorkspace.Members.RemoveAll", "project.Save(", ".ViewZoomToSelection(", ".SnapshotBodies("):
            self.assertNotIn(bypass, panel)

    def test_physical_assignment_clients_use_the_shared_commit(self):
        entries = {item["id"]: item for item in self.buttons}
        for button in ("set-to-selected", "assign-whole-components", "add-to-component", "clear-bodies"):
            self.assertEqual(entries[button]["operations"], ["component.editPhysicalAssignment"])
        self.assertEqual(entries["remove-selected"]["operations"], ["component.editPhysicalAssignment", "component.excludeCopiedBodies"])
        companion = (UI / "ComponentWorkflow.CompanionBodyRemoval.cs").read_text(encoding="utf-8-sig")
        self.assertIn("CompanionBodyExclusion.Begin(", companion)
        self.assertIn("edit.Commit()", companion)
        self.assertNotIn(".CommitFocusedBodyEdit(", companion)
        source = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        assign = source.split("private Task AssignGeometry", 1)[1].split("private Task AddFrame", 1)[0]
        remove = source.split("private Task RemoveGeometry", 1)[1].split("private void RequireSourceAssignment", 1)[0]
        self.assertIn("PhysicalAssignmentEdit.Begin(", assign)
        self.assertIn("edit.Commit()", assign)
        self.assertIn('BeginPhysicalEdit(clear?"clear":"remove",component).Commit()', remove)
        self.assertIn("RemoveCopiedBodies(", remove)
        for private_write in ("ComponentAssignments.Physical(", "ComponentAssignments.ClearPhysical(",
                              "ComponentAssignments.RemovePhysical(", "project.Save("):
            self.assertNotIn(private_write, assign + remove)

    def test_cad_assignment_reviews_the_targets_again_before_using_the_existing_writer(self):
        commands = {item["id"]: item for item in self.buttons}
        for key in ("assign-material", "assign-to-cad-selection", "set-material-for-current-cad-selection",
                    "set-material-for-saved-component", "set-material-for-saved-frame"):
            self.assertEqual(commands[key]["operations"], ["material.reviewCadAssignment", "material.applyCadAssignment"])
        for source in ("ProjectWorkspace.Materials", "ComponentWorkflow.Materials", "FrameWorkflow"):
            handler = (UI / (source + ".cs")).read_text(encoding="utf-8-sig")
            self.assertLess(handler.index("CadMaterialAssignment.Review("), handler.index("MaterialPicker.Pick("))
            self.assertLess(handler.index("MaterialPicker.Pick("), handler.index("CadMaterialAssignment.ApplyAsync("))
            self.assertNotIn("new BulkMaterialAssignment(", handler)
        operation = (UI.parent / "Preparation" / "CadMaterialAssignment.cs").read_text(encoding="utf-8-sig")
        apply = operation.split("Task<CadMaterialAssignmentReceipt> ApplyAsync", 1)[1]
        write = apply.index("assignment.ApplyAsync(")
        for guard in ("RequireVersion(", "VerifyHost(", "Resolve(", "RequireReviewedScope(", "context.Verify("):
            self.assertIn(guard, apply[:write])
        self.assertIn("CadMaterialInvalidation.Save(", apply[write:])

    def test_components_and_materials_highlights_have_distinct_routes(self):
        same_label = {b["name"]: b for b in self.buttons if b["label"] == "Show in SolidWorks"}
        self.assertEqual(same_label["ShowAssignedGeometry"]["operations"], ["component.showAssignment"])
        self.assertEqual(same_label["ShowMaterialBodyInSolidWorks"]["operations"], ["material.showCadBody"])
        refresh = next(button for button in self.buttons if button["id"] == "refresh-materials")
        self.assertCountEqual(refresh["operations"], ["material.auditCad", "material.readCadGroup"])
        for name, methods in {"ProjectWorkspace.Materials": ("ReadAsync", "Show"),
                              "ComponentWorkflow.Materials": ("ReadGroup",), "FrameWorkflow": ("ReadGroup",)}.items():
            handler = (UI / (name + ".cs")).read_text(encoding="utf-8-sig")
            for method in methods:
                self.assertIn("CadMaterialAudit." + method + "(", handler)
        source = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        handler = source.split("private Task ShowAssignedGeometry()", 1)[1].split("private string NewFolder", 1)[0]
        self.assertIn("ComponentAssignmentApi.Show(", handler)
        self.assertNotIn("selection.Show(", handler)

    def test_preview_uses_public_operation_and_renders_in_ui(self):
        entry = next(button for button in self.buttons if button["id"] == "generate-component-preview")
        self.assertEqual(entry["operations"], ["component.preview"])
        handler = (UI / "ComponentWorkflow.Preview.cs").read_text(encoding="utf-8-sig").split("private async Task Preview()", 1)[1]
        self.assertIn("ComponentPreviewApi.GenerateAsync(", handler)
        self.assertIn("hullPreview.ShowComponentAsync(", handler)
        for private_write in ("WorkerRun(", "await Export(", "ResolveAnchors()", "SaveParameters("):
            self.assertNotIn(private_write, handler)

    def test_estimate_uses_public_operation(self):
        entry = next(button for button in self.buttons if button["id"] == "estimate-from-cad")
        self.assertEqual(entry["operations"], ["component.estimateFromCad"])
        source = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        handler = source.split("private async Task Suggest()", 1)[1].split("private VehicleCadIntake", 1)[0]
        self.assertIn("ComponentEstimateApi.EstimateAsync(", handler)
        for private_write in ("WorkerRun(", "await Export(", "SaveParameters("):
            self.assertNotIn(private_write, handler)

    def test_refresh_tagged_cad_uses_native_operation(self):
        entry = next(button for button in self.buttons if button["id"] == "refresh-tagged-cad")
        self.assertEqual(entry["operations"], ["project.refreshTaggedCad"])
        source = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        handler = source.split("private async Task RefreshTaggedCad()", 1)[1].split("private string", 1)[0]
        self.assertIn("TaggedCadApi.RefreshAsync(", handler)
        for private_write in ("WorkerRun(", "await Export(", "ResolveAnchors(", "SaveParameters("):
            self.assertNotIn(private_write, handler)

    def test_mount_capture_uses_public_operation(self):
        capture = next(button for button in self.buttons if button["id"] == "capture")
        self.assertEqual(capture["operations"], ["component.captureMountPoints"])
        handler = (UI / "ComponentWorkflow.RegisteredActions.cs").read_text(encoding="utf-8-sig")
        self.assertIn("CaptureMountPoints(global::BeamNG.Cad.Preparation.MountPointCapture.Begin)",
                      GENERATOR["render"](*GENERATOR["inputs"]()))
        self.assertIn("var capture=begin(", handler)
        self.assertIn("capture.Commit(", handler)
        for private_write in ("new MountAnchors(", "PersistProject(", "project.Save("):
            self.assertNotIn(private_write, handler)

    def test_registered_action_rejects_malformed_or_ambiguous_catalogs(self):
        buttons, ops, inventory, sources = GENERATOR["inputs"]()
        render = GENERATOR["render"]
        capture = next(b for b in buttons if b["id"] == "capture")
        for invalid in ({"capture": capture}, [capture, None], buttons + [capture], buttons[:-1] + [
                dict(capture, id="another-command", handler=None)]):
            with self.assertRaises(ValueError):
                render(invalid, ops, inventory, sources)
        for edit in (dict(coverage="planned"), dict(label=" "), dict(description=" "),
                     dict(handler="OtherCapture"), dict(handler="Capture;Run"), dict(operations=["missing"]),
                     dict(operations=["component.preview"]), dict(operations=["capture.saved"])):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                render([dict(b, **edit) if b == capture else b for b in buttons], ops, inventory, sources)
        with self.assertRaises(ValueError):
            render(buttons, ops + [ops[0]], inventory, sources)
        with self.assertRaises(ValueError):
            render(buttons, [dict(o, entryPoint="BeamNG.Cad.Wrong.Begin") if o["id"] == "component.preview"
                             else o for o in ops], inventory, sources)
        with self.assertRaises(ValueError):
            GENERATOR["unique"]([("Capture", 1), ("Capture", 2)])

    def test_reject_incomplete_wrong_or_duplicate_registration(self):
        buttons, ops, inventory, sources = GENERATOR["inputs"]()
        for mutate in (
            lambda r: r.pop("VerifyPackage"),
            lambda r: r.update(OtherPreview=r["GenerateComponentPreview"]),
            lambda r: r["VerifyScenarios"]["operations"].reverse(),
            lambda r: r["RemoveSelected"]["operations"].pop(),
            lambda r: r["ResumeProject"].update(variantOf="CaptureMountPoints"),
            lambda r: r["CancelJob"].update(id="results"),
            lambda r: r["PackageSavedAppearances"].update(count=1),
            lambda r: r["ContinueTemplate"].update(alternateFor="NewComponent"),
        ):
            changed = deepcopy(inventory)
            mutate(changed["routes"])
            with self.assertRaises(ValueError):
                GENERATOR["render"](buttons, ops, changed, sources)

    def test_reject_bypasses_and_inconsistent_dispatch(self):
        buttons, ops, inventory, sources = GENERATOR["inputs"]()
        for file, before, after in [
            ("MaterialsPage", "RegisteredButton.SteelCoiloverBodies(this)", "RegisteredButton.ResetCoiloverGroups(this)"),
            ("RegisteredButton", 'Choose("steel",false)', 'Choose("aluminum_6061",false)'),
            ("MaterialsPage", "", 'menu.Items.Add("Use SolidWorks material for selected bodies", null, Wrong);'),
            ("MaterialsPage.PhysicalProperties", "RegisteredButton.ApplyThickness()", 'new Button {Text="Apply thickness"}'),
            ("ProjectWorkspace.Materials", "materials.CoiloverMassRequested += SaveCoiloverMassMaterials;", ""),
            ("ComponentWorkflow", "RegisteredButton.CaptureMountPoints(this)", "/*RegisteredButton.CaptureMountPoints(this)*/"),
            ("ComponentWorkflow", "RegisteredButton.VerifyPackage(this)", "RegisteredButton.VerifyScenarios(this)"),
            ("ComponentWorkflow", "", 'Button(panel, "Renamed preview", () => Run(Preview));'),
            ("ComponentWorkflow.RegisteredActions", "", "new Button();"),
            ("ModManager", "", 'new System.Windows.Forms.Button { Text = "Refresh status" };'),
            ("VehicleTestJobsForm", "", 'toolbar.Items.Add("Cancel job");'),
            ("VehicleTestJobsForm", "", 'Button("Status", () => Query("test.result"));'),
            ("RegisteredButton", "MeasureCaliper(true)", "MeasureCaliper(false)"),
            ("RegisteredButton", 'Query("job.cancel")', 'Query("job.status")'),
            ("ComponentWorkflow.VehicleSetup", "Run(ResetPhysicsTemplate)", "Run(ImportPhysicsTemplate)"),
            ("ComponentWorkflow.VehicleSetup", "", "companionPanel.OpenRequested += RequestOpenCompanion;"),
            ("ComponentWorkflow", "", "RegisteredButton.VerifyPackage(this).Click += Handler;"),
            ("ComponentWorkflow", "", "assignSelection.Click += (s,e) => Run(Build);"),
            ("MainSwAddIn", "Show = 11", "Show = 12"),
            ("MainSwAddIn", "ShowSavedFrame(Application.Sw, model);", "OpenWorkspace(\"Frame\");"),
            ("MainSwAddIn", "return SavedFrame.Show(", "return Other.Show("),
            ("FrameWorkflow", "RegisteredButton.ShowSavedSelection(this)", "new Button()"),
            ("ComponentWorkflow", "frameAssignment.UseSavedRequested+=()=>Run(AddFrame)", ""),
            ("RegisteredButton", "Try(ShowSavedSelection)", "Try(CaptureSelection)"),
        ]:
            altered = dict(sources)
            altered[file] = sources[file].replace(before, after, 1)
            with self.subTest(file=file, after=after), self.assertRaises(ValueError):
                GENERATOR["render"](buttons, ops, inventory, altered)
        sources["NewPanel"] = 'new Button { Text = "Close" }; // RegisteredButton.VerifyPackage(this)'
        GENERATOR["render"](buttons, ops, inventory, sources)

    def test_overview_shortcuts_and_package_check_keep_their_distinct_routes(self):
        workspace = (UI / "ProjectWorkspace.cs").read_text(encoding="utf-8-sig")
        entries = {item["id"]: item for item in self.buttons}
        for key, target in [("overview-verify-package", "Verify"), ("update-saved-appearances", "Build"),
                            ("review-delivery", "Delivery"), ("project-setup-start-fresh", "Project")]:
            entry = entries[key]
            self.assertEqual(entry["coverage"], "interface")
            self.assertIn(f'Action(panel,"{entry["label"]}",()=>Navigate("{target}")', workspace)
        self.assertIn('"OverviewVerifyPackage"', workspace)
        components = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        self.assertIn('connectionButtons.Controls.Add(RegisteredButton.VerifyPackage(this))', components)
        handler = (UI/"ComponentWorkflow.Joints.cs").read_text(encoding="utf-8-sig").split("Task VerifyAttachments()", 1)[1]
        self.assertIn("attachment_check.py", handler)
        self.assertIn("scenario_suite.py", handler)
        self.assertIn('verification.Controls.Add(RegisteredButton.VerifyScenarios(this))', components)
        self.assertIn("VerifyPackage() => Run(VerifyAttachments, false)", ADAPTERS)
        self.assertIn("VerifyScenarios() => Run(() => RunPackageChecks(attachmentsOnly: false), false)", ADAPTERS)
        self.assertEqual(entries["verify-scenarios"]["operations"], ["package.checkScenarios", "package.checkAttachments"])
        self.assertNotIn('"verify --manifest "', components)
        for pin in ("--manifest-sha256", "--archive-sha256", "--project-sha256"):
            self.assertIn(pin, handler)
        self.assertNotIn("--mounts-only", handler)
        self.assertNotIn("component_worker.py", handler)
        self.assertEqual(entries["verify-package"]["operations"], ["package.checkAttachments"])

    def test_archive_spawn_routes_to_public_entry(self):
        source = (UI/"ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        handler = source.split("private async Task CheckArchiveSpawn()", 1)[1].split("private static string ReadArchiveSpawn", 1)[0]
        self.assertEqual(next(row["operations"] for row in self.buttons if row["id"] == "check-archive-spawn"),
                         ["package.checkSpawn"])
        self.assertIn('verification_receipts.py', handler)
        for pin in ('--manifest-sha256', '--archive-sha256', '--store'):
            self.assertIn(pin, handler)
        self.assertNotIn('component_worker.py', handler)
        self.assertNotIn('--spawn-only', source)

    def test_build_page_uses_pinned_calibration_operations(self):
        handler = (UI/"ComponentWorkflow.VehicleCalibration.cs").read_text(encoding="utf-8-sig")
        entries = {item["id"]: item for item in self.buttons}
        for button, method, operation in [
            ("choose-vehicle-calibration","SelectAsync","project.selectVehicleCalibration"),
            ("clear-calibration","Clear","project.clearVehicleCalibration"),
        ]:
            self.assertIn("VehicleCalibrationApi." + method + "(", handler)
            self.assertEqual(entries[button]["operations"], [operation])
        self.assertNotIn("vehicle-calibration-info", handler)

    def test_literal_captions_in_controls_and_factories(self):
        routes = json.loads((ROOT / "tools/api_campaign/control-routes.json").read_bytes())["routes"]
        owners = {}
        for route in routes:
            for anchor in route["controls"]:
                owners.setdefault(anchor, set()).update(site.split(":", 1)[0] for site in route["sites"])
        planned = {}
        for button in self.buttons:
            if button["coverage"] == "planned":
                planned.setdefault(button["label"], []).append(button["id"])
        patterns = [
            r'new Button\s*\{[^}]*?\bText\s*=\s*"([^"]+)"(?!\s*\+)',
            r'new ToolStrip(?:Button|MenuItem|DropDownButton)\("([^"]+)"',
            r'(?:toolbar\.Items|footer\.Items|menu\.Items|\.DropDownItems)\.Add\("([^"]+)"',
            r'\b(?:ActionButton|Button)\("([^"]+)"\s*,',
            r'\b(?:AddButton|Button|Action)\(\w+,\s*"([^"]+)"\s*,',
            r'\b(?:MakeButton|AddAction|Toggle|WeldAction)\("[^"]+",\s*"([^"]+)"',
            r'\b(?:PortCaptureButton|InspectorButton)\([^;"\n]*"[^"]+",\s*"([^"]+)"',
        ]
        missing = []
        for path in UI.glob("*.cs"):
            source = path.read_text(encoding="utf-8-sig")
            local = [r'\bAdd\(\w+,\s*"([^"]+)"'] if path.stem == "JointWorkspacePanel" else []
            for pattern in patterns + local:
                for match in re.finditer(pattern, source):
                    if match[1] not in self.labels:
                        missing.append((path.name, match[1]))
                    for anchor in planned.get(match[1], []):
                        self.assertIn("UI/" + path.stem, owners[anchor], (anchor, path.name))
        self.assertEqual(sorted(set(missing)), [])

    def test_captured_workspace_buttons_have_handbook_help(self):
        panels = json.loads((ROOT / "website/src/handbook/workspace-menus.json").read_bytes())
        missing = set()

        def inspect(panel, context):
            if panel.get("kind") == "button" and panel["text"].replace("&", "") not in self.labels:
                missing.add((context, panel["text"]))
            for child in panel.get("children", []):
                inspect(child, context)

        for context, capture in panels.items():
            inspect(capture["panel"], context)
        self.assertEqual(sorted(missing), [])

    def test_frame_assignment_and_highlight_share_the_public_owner(self):
        entries = {b["id"]: b for b in self.buttons}
        for anchor in ("show-frame-selection-command", "show-saved-selection"):
            self.assertEqual(entries[anchor]["operations"], ["frame.showSaved"])
        self.assertEqual(entries["use-saved-frame"]["operations"], ["frame.useSaved"])
        self.assertEqual(entries["define-edit-frame"]["coverage"], "interface")
        component = (UI / "ComponentWorkflow.cs").read_text(encoding="utf-8-sig")
        assign = component.split("private Task AddFrame()", 1)[1].split("private Task RemoveGeometry", 1)[0]
        self.assertIn("SavedFrame.Assign(", assign)
        self.assertIn("project.OpenedRevision", assign)
        self.assertNotIn("ComponentAssignments.Physical(", assign)
        self.assertNotIn("PreparationFile.Load(", assign)
        panel = (UI / "FrameWorkflow.cs").read_text(encoding="utf-8-sig")
        self.assertIn("LastFrameHighlight=SavedFrame.Show(", panel)
        self.assertEqual(entries["load-frame-data"]["operations"], ["frame.loadSaved", "material.readCadGroup"])
        self.assertIn("SavedFrame.Load(", panel)
        self.assertIn("CadMaterialAudit.ReadGroup(", (UI.parent / "Preparation/SavedFrame.cs").read_text())

    def test_native_command_descriptions_match_handbook(self):
        source = (UI.parent / "MainSwAddIn.cs").read_text(encoding="utf-8-sig")
        for title, description in re.findall(
            r'\[Title\("([^"]+)"\)\]\s*(?:\[Description\("([^"]*)"\)\]\s*)?\[CommandItemInfo', source
        ):
            self.assertIn((title, description), [(b["label"], b["description"]) for b in self.buttons])
