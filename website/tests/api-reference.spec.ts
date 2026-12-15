import reference from '../src/data/api-reference.json' with { type: 'json' };
import { controls } from '../src/handbook/panels';
import { test, expect } from '@playwright/test';

test('look up an add-in button and follow its public counterpart', async ({ page }) => {
  await page.goto('/reference/add-in-buttons/');
  await page.getByRole('searchbox', { name: 'Find a button' }).fill('test.plan');
  await expect(page.locator('#submit-package')).toBeVisible();
  await expect(page.locator('#scan-native-mates')).toBeHidden();
  await page.locator('#submit-package').getByRole('link', { name: 'test.plan' }).click();
  await expect(page).toHaveURL(/\/reference\/automation-api\/#test-plan$/);
  await expect(page.locator('#test-plan').getByRole('link', { name:'Submit package' })).toBeVisible();
});

test('older button links explain the current action outside the live inventory', async ({ page }) => {
  for (const [old, target] of [['capture-draft-points', 'capture'], ['convert-current-layout', 'import-reviewed-graph']]) {
    await page.goto('/reference/add-in-buttons/#' + old);
    const note = page.locator('#' + old);
    await expect(note).toBeInViewport();
    await expect(page.locator('[data-button-entry]#' + old)).toHaveCount(0);
    await note.getByRole('link').click();
    await expect(page.locator('[data-button-entry]#' + target)).toBeInViewport();
  }
});

for (const [anchor, id, label] of [
  ['approve-joint', 'joint.approve', 'Approve joint'],
  ['highlight-cad', 'joint.show', 'Highlight CAD'],
  ['capture-selected-cad-point', 'joint.capturePoint', 'Capture selected CAD point'],
  ['save-parameters', 'joint.setParameters', 'Save parameters'],
  ['bind-reviewed-joint', 'joint.bindReviewed', 'Bind reviewed joint'],
  ['bind-reviewed-joint', 'driveline.bindJoint', 'Bind reviewed joint'],
  ['moving-pieces-split-for-mates', 'member.inspect', 'Moving pieces / split for mates'],
  ['set-up-coilover-parts-and-springs', 'member.inspect', 'Set up coilover parts and springs'],
  ['classify-steering-rack-parts', 'member.inspect', 'Classify steering rack parts'],
  ['assign-to-selected-bodies', 'member.assignDraft', 'Assign to selected bodies'],
  ['zoom-to-selected-bodies', 'member.show', 'Zoom to selected bodies'],
  ['save-classifications', 'member.save', 'Save classifications'],
  ['frame-attachments', 'frame.inspectAttachments', 'Frame attachments…'],
  ['save-all', 'frame.saveAttachments', 'Save all'],
  ['bind-selected-joint', 'joint.bindReviewed', 'Bind selected joint'],
  ['bind-joint-centre-and-axis', 'driveline.bindJoint', 'Bind joint centre and axis'],
  ['mirror-from-opposite-side', 'joint.mirrorPoints', 'Mirror from opposite side'],
  ['remove-mirrored-point', 'joint.mirrorPoints', 'Remove mirrored point'],
  ['mirror-left-to-right', 'joint.mirrorPoints', 'Mirror left → right'],
  ['mirror-right-to-left', 'joint.mirrorPoints', 'Mirror right → left'],
  ['load-4wd-sample', 'driveline.prepareDraft', 'Load 4WD sample'],
  ['new-empty-graph', 'driveline.prepareDraft', 'New empty graph'],
  ['import-reviewed-graph', 'driveline.prepareDraft', 'Import reviewed graph'],
  ['fill-missing-4wd-sample-ratios', 'driveline.editDraft', 'Fill missing 4WD sample ratios'],
  ['add-device', 'driveline.editDraft', 'Add device'],
  ['save-settings', 'driveline.editDraft', 'Save settings'],
  ['add-launch-clutch', 'driveline.editDraft', 'Add launch clutch'],
  ['use-a-wheel-halfshaft', 'driveline.editDraft', 'Use a wheel halfshaft'],
  ['split-section', 'driveline.editDraft', 'Split section'],
  ['remove-driveline-selection', 'driveline.editDraft', 'Remove graph selection'],
  ['check-graph', 'driveline.checkGraph', 'Check graph'],
  ['apply-driveline-changes', 'driveline.applyGraph', 'Apply driveline changes'],
  ['assign-material', 'material.reviewCadAssignment', 'Assign material…'],
  ['assign-material', 'material.applyCadAssignment', 'Assign material…'],
  ['assign-to-cad-selection', 'material.reviewCadAssignment', 'Assign to CAD selection…'],
  ['assign-to-cad-selection', 'material.applyCadAssignment', 'Assign to CAD selection…'],
  ['set-material-for-current-cad-selection', 'material.reviewCadAssignment', 'Set material for current CAD selection'],
  ['set-material-for-current-cad-selection', 'material.applyCadAssignment', 'Set material for current CAD selection'],
  ['set-material-for-saved-component', 'material.reviewCadAssignment', 'Set material for saved component'],
  ['set-material-for-saved-component', 'material.applyCadAssignment', 'Set material for saved component'],
  ['set-material-for-saved-frame', 'material.reviewCadAssignment', 'Set material for saved frame'],
  ['set-material-for-saved-frame', 'material.applyCadAssignment', 'Set material for saved frame'],
  ['refresh-materials', 'material.auditCad', 'Refresh materials'],
  ['refresh-materials', 'material.readCadGroup', 'Refresh materials'],
  ['show-material-body-in-solidworks', 'material.showCadBody', 'Show in SolidWorks'],
  ['set-sheet-thickness', 'material.setSheetThickness', 'Set sheet thickness…'],
  ['apply-thickness', 'material.setSheetThickness', 'Apply thickness'],
  ['coilover-mass-material', 'material.setCoiloverMaterial', 'Coilover mass material…'],
  ['use-solidworks-material-for-selected-bodies', 'material.setCoiloverMaterial', 'Use SolidWorks material for selected bodies'],
  ['reset-selected-coilover-groups-to-solidworks-materials', 'material.setCoiloverMaterial', 'Reset selected coilover groups to SolidWorks materials'],
  ['steel-7-850-kg-m', 'material.setCoiloverMaterial', 'Steel (7,850 kg/m³)'],
  ['6061-aluminum-2-700-kg-m', 'material.setCoiloverMaterial', '6061 aluminum (2,700 kg/m³)'],
  ['seat-camera', 'project.setSeatCamera', 'Seat camera...'],
  ['open-companion', 'companion.openLinked', 'Open companion'],
  ['locate-existing-companion', 'companion.attach', 'Locate existing companion...'],
  ['open-source-project', 'companion.reviewWorkspace', 'Open source project'],
  ['open-current-companion', 'companion.openWorkspace', 'Open current companion'],
  ['brake-component-settings', 'component.setBrakeType', 'Brake component settings...'],
  ['set-caliper-contact-faces', 'component.measureCaliperFaces', 'Set caliper contact faces'],
  ['remeasure-caliper-faces', 'component.measureCaliperFaces', 'Remeasure caliper faces'],
  ['add-limit-strap', 'suspension.setLimitStrap', 'Add limit strap'],
  ['edit-limit-strap', 'suspension.setLimitStrap', 'Edit limit strap'],
  ['remove-limit-strap', 'suspension.setLimitStrap', 'Remove limit strap'],
  ['choose-build', 'package.selectBuild', 'Choose build...'],
  ['install-selected-build', 'package.install', 'Install selected build'],
  ['apply-to-selected-build', 'package.applyProfile', 'Apply to selected build'],
  ['follow-latest-package', 'package.inspectDelivery', 'Follow latest package'],
  ['create-independent-mod-copy', 'package.copyProject', 'Create independent mod copy...'],
  ['capture-solidworks-viewport', 'package.captureViewport', 'Capture SolidWorks viewport'],
  ['choose-image', 'package.createPreview', 'Choose image...'],
  ['use-hull-image', 'package.createPreview', 'Use hull image'],
  ['save-for-future-builds', 'package.saveProfile', 'Save for future builds'],
  ['refresh-status', 'package.inspectDelivery', 'Refresh status'],
  ['open-saved-project', 'project.openSaved', 'Open saved project…'],
  ['open-saved-project-from-template', 'project.openSaved', 'Open saved project'],
  ['resume-current-assembly', 'project.openSaved', 'Resume current assembly'],
  ['new-from-cad', 'project.createFresh', 'New from CAD…'],
  ['choose-project-location', 'project.createFresh', 'Choose project location…'],
  ['start-fresh-from-cad', 'project.createFresh', 'Start fresh from CAD'],
  ['import-physics-template', 'project.importPhysicsTemplate', 'Import physics template'],
  ['reset-to-imported-template', 'project.resetImportedTemplate', 'Reset to imported template'],
  ['package-saved-appearances', 'component.packageAppearances', 'Package saved appearances'],
  ['align-appearance', 'component.alignAppearance', 'Align appearance'],
  ['apply-alignment', 'component.alignAppearance', 'Apply alignment'],
  ['save-visual-assignment', 'component.saveVisualAssignment', 'Save visual assignment'],
  ['new-component', 'component.createGroup', 'New component'],
  ['create-new-group', 'component.createGroup', 'Create new group'],
  ['set-to-selected', 'component.editPhysicalAssignment', 'Set to selected'],
  ['add-to-component', 'component.editPhysicalAssignment', 'Add to component'],
  ['assign-whole-components', 'component.editPhysicalAssignment', 'Assign whole components'],
  ['remove-selected', 'component.editPhysicalAssignment', 'Remove selected'],
  ['remove-component', 'project.removeSelection', 'Remove component'],
  ['remove', 'project.removeSelection', 'Remove'],
  ['remove-and-hide', 'component.excludeCopiedBodies', 'Remove and hide'],
  ['recover-and-hide', 'component.excludeCopiedBodies', 'Recover and hide'],
  ['remove-selected', 'component.excludeCopiedBodies', 'Remove selected'],
  ['clear-bodies', 'component.editPhysicalAssignment', 'Clear bodies'],
  ['show-in-solidworks', 'component.showAssignment', 'Show in SolidWorks'],
  ['generate-component-preview', 'component.preview', 'Generate / preview'],
  ['estimate-from-cad', 'component.estimateFromCad', 'Estimate from CAD'],
  ['refresh-tagged-cad', 'project.refreshTaggedCad', 'Refresh tagged CAD'],
  ['capture', 'component.captureMountPoints', 'Capture'],
  ['verify-scenarios', 'package.checkScenarios', 'Verify scenarios'],
  ['verify-package', 'package.checkAttachments', 'Verify package'],
  ['check-archive-spawn', 'package.checkSpawn', 'Check archive spawn'],
  ['choose-vehicle-calibration', 'project.selectVehicleCalibration', 'Choose vehicle calibration'],
  ['clear-calibration', 'project.clearVehicleCalibration', 'Clear calibration'],
]) {
  test(`${label} links to ${id} and back`, async ({ page }) => {
    await page.goto('/reference/add-in-buttons/#' + anchor);
    await page.locator('[id="' + anchor + '"]').getByRole('link', { name: id }).click();
    const operation = page.locator('[id="' + id.replace('.', '-') + '"]');
    await expect(operation).toBeInViewport();
    const buttonLink = operation.locator('a[href="../add-in-buttons/#' + anchor + '"]');
    await expect(buttonLink).toContainText(label);
    await buttonLink.click();
    await expect(page).toHaveURL(new RegExp('#' + anchor + '$'));
  });
}

test('all public command links are reciprocal, including secondary operations and captured panels', async ({ page }) => {
  const commands = reference.buttons.filter(b => b.coverage === 'public');
  const links = async (path: string) => {
    await page.goto('/reference/' + path + '/');
    return page.locator('section[id] a[href^="../"]').evaluateAll(nodes =>
      nodes.map(node => [node.closest('section[id]')?.id, node.getAttribute('href')]));
  };
  const buttons = await links('add-in-buttons');
  const operations = await links('automation-api');
  const panels = await links('workspace-panels');
  const material = 'show-material-body-in-solidworks';
  expect(controls.get(material)?.menu.stage).toBe('Materials');
  expect(panels).toContainEqual([material, '../add-in-buttons/#' + material]);
  expect(buttons).toContainEqual([material, '../workspace-panels/#' + material]);
  expect(controls.get('show-in-solidworks')?.menu.stage).not.toBe('Materials');
  for (const command of commands) {
    for (const operation of command.operations ?? []) {
      const anchor = operation.replaceAll('.', '-');
      expect(buttons).toContainEqual([command.id, '../automation-api/#' + anchor]);
      expect(operations).toContainEqual([anchor, '../add-in-buttons/#' + command.id]);
    }
    if (controls.has(command.id)) {
      expect(buttons).toContainEqual([command.id, '../workspace-panels/#' + command.id]);
      expect(panels).toContainEqual([command.id, '../add-in-buttons/#' + command.id]);
    }
  }
});
