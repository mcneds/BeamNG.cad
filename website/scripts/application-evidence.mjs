// The remaining application group owns the shared shell, settings and new,
// unclassified UI sources. More specific workflow patterns take precedence.
export const applicationRoots = ['beamng.cad/Diagnostics', 'beamng.cad/Preparation', 'beamng.cad/UI', 'beamng.cad/Shared', 'beamng.cad/MainSwAddIn.cs'];
const workflows = {
  'project-companions': {
    label: 'Projects and companion assemblies',
    files: /^(?:ProjectSession|ProjectWorkspace\.Links|CompanionAssembly|CompanionAttachment|CompanionOpening|AssociationAssembly|CompanionBody|FreshProjectCreation|SavedProjectOpening|PinnedCadProject|VehicleProject|ComponentWorkflow\.Companion)/,
    pages: ['guides/companion', 'start/first-vehicle', 'reference/files'],
    refresh: 'Check the source and companion file pairs, project creation, navigation and link recovery.'
  },
  'cad-assignments': {
    label: 'CAD selection and component assignments',
    files: /^(?:Assignment|ComponentAssignment|ComponentGroup|ComponentEstimate|ComponentPhysical|ComponentPreview|ComponentWorkflow\.(?:Capture|Drafts)|PhysicalAssignment|Selection|SolidWorks(?:Capture|Selection)|TaggedCad|VehicleCadIntake|CaptureManifest|ReferenceSkeleton|SketchPoint|ViewportThumbnail|WheelBodyRole)/,
    pages: ['guides/selection', 'guides/components', 'guides/reference-skeleton'],
    refresh: 'Review saved selections, component ownership, physical assignments and the CAD reference examples.'
  },
  'materials-appearance': {
    label: 'Materials and appearance',
    files: /^(?:Appearance|AssociationAssembly\.Appearances|BulkMaterial|CadMaterial|CoiloverAppearance|ComponentWorkflow\.Materials|Material|NativeAppearance|ProjectMaterial|ProjectMassEdit|ProjectWorkspace\.Materials|SolidWorks(?:Appearance|Material)|VisualAssignment)/,
    pages: ['guides/appearance', 'guides/calibration', 'guides/components', 'guides/coilovers'],
    refresh: 'Check material assignment, body appearance and CAD material capture in the guides.'
  },
  'frame-preparation': {
    label: 'Frame preparation and preview',
    files: /^(?:Frame|SavedFrame|FixtureReview|GpuFrame|Hull|Preview|StaticFrame|PreparationFile|AxisMapping|ComponentWorkflow\.(?:Preview|VehicleCalibration)|VehicleCalibrationApi|preview_search_worker)/,
    pages: ['guides/frame', 'guides/calibration'],
    refresh: 'Review frame selection, hull preview, fixture review and the calibration controls.'
  },
  'vehicle-connections': {
    label: 'Vehicle joints, mounts and driveline',
    files: /^(?:AssociationAssembly\.Coilover|Attachment|Coilover|ComponentWorkflow\.(?:Attachment|AutoConnect|Brakes|Driveline|Fastener|Joints|LimitStrap|Rack|RegisteredActions|Steering|Suspension|Weld)|Driveline|driveline_presets|Fastener|ImportedTemplate|Joint|LimitStrap|Mount|MovingMembers|NativeMate|ProjectWorkspace\.SeatCamera|SeatCamera(?:Editor|Rules)|RackSetup|SteeringWheel|Template|VehicleConfiguration|WeldPath)/,
    pages: ['guides/components', 'guides/joints', 'guides/mounts', 'guides/coilovers', 'guides/suspension', 'guides/shafts'],
    refresh: 'Review mate authoring, attachment points, suspension setup and driveline editing.'
  },
  'package-delivery': {
    label: 'Build, verify and install',
    files: /^(?:CapturedVariant|ExportDialog|ModManager|VehicleReadiness|VehicleTestJobs)/,
    pages: ['guides/verification', 'guides/install-package', 'reference/files'],
    refresh: 'Review package creation, verification controls, selection of a build and installation.'
  },
  application: {
    label: 'Shared workspace and settings',
    pages: ['start/install', 'start/settings', 'reference/troubleshooting', 'contributors/development', 'start/first-vehicle'],
    refresh: 'Review shared navigation, settings and workflow entry points. Assign new workflow-specific sources to their owner.'
  }
};

export const applicationDefinitions = Object.fromEntries(Object.entries(workflows).map(([id, workflow]) => [
  id, {label: workflow.label, sources: applicationRoots, refresh: workflow.refresh, pages: workflow.pages}
]));

export function applicationGroupForSource(path) {
  // Match a shader by its owning directory and partial C# classes by filename.
  const name = path.split('/').slice(path.startsWith('beamng.cad/Shared/') ? 3 : 2).join('/') || path.split('/').at(-1);
  // A specialized partial (e.g. AssociationAssembly.Appearances) belongs to its
  // editing workflow, even when other partials implement the companion lifecycle.
  for (const [id, workflow] of Object.entries(workflows)) {
    if (id !== 'project-companions' && workflow.files?.test(name)) return id;
  }
  return workflows['project-companions'].files.test(name) ? 'project-companions' : 'application';
}

export function applicationGroupsForPage(slug) {
  return Object.keys(workflows).filter(id => workflows[id].pages.includes(slug.replace(/\.mdx?$/, '')));
}

export function panelEvidenceGroup(stage) {
  if (stage === 'Project · Vehicle setup · Layout') return 'application';
  if (stage === 'Project · Physics import') return 'vehicle-connections';
  const section = stage.split(' · ')[0];
  if (section === 'Components') return stage.includes('Appearance') ? 'materials-appearance' : 'cad-assignments';
  const group = {
    Project: 'project-companions', Materials: 'materials-appearance', Frame: 'frame-preparation',
    Joints: 'vehicle-connections', Build: 'package-delivery', Verify: 'package-delivery', Delivery: 'package-delivery'
  }[section];
  if (!group) throw new Error('Assign handbook panel to a review workflow: ' + stage);
  return group;
}
