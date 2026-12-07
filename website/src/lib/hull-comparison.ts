import * as THREE from 'three/webgpu';
import {createCadViewport, surfaceGeometry} from './cad-viewport';

interface HullScene {
  center: number[];
  scale: number;
  camera: number[];
  horizontalFov: number;
  positions: number[][];
  triangles: number[][];
  estimate: number[][];
  prepared: number[][];
}

export async function showHullComparison(root:HTMLElement, signal:AbortSignal) {
  const request = await fetch('/assets/hull-comparison/scene.json', {signal});
  if (!request.ok) throw new Error('Hull comparison could not be loaded');
  const data: HullScene = await request.json();
  signal.throwIfAborted();
  const bounds = data.center.map((center, axis) => {
    const radius = data.positions.reduce((max, point) => Math.max(max, Math.abs(point[axis] - center)), 0);
    return [center - radius, center + radius];
  });
  const camera = new THREE.Vector3().fromArray(data.camera).multiplyScalar(data.scale);
  const viewport = await createCadViewport(root, bounds, 'CAD frame with selected hull edges', signal, undefined, {
    offset: camera, horizontalFov: data.horizontalFov, aspect: 810 / 480,
  });
  const source = new THREE.Mesh(surfaceGeometry(data), new THREE.MeshBasicMaterial({
    color: 0xaab9c8, side: THREE.DoubleSide, transparent: true, opacity: .55, depthWrite: false,
  }));
  viewport.scene.add(source);
  const material = new THREE.LineBasicMaterial({color: 0xffa528, depthTest: false, transparent: true});
  function makeLines(points:number[][]) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(points.flat(), 3));
    const lines = new THREE.LineSegments(geometry, material);
    lines.renderOrder = 1;
    viewport.scene.add(lines);
    return lines;
  }
  const estimate = makeLines(data.estimate);
  const prepared = makeLines(data.prepared);
  const choice = root.querySelector<HTMLSelectElement>('[data-hull-mode]')!;
  function select() {
    estimate.visible = choice.value === 'estimate';
    prepared.visible = !estimate.visible;
    viewport.render();
  }
  choice.addEventListener('change', select, {signal});
  signal.addEventListener('abort', () => {
    source.geometry.dispose();
    source.material.dispose();
    estimate.geometry.dispose();
    prepared.geometry.dispose();
    material.dispose();
  }, {once: true});
  select();
}
