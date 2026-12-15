import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { applicationGroupForSource, applicationGroupsForPage, panelEvidenceGroup } from './application-evidence.mjs';
import { groupFor } from './doc-evidence.mjs';

test('workflow ownership covers shared pages, partial classes and new UI files', () => {
  for (const [file, group] of Object.entries({
    'Preparation/SavedFrame.cs':'frame-preparation',
    'Preparation/AssociationAssembly.Update.cs':'project-companions',
    'Preparation/AssociationAssembly.Appearances.cs':'materials-appearance',
    'Preparation/ProjectMassEdit.cs':'materials-appearance',
    'Preparation/CadMaterialAudit.cs':'materials-appearance',
    'Preparation/CadMaterialContext.cs':'materials-appearance',
    'Preparation/AssociationAssembly.CoiloverReplacement.cs':'vehicle-connections',
    'UI/PreviewShaders/view.frag':'frame-preparation',
    'UI/ComponentAssignmentList.cs':'cad-assignments',
    'UI/ModManager.cs':'package-delivery',
    'Shared/Application/SeatCameraRules.cs':'vehicle-connections',
    'Shared/Controls/SeatCameraEditor.cs':'vehicle-connections',
    'UI/NewPanel.cs':'application'
  })) assert.equal(applicationGroupForSource('beamng.cad/'+file),group);
  assert.equal(groupFor('guides/companion.mdx'),'project-companions');
  assert.equal(groupFor('guides/calibration.mdx'),'frame-calibration');
  assert.deepEqual(applicationGroupsForPage('guides/calibration.mdx'), ['materials-appearance','frame-preparation']);
});

test('captured panels identify the workflow that owns the visible controls', () => {
  for (const [stage, group] of Object.entries({
    'Project · Source':'project-companions', 'Project · Vehicle setup · Layout':'application',
    'Project · Physics import':'vehicle-connections', 'Components · CAD assignment':'cad-assignments',
    'Components · Appearance':'materials-appearance', Materials:'materials-appearance',
    Joints:'vehicle-connections', Frame:'frame-preparation', Delivery:'package-delivery'
  })) assert.equal(panelEvidenceGroup(stage),group);
  assert.throws(() => panelEvidenceGroup('Unknown stage'), /Assign handbook panel/);
});

test('CI reports changed workflow files while full checks retain unrelated review debt', t => {
  const root = mkdtempSync(join(tmpdir(), 'handbook-evidence-'));
  t.after(() => rmSync(root,{recursive:true,force:true}));
  for (const dir of ['website/scripts','website/src/data','beamng.cad/FramePipeline','beamng.cad/UI','beamng.cad/Preparation']) {
    mkdirSync(join(root,dir),{recursive:true});
  }
  for (const file of ['doc-evidence.mjs','application-evidence.mjs']) {
    copyFileSync(new URL(file,import.meta.url),join(root,'website/scripts',file));
  }
  const run = (cmd,args) => spawnSync(cmd,args,{cwd:root,encoding:'utf8'});
  const git = (...args) => {const result=run('git',args); assert.equal(result.status,0,result.stderr);};
  const check = (...args) => run(process.execPath,['website/scripts/doc-evidence.mjs',...args]);
  const put = (file,text) => writeFileSync(join(root,file),text);
  const links='beamng.cad/UI/ProjectWorkspace.Links.cs', frame='beamng.cad/UI/FrameWorkflow.cs';
  put('beamng.cad/MainSwAddIn.cs','entry'); put(links,'reviewed link'); put(frame,'reviewed frame');
  for (const group of ['project-companions','frame-preparation','application']) {
    const review=check('--review','--group='+group); assert.equal(review.status,0,review.stderr);
  }
  put(frame,'outstanding before this change');
  git('init','-q'); git('add','.'); git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-qm','Baseline');
  const ci = () => check('--strict','--changed-since=HEAD');
  assert.equal(ci().status,0);
  assert.equal(check('--strict','--changed-since=').status,1);
  assert.equal(check('--strict','--changed-since='+'0'.repeat(40)).status,1); // First push includes the full tree.
  assert.equal(check('--strict','--group=frame-preparation').status,1);
  put(links,'changed link');
  let result=ci(); assert.equal(result.status,1); assert.match(result.stderr,/guides\/companion/);
  assert.ok(result.stderr.includes(links)); assert.ok(!result.stderr.includes(frame));
  const registryFile=join(root,'website/src/data/doc-evidence.json');
  const frameReview=()=>JSON.parse(readFileSync(registryFile)).groups['frame-preparation'];
  const old=frameReview(); assert.equal(check('--review','--group=project-companions').status,0);
  assert.deepEqual(frameReview(),old); assert.equal(ci().status,0);
  // A move must check the old owner for deletion and the new owner for addition.
  const destination='beamng.cad/UI/NewPanel.cs';
  renameSync(join(root,links),join(root,destination)); git('add','-A');
  result=ci(); assert.equal(result.status,1); assert.ok(result.stderr.includes(links));
  assert.ok(result.stderr.includes(destination)); assert.ok(!result.stderr.includes(frame));
  rmSync(join(root,'beamng.cad/MainSwAddIn.cs'));
  assert.ok(ci().stderr.includes('beamng.cad/MainSwAddIn.cs'));
});
