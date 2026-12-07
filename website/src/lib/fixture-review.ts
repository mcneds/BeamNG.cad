import * as THREE from 'three/webgpu';
import data from '../handbook/flex-fixture.json';
import { createCadViewport } from './cad-viewport';

export async function showFixture(root: HTMLElement, signal: AbortSignal) {
  const positions = new Map(data.nodes.map(node => [node.id, new THREE.Vector3().fromArray(node.position)]));
  const bounds = new THREE.Box3().setFromPoints([...positions.values()]);
  const limits = [0, 1, 2].map(axis => [bounds.min.getComponent(axis), bounds.max.getComponent(axis)]);
  const span = Math.max(...limits.map(([lo, hi]) => hi - lo));
  // GraphView.Project measures pitch towards the underside of this fixture.
  const {yaw, pitch} = data;
  const direction = new THREE.Vector3(-Math.sin(yaw)*Math.cos(pitch), -Math.cos(yaw)*Math.cos(pitch), -Math.sin(pitch));
  const viewport = await createCadViewport(root, limits, 'Flex fixture. Orbit with arrow keys, zoom with + or -, reset with Home.', signal, {direction, fill: .65});
  signal.throwIfAborted();

  const geometry = new THREE.BufferGeometry().setFromPoints(data.beams.flatMap(([a,b]) => [positions.get(a)!, positions.get(b)!]));
  const lines = new THREE.LineBasicNodeMaterial({color: 0x475765});
  viewport.scene.add(new THREE.LineSegments(geometry, lines));
  const sphere = new THREE.SphereGeometry(span * .012, 16, 10);
  const fixed = new THREE.MeshBasicNodeMaterial({color: 0x51aaff, depthTest: false, depthWrite: false, transparent: true});
  const loaded = new THREE.MeshBasicNodeMaterial({color: 0xff6944, depthTest: false, depthWrite: false, transparent: true});
  function mark(id: string, material: THREE.MeshBasicNodeMaterial) {
    const marker = new THREE.Mesh(sphere, material);
    marker.renderOrder = material === neutral ? 0 : 4;
    marker.position.copy(positions.get(id)!);
    viewport.scene.add(marker);
  }
  const neutral = new THREE.MeshBasicNodeMaterial({color: 0x94a3b8});
  const labelTextures: THREE.CanvasTexture[] = [];
  const labelMaterials: THREE.SpriteMaterial[] = [];
  function label(text: string, anchor: THREE.Vector3, above = false) {
    const canvas = document.createElement('canvas');
    canvas.width = 12 + text.length * 17;
    canvas.height = 44;
    const ctx = canvas.getContext('2d')!;
    ctx.fillStyle = '#111923';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.font = '26px sans-serif';
    ctx.fillStyle = 'white';
    ctx.fillText(text, 4, 31);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    const material = new THREE.SpriteMaterial({map: texture, depthTest: false});
    const sprite = new THREE.Sprite(material);
    sprite.center.set(-.05, above ? -.15 : 1);
    sprite.position.copy(anchor);
    const height = span * .074;
    sprite.scale.set(height * canvas.width / canvas.height, height, 1);
    sprite.renderOrder = 3;
    viewport.scene.add(sprite);
    labelTextures.push(texture);
    labelMaterials.push(material);
  }
  for (const id of positions.keys()) {
    if (!data.fixed.includes(id) && !(id in data.loads)) mark(id, neutral);
  }
  for (const id of data.fixed) {
    mark(id, fixed);
    label(id, positions.get(id)!);
  }
  const arrows: THREE.ArrowHelper[] = [];
  function addArrow(arrow: THREE.ArrowHelper) {
    for (const part of [arrow.line, arrow.cone]) {
      const material = part.material as THREE.Material;
      material.depthTest = false;
      part.renderOrder = 1;
    }
    viewport.scene.add(arrow);
    arrows.push(arrow);
  }
  for (const [id, vector] of Object.entries(data.loads)) {
    mark(id, loaded);
    label(id, positions.get(id)!);
    const delta = new THREE.Vector3().fromArray(vector);
    const length = span * .25 * delta.length();
    const arrow = new THREE.ArrowHelper(delta.normalize(), positions.get(id), length, 0xff6944, length * .24, length * .14);
    addArrow(arrow);
  }
  const center = bounds.getCenter(new THREE.Vector3());
  const axes = [
    {name:'+X left', direction:new THREE.Vector3(1,0,0), color:0xff4a4a},
    {name:'-Y front', direction:new THREE.Vector3(0,-1,0), color:0x58b86b},
    {name:'+Z up', direction:new THREE.Vector3(0,0,1), color:0x638dff},
  ];
  for (const axis of axes) {
    const arrow = new THREE.ArrowHelper(axis.direction, center, span*.35, axis.color, span*.025, span*.015);
    addArrow(arrow);
    label(axis.name, center.clone().addScaledVector(axis.direction, span*.35), true);
  }
  signal.addEventListener('abort', () => {
    for (const resource of [geometry, lines, sphere, fixed, loaded, neutral, ...arrows, ...labelMaterials, ...labelTextures]) resource.dispose();
  }, {once: true});
  viewport.render();
}
