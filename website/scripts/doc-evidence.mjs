import { readFileSync,writeFileSync,readdirSync,existsSync,statSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { applicationDefinitions, applicationGroupForSource, applicationGroupsForPage } from './application-evidence.mjs';
import { createHash } from 'node:crypto';
import { resolve,relative } from 'node:path';
import { fileURLToPath } from 'node:url';
export const site=resolve(fileURLToPath(new URL('../',import.meta.url)));
const root=resolve(site,'..'),file=resolve(site,'src/data/doc-evidence.json');
export const definitions={
  'vehicle-workspace': {
    label: 'Offline vehicle workspace and seat editor',
    sources: ['beamng.cad/Standalone/Workspace.cs', 'beamng.cad/Standalone/workspace.py',
      'beamng.cad/Standalone/Desktop.cs', 'beamng.cad/Standalone/desktop.py',
      'installer/Build-Desktop.ps1', 'installer/Desktop.wxs', 'installer/stage_desktop.py',
      'tools/campaigns/areas/standalone/DesktopChecks.cs', 'tools/campaigns/areas/standalone/check_export.py',
      'tools/campaigns/areas/standalone/Test-Desktop.ps1',
      'beamng.cad/Standalone/PointBrowser.cs', 'beamng.cad/Standalone/neutral.py',
      'beamng.cad/Standalone/point_assignments.py', 'beamng.cad/Standalone/PointAssignmentPanel.cs',
      'beamng.cad/Shared/Application/SeatCameraRules.cs', 'beamng.cad/Shared/Controls/SeatCameraEditor.cs',
      'beamng.cad/UI/ProjectWorkspace.SeatCamera.cs', 'beamng.cad/Preparation/VehicleConfiguration.cs',
      'beamng.cad/FramePipeline/capture_variant.py', 'tools/campaigns/areas/universal/check_assignments.py',
      'tools/campaigns/areas/universal/Test-HostCamera.ps1', 'tools/campaigns/areas/universal/Test-AddinSeatEdit.ps1',
      'tools/campaigns/areas/universal/stage_host_roadster.py', 'tools/campaigns/areas/universal/check_host_camera.py'],
    pages: ['contributors/vehicle-workspace'],
    refresh: 'Review file inputs and ownership, rerun assignment and host checks and compare the camera displacement.'
  },
  'portable-benchmark': {
    label: 'Portable analytic vehicle benchmark',
    sources: ['tools/benchmarks/vehicle_benchmark.py', 'tools/benchmarks/check_vehicle_workflow.py',
      'tools/benchmarks/current-baseline.json', 'tools/benchmarks/producer-references.json', 'tools/benchmarks/requirements.txt', 'tools/benchmarks/requirements-rebuild.txt',
      'tests/fixtures/benchmarks/analytic-roadster-v1/recipe.json',
      'tests/fixtures/benchmarks/analytic-roadster-v1/analytic-expectations.json',
      'tests/fixtures/benchmarks/analytic-roadster-v1/capture.zip',
      'tests/fixtures/benchmarks/analytic-roadster-v1/generated-baseline.zip',
      'tests/fixtures/benchmarks/analytic-roadster-v1/golden.json',
      'tests/fixtures/benchmarks/analytic-roadster-v1/preflight.json',
      'tests/fixtures/benchmarks/analytic-roadster-v1/LICENSE.txt'],
    refresh: 'Run the capture audit and guarded relocated generation; compare source properties, added numerical mass and payload bytes with the pinned receipt. Preserve physical and simulator qualification limits.'
  },
  'automation-reference':{label:'Public operations and SolidWorks button help',sources:['beamng.cad/FramePipeline/api_operations.json','beamng.cad/Preparation/WorkstationPreferences.cs','beamng.cad/UI/ExporterSettings.cs','beamng.cad/UI/SettingsPanel.cs','beamng.cad/FramePipeline/ModPackage.cs','beamng.cad/FramePipeline/PackageProfile.cs','beamng.cad/FramePipeline/PackagePreview.cs','beamng.cad/FramePipeline/PackageCopy.cs','beamng.cad/Preparation/ViewportThumbnail.cs','beamng.cad/FramePipeline/PackageDeliveryInspection.cs','beamng.cad/FramePipeline/PackageBuildSelection.cs','beamng.cad/FramePipeline/PackageDeliveryInputs.cs','beamng.cad/FramePipeline/PackageInstallation.cs','beamng.cad/FramePipeline/PackageRevision.cs','beamng.cad/FramePipeline/StaticFrameBuilder.cs','beamng.cad/Preparation/SavedFileBatch.cs','beamng.cad/Preparation/SavedFrame.cs','beamng.cad/Preparation/SavedProjectOpening.cs','beamng.cad/Preparation/ProjectMassEdit.cs','beamng.cad/Preparation/FrameBodyMove.cs','beamng.cad/Preparation/FrameDefinitionEdit.cs','beamng.cad/Preparation/DrivelineDraft.cs','beamng.cad/Preparation/CadMaterialAudit.cs','beamng.cad/Preparation/CadMaterialContext.cs','beamng.cad/Preparation/CadMaterialAssignment.cs','beamng.cad/Preparation/CadMaterialInvalidation.cs','beamng.cad/Preparation/DrivelineCheck.cs','beamng.cad/Preparation/DrivelineDatums.cs','beamng.cad/Preparation/ProjectRemoval.cs','beamng.cad/Preparation/MovingMembers.cs','beamng.cad/Preparation/AttachmentModes.cs','beamng.cad/Preparation/JointBindings.cs','beamng.cad/Preparation/DrivelineEdit.cs','beamng.cad/Preparation/CompanionOpening.cs','beamng.cad/Preparation/CompanionAttachment.cs','beamng.cad/UI/button_help.json','beamng.cad/UI/ButtonHandbook.cs','website/scripts/api-reference.mjs','website/src/data/api-reference.json'],refresh:'Check the catalog and button coverage tests, refresh the portable handbook extract, and verify rendered links.'},
  'frame-generation':{label:'Frame wrapping and graph generation',sources:['beamng.cad/FramePipeline/generation','beamng.cad/FramePipeline/alpha_worker.py','beamng.cad/FramePipeline/prepare_frame.py','dependencies/cad-calibration/Test Harness/frame_harness/bracing.py'],refresh:'Regenerate the CGAL atlas, graph layers and fallback preview; review parameter names and graph construction.'},
  'hull-comparison': {
    label: 'CPU fallback and saved prepared frame hull',
    sources: ['beamng.cad/Preparation/PreviewGeometry.cs','beamng.cad/Preparation/PreviewSurface.cs',
      'beamng.cad/UI/FramePreviewWindow.cs','beamng.cad/UI/PreviewOrbitViewport.cs',
      'tools/documentation_campaign/Export-HullComparison.ps1',
      'tools/generate-docs-hull-comparison.py','website/public/assets/hull-comparison/scene.json',
      'website/public/assets/hull-comparison/proxy.png','website/public/assets/hull-comparison/prepared.png',
      'website/src/components/HullComparison.astro','website/src/lib/hull-comparison.ts','website/src/lib/cad-viewport.ts'],
    refresh: 'Re-export both views at the same camera and compare the prepared vertices against the saved OFF.'
  },
  'fixture-review': {
    label: 'Synthetic frame fixture review',
    sources: ['beamng.cad/UI/FixtureReview.cs', 'tools/documentation_campaign/Export-FixtureReview.ps1',
      'website/src/handbook/flex-fixture.json', 'website/public/assets/fixtures/flex.png',
      'website/src/components/FixtureExample.astro', 'website/src/lib/fixture-review.ts', 'website/src/lib/cad-viewport.ts'],
    refresh: 'Compare the saved graph, native flex-load selections, projected positions and vector directions with the handbook.'
  },
  'frame-calibration':{label:'Frame calibration and numerical limits',sources:['beamng.cad/FramePipeline/calibration_worker.py','dependencies/cad-calibration/Test Harness/frame_harness/calibration.py','dependencies/cad-calibration/Test Harness/frame_harness/elastic_fit.py','dependencies/cad-calibration/Test Harness/frame_harness/projection.py'],refresh:'Review fit settings, acceptance limits and mass/stiffness policies. Recorded data stays dated; regenerate only from a reviewed calibration snapshot.'},
  'mate-compilation':{label:'Native mate compilation and ownership',sources:['beamng.cad/FramePipeline/joint_authoring.py','beamng.cad/FramePipeline/joint_contract.py','beamng.cad/FramePipeline/translating_rack.py','beamng.cad/Preparation/NativeMateScanner.cs'],refresh:'Re-run the mate evidence exporter on captured native records; compare matrix ranks, joint kinds and supported realizations.'},
  'vehicle-generation':{label:'Vehicle generation and component representations',sources:['beamng.cad/FramePipeline'],refresh:'Review component defaults, physical settings, spring equations and drivetrain contracts. Refresh affected plots and example output.'},
  'expo-figures': {
    label: 'CAD ownership, reference motion and recorded wheel travel in the expo film',
    sources: ['website/public/assets/expo','tools/generate-docs-expo.py','website/src/components/explainers/ExpoFigures.astro'],
    refresh: 'Re-extract the reviewed shots, inspect the crops and playback, and compare the source and output digests with the shot manifest.'
  },
  'coilover-measurement': {
    label: 'Main spring selection and measured dimensions in the compiled add-in',
    sources: ['beamng.cad/Preparation/CoiloverAppearance.cs','beamng.cad/UI/CoiloverAppearancePanel.cs','beamng.cad/UI/CoiloverPanel.cs','beamng.cad/UI/CoiloverProcedurePanel.cs','beamng.cad/UI/CoiloverReferenceGuide.cs','beamng.cad/UI/ComponentWorkflow.Joints.cs','tools/documentation_campaign/Export-CoiloverMeasurement.ps1','website/public/assets/coilover-measurement','website/src/components/CoiloverMeasurement.astro'],
    refresh: 'Run the compiled main spring example, compare the diagram, measurement rows and applied fields, then verify both images and their manifest.'
  },
  'verification':{label:'Verification criteria and recorded results',sources:['dependencies/cad-calibration/Test Harness/frame_harness'],refresh:'Review scenario counts, tolerances, status meanings and telemetry fields. Preserve the dates and source hashes of historical recordings.'},
  ...applicationDefinitions,
  'website':{label:'Documentation tooling and deployment',sources:['website/package.json','website/astro.config.mjs','website/scripts/deploy.mjs'],refresh:'Review runtime versions, build commands and Cloudflare deployment instructions.'},
};

// Theory pages need the independent reference owners as well as generation code.
// Keep these reviews separate from the dated captures used by existing figures.
const pipeline = 'beamng.cad/FramePipeline/';
const harness = 'dependencies/cad-calibration/Test Harness/frame_harness/';
const motion = 'tools/mochi_campaign/';
definitions['vehicle-reference'] = {
  label: 'Vehicle dynamics and tire references',
  sources: [
    ...['suspension_loads.py', 'suspension_inertia.py', 'mass_motion.py', 'vehicle_templates.py',
      'tire_resolution.py', 'wheel_body_roles.py', 'driveline.py',
      'driveline_physics.py', 'vehicle_drivetrain.py', 'brake_reaction.py'].map(path => pipeline + path),
    harness + 'vehicle_motion.py',
    'dependencies/cad-calibration/Vehicle Wizard/vehicle_wizard/kinematics.py',
    ...['prepare.py', 'dynamics.py', 'predict.py', 'frame_modes.py', 'check_reference.py',
      'characterize.py', 'tire_protocol.json', 'protocol.json', 'open-problems.json'].map(path => motion + path),
    ...['test_synthetic_mechanisms.py', 'test_suspension_loads.py',
      'test_physical_suspension_settings.py', 'test_suspension_inertia.py', 'test_mass_motion.py',
      'test_tire_resolution.py', 'test_driveline.py', 'test_brake_reaction.py',
      'test_vehicle_template_graph.py'].map(path => 'tests/' + path),
    'website/src/components/explainers/PhysicalModelFigure.astro',
    'website/src/components/explainers/physical-models.css',
    'website/src/lib/physical-model-scenes.ts',
    'website/src/lib/physical-model-controller.ts',
    'website/src/lib/suspension-model-example.ts',
    'website/scripts/suspension-model-example.test.mjs',
    'tools/generate-docs-dynamics.py',
    'website/src/data/dynamics-math-example.json',
    'website/src/lib/dynamics-math-example.ts',
    'website/src/lib/dynamics-math-scenes.ts',
    'website/src/components/explainers/DynamicsMathExplorer.astro',
    'website/src/components/explainers/dynamics-math.css',
    'website/scripts/dynamics-math-example.test.mjs',
    'website/tests/dynamics-math.spec.ts',
    'website/tests/physical-models.spec.ts',
    'website/public/assets/coilover-dual-rate.png',
  ],
  pages: ['concepts/mechanisms', 'concepts/wheels-drivetrain'],
  refresh: 'Trace kinematics, virtual work, inertia reduction, reduced dynamics and tire laws to their current owners and tests. Preserve the distinction between offline prediction, BeamNG characterization and physical measurements.',
};
definitions['model-reference'] = {
  label: 'Physical models and structural references',
  sources: [
    ...['reference.py', 'tube_reference.py', 'membrane.py', 'shell.py',
      'calibration.py', 'elastic_fit.py', 'projection.py', 'mass_balance.py',
      'frequency_registration.py', 'bracing.py', 'torsion.py'].map(path => harness + path),
    ...['generation/AlphaWrap.py', 'generation/JBeamShellGenerator.py', 'prepare_frame.py',
      'calibration_worker.py', 'support_mass_fit.py', 'rigid_point_mass.py',
      'components.py', 'panel_bending.py', 'stiff_panel.py', 'welded_panels.py',
      'weld_seams.py', 'joint_authoring.py', 'joint_contract.py', 'attachment_contract.py',
      'translating_rack.py', 'frame_reference.py'].map(path => pipeline + path),
    ...['test_joint_authoring.py', 'test_planned_mounts.py', 'test_translating_rack.py',
      'test_frame_reference.py', 'test_surface_components.py', 'test_calibration_seed.py',
      'test_native_component_moments.py', 'test_vehicle_benchmark.py', 'test_welded_panels.py',
      'test_panel_bending.py', 'test_stiff_panels.py'].map(path => 'tests/' + path),
    ...['test_calibration.py', 'test_elastic_fit.py', 'test_projection.py'].map(path =>
      'dependencies/cad-calibration/Test Harness/tests/' + path),
    // The model overview also describes the independent vehicle calculation.
    ...definitions['vehicle-reference'].sources,
    'website/src/lib/beam-model-example.ts',
    'website/src/lib/physical-model-catalog.ts',
    'website/src/components/MethodIndex.astro',
    'website/src/components/MethodSources.astro',
    'website/src/components/WrapRunTable.astro',
    'website/scripts/beam-model-example.test.mjs',
    'website/tests/engineering.spec.ts',
  ],
  pages: ['concepts/physical-models', 'concepts/wrapping', 'concepts/calibration',
    'concepts/components', 'concepts/joints'],
  refresh: 'Review model equations, selection tradeoffs, implementation links and limitations against the structural and vehicle reference owners. Review new schematics separately from historical solver and runtime data.',
};
export function groupFor(slug){
  const page = slug.replace(/\.mdx?$/, '');
  if (definitions['vehicle-workspace'].pages.includes(page)) return 'vehicle-workspace';
  if(/^math\/methods\/(virtual-work|kinetic-energy|parallel-axis|compact-tire|tabulated-tire)$/.test(page) || /^math\/solvers\/(linkage-constraints|reduced-vehicle)$/.test(page))return 'vehicle-reference';
  if(page==='math' || page.startsWith('math/'))return 'model-reference';
  if(definitions['vehicle-reference'].pages.includes(page))return 'vehicle-reference';
  if(definitions['model-reference'].pages.includes(page))return 'model-reference';
  if(/reference\/vehicle-benchmarks/.test(slug))return 'portable-benchmark';
  if(/reference\/(add-in-buttons|automation-api)|contributors\/api-reference/.test(slug))return 'automation-reference';
  if(/wrapping/.test(slug))return 'frame-generation';
  if(/calibration/.test(slug))return 'frame-calibration';
  if(/joints/.test(slug))return 'mate-compilation';
  if(/verification|milestones|testing|^reference\/mochi$/.test(slug))return 'verification';
  if(/contributors\/(documentation|deployment)/.test(slug))return 'website';
  if(/concepts|reference\/(templates|files|cli)/.test(slug))return 'vehicle-generation';
  return applicationGroupsForPage(slug)[0] ?? 'application';
}
// Track published datasets and the programs that produce/render each plot too.
definitions['frame-generation'].sources.push('website/public/assets/wrapping', 'tools/generate-docs-wrap.py', 'tools/docs-wrap-blender.py', 'tools/generate-docs-graph.py', 'website/src/lib/wrap-viewer.ts', 'website/src/lib/cad-viewport.ts', 'website/src/components/explainers/WrapExplorer.astro');
definitions['frame-calibration'].sources.push('website/src/data/frame-tuning.json', 'tools/generate-docs-evidence.py', 'website/src/components/explainers/TuningExplorer.astro');
definitions['mate-compilation'].sources.push('website/src/data/mate-compilation.json', 'tools/generate-docs-evidence.py', 'website/src/components/explainers/MateExplorer.astro');
definitions['vehicle-generation'].sources.push('website/src/lib/explainers.ts', 'website/src/components/explainers/SpringExplorer.astro', 'website/src/components/explainers/ComponentSections.astro');
definitions.verification.sources.push('website/src/data', 'website/src/components/explainers/EvidenceChart.astro');
for(const group of ['frame-generation','frame-calibration','mate-compilation'])definitions[group].sources.push('website/src/components/explainers/explorers.css');
definitions.website.sources.push('website/scripts/application-evidence.mjs','website/scripts/doc-evidence.mjs','website/scripts/remark-doc-evidence.mjs','website/scripts/check-links.mjs','website/src/components/ReviewedPageTitle.astro','website/playwright.config.ts');
definitions.website.sources.push('website/src/components/ReviewedMarkdownContent.astro','website/src/components/WorkspacePanels.astro','website/src/components/CapturedPanel.astro','website/src/handbook/panels.ts','website/src/handbook/reference-navigation.ts','website/src/components/WinFormsControl.astro','website/src/handbook/views.ts','website/scripts/compare-menus.mjs','tools/Export-HandbookWorkspace.ps1','tools/HandbookAssemblyFixture.cs');
// Teaching examples are checked independently of historical vehicle captures.
definitions['model-reference'].sources.push(
  'tools/generate-docs-structural.py', 'tests/test_docs_structural.py',
  'website/src/data/structural-examples.json', 'website/src/lib/structural-math-scenes.ts',
  'website/src/components/explainers/StructuralMathFigure.astro',
  'website/src/components/explainers/structural-math.css', 'website/tests/structural-math.spec.ts',
  'website/tests/math-handbook.spec.ts',
);
definitions.website.sources.push(
  'website/package-lock.json', 'website/scripts/math-rendering.mjs',
  'website/scripts/math-rendering.test.mjs', 'website/scripts/stamp-source-links.mjs',
  'website/src/components/Equation.astro', 'website/src/styles/math.css',
  'website/src/styles/custom.css', 'website/scripts/preview-artifact.mjs',
  'website/scripts/preview-build.mjs', 'website/scripts/deploy-preview.mjs',
  'website/scripts/preview-build.test.mjs', 'website/public/assets/licenses/katex.txt',
);
function filesAt(path){
  if(!existsSync(path))throw new Error('Missing documentation source '+relative(root,path));
  const include = file => !file.endsWith('doc-evidence.json') && /\.(py|ps1|cs|json|m|mjs|lua|ts|astro|svg|vert|frag|comp|png|webp|mp4)$/.test(file);
  function walk(dir) {
    return readdirSync(dir,{withFileTypes:true}).flatMap(entry => {
      const file = resolve(dir,entry.name);
      if (entry.isDirectory()) return ['__pycache__','bin','obj'].includes(entry.name) ? [] : walk(file);
      return include(file) ? [file] : [];
    });
  }
  return statSync(path).isDirectory() ? walk(path) : [path];
}
export function sourceHashes(group){
  const paths = definitions[group].sources.flatMap(source => {
    const path = resolve(root,source);
    return applicationDefinitions[group] && !existsSync(path) ? [] : filesAt(path);
  });
  return Object.fromEntries([...new Set(paths)].sort().flatMap(path => {
    const key = relative(root,path).replaceAll('\\','/');
    if (applicationDefinitions[group] && applicationGroupForSource(key) !== group) return [];
    return [[key, createHash('sha256').update(readFileSync(path)).digest('hex')]];
  }));
}

function applicationChangesSince(revision) {
  const git = (...args) => execFileSync('git', args, {cwd:root, encoding:'utf8', input:''}).trimEnd();
  // A branch creation has no before SHA. Compare its entire contribution to main.
  if (/^0+$/.test(revision)) {
    const refs = git('for-each-ref', '--format=%(refname)', 'refs/remotes/origin/main');
    const creatingMain = process.env.GITHUB_REF === 'refs/heads/main';
    revision = refs && !creatingMain ? git('merge-base','HEAD',refs) : git('hash-object','-t','tree','--stdin');
  }
  const base = git('rev-parse','--verify','--end-of-options',revision+'^{tree}');
  return new Set(git('diff','--name-only','--no-renames','-z',base,'--').split('\0'));
}
export function registry(){return existsSync(file)?JSON.parse(readFileSync(file,'utf8')):{version:1,groups:{}};}
export function changes(group,record=registry()){const now=sourceHashes(group),old=record.groups[group]?.hashes??{};return [...new Set([...Object.keys(now),...Object.keys(old)])].filter(p=>now[p]!==old[p]);}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
  if(!existsSync(resolve(root,'beamng.cad/FramePipeline'))){
    if(process.argv.includes('--strict')||process.argv.includes('--review'))throw new Error('Reviewing source changes requires the full repository checkout.');
    console.log('Website-only build: using saved documentation evidence snapshots. Run docs:check in the full repository to review implementation changes.');
    process.exit(0);
  }
  const record=registry();const reviewing=process.argv.includes('--review'),which=process.argv.find(a=>a.startsWith('--group='))?.slice(8);
  const sinceOption = process.argv.find(arg => arg.startsWith('--changed-since='));
  let touched;
  if (sinceOption) {
    const revision = sinceOption.slice('--changed-since='.length);
    if (!revision || reviewing || which) throw new Error('--changed-since requires a base revision and checks application workflows only');
    touched = applicationChangesSince(revision);
  }
  const selected=which?[which]:Object.keys(touched ? applicationDefinitions : definitions);if(selected.some(g=>!definitions[g]))throw new Error('Unknown documentation evidence group');
  if(reviewing){for(const group of selected)record.groups[group]={...definitions[group],reviewed:new Date().toISOString().slice(0,10),hashes:sourceHashes(group)};writeFileSync(file,JSON.stringify(record,null,2)+'\n');console.log('Recorded reviewed source hashes: '+selected.join(', '));}
  else {
    const stale=selected.map(group=>({group,files:changes(group,record).filter(path=>!touched||touched.has(path))})).filter(r=>r.files.length);
    for(const {group,files} of stale)console.warn(`Documentation review needed: ${group}\n${files.map(p=>'  '+p).join('\n')}\n  ${definitions[group].refresh}${definitions[group].pages ? '\n  Handbook pages: '+definitions[group].pages.join(', ') : ''}`);
    if(touched) console.log(`${stale.length} application workflows need review for this change.`);
    else console.log(`${selected.length-stale.length}/${selected.length} documentation source groups match their reviewed snapshots.`);
    if(stale.length&&process.argv.includes('--strict'))process.exitCode=1;
  }
}
