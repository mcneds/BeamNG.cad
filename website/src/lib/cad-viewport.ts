import * as THREE from 'three/webgpu';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

export function surfaceGeometry(data: {positions: number[][]; triangles: number[][]}) {
  const mesh = new THREE.BufferGeometry();
  mesh.setAttribute('position', new THREE.Float32BufferAttribute(data.positions.flat(), 3));
  if (data.triangles.length) mesh.setIndex(data.triangles.flat());
  mesh.computeVertexNormals();
  return mesh;
}

export async function createCadViewport(root: HTMLElement, bounds: number[][], label: string, signal: AbortSignal, orthographic?: {direction: THREE.Vector3; fill: number},
  nativeCamera?: {offset: THREE.Vector3; horizontalFov: number; aspect: number}) {
  const viewport = root.querySelector<HTMLElement>('[data-viewport]')!;
  const fallback = root.querySelector<HTMLElement>('[data-fallback]')!;
  const status = root.querySelector<HTMLElement>('[data-status]')!;
  const surface = document.createElement('canvas');
  // Three's fallback backend expects a WebGL context before its extension check.
  if (!('gpu' in navigator && navigator.gpu) && !surface.getContext('webgl2', {antialias:true, alpha:false})) {
    throw new Error('WebGPU and WebGL2 are unavailable.');
  }
  const renderer = new THREE.WebGPURenderer({ canvas:surface, antialias:true, alpha:false });
  try {
    await renderer.init();
    signal.throwIfAborted();
  } catch (error) { renderer.dispose(); throw error; }
  const events = new AbortController();
  const canvas = renderer.domElement;
  let disposed = false;
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  root.dataset.backend = 'isWebGPUBackend' in renderer.backend && renderer.backend.isWebGPUBackend ? 'WebGPU' : 'WebGL2';
  canvas.setAttribute('aria-label', label);
  canvas.setAttribute('role', 'img');
  viewport.append(canvas);
  fallback.hidden = true;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#111923');
  const center = new THREE.Vector3().fromArray(bounds.map(([lo, hi]) => (lo + hi) / 2));
  const extent = Math.max(...bounds.map(([lo, hi]) => hi - lo), 0.001);
  const camera = orthographic ? new THREE.OrthographicCamera(-extent, extent, extent, -extent, extent / 100, extent * 100) : new THREE.PerspectiveCamera(38, 1, extent / 100, extent * 100);
  camera.up.set(0, 0, 1);
  const controls = new OrbitControls(camera, canvas);
  controls.target.copy(center);
  controls.minDistance = extent * .3;
  controls.maxDistance = extent * 6;
  scene.add(new THREE.HemisphereLight(0xd9eaff, 0x38424f, 2.3));
  const sun = new THREE.DirectionalLight(0xffffff, 3);
  sun.position.set(-2, -3, 5);
  scene.add(sun);
  const render = () => { if (!disposed && !document.hidden && !canvas.hidden) renderer.render(scene, camera); };
  function setAspect(aspect: number) {
    if (camera instanceof THREE.PerspectiveCamera) {
      camera.aspect = aspect;
      if (nativeCamera) {
        const halfWidth = Math.tan(THREE.MathUtils.degToRad(nativeCamera.horizontalFov / 2));
        camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(halfWidth / Math.min(aspect, nativeCamera.aspect)));
      }
    }
    else {
      const halfHeight = extent / (2 * orthographic!.fill * Math.min(aspect,1));
      camera.left = -halfHeight * aspect; camera.right = -camera.left;
      camera.top = halfHeight; camera.bottom = -halfHeight;
    }
    camera.updateProjectionMatrix();
  }
  function resize() {
    const {clientWidth: width, clientHeight: height} = viewport;
    if (!width || !height) return;
    setAspect(width / height);
    renderer.setSize(width, height, false);
    render();
  }
  function view(name: string) {
    const offsets:Record<string,number[]>={perspective:[1.4,-1.7,1.1],side:[1,0,.001],top:[0,0,1]};
    const direction = orthographic && name === 'perspective' ? orthographic.direction.clone().normalize() :
      new THREE.Vector3(...offsets[name] as [number,number,number]).normalize();
    setAspect(Math.max(1,viewport.clientWidth)/Math.max(1,viewport.clientHeight));
    if (camera instanceof THREE.OrthographicCamera) {
      camera.zoom = 1;
      camera.position.copy(center).addScaledVector(direction,extent*2);
      controls.target.copy(center); camera.updateProjectionMatrix(); controls.update(); render(); return;
    }
    if (nativeCamera && name === 'perspective') {
      camera.position.copy(center).add(nativeCamera.offset);
      controls.target.copy(center);
      controls.update();
      render();
      return;
    }
    camera.position.copy(center).add(direction);camera.lookAt(center);
    const inverse=camera.quaternion.clone().invert(),tan=Math.tan(THREE.MathUtils.degToRad(camera.fov/2));
    let distance=0;
    for(const x of bounds[0])for(const y of bounds[1])for(const z of bounds[2]){
      const corner=new THREE.Vector3(x,y,z).sub(center).applyQuaternion(inverse);
      distance=Math.max(distance,Math.abs(corner.y)/tan+corner.z,Math.abs(corner.x)/(tan*camera.aspect)+corner.z);
    }
    camera.position.copy(center).add(direction.multiplyScalar(distance*1.2));controls.target.copy(center);controls.update();render();
  }

  canvas.tabIndex = 0;
  canvas.addEventListener('keydown', event => {
    switch (event.key) {
      case 'ArrowLeft': controls.rotateLeft(.12); break;
      case 'ArrowRight': controls.rotateLeft(-.12); break;
      case 'ArrowUp': controls.rotateUp(.12); break;
      case 'ArrowDown': controls.rotateUp(-.12); break;
      case '+': case '=': controls.dollyIn(1 / 1.15); break;
      case '-': controls.dollyOut(1 / 1.15); break;
      case 'Home': view('perspective'); break;
      default: return;
    }
    event.preventDefault(); controls.update(); render();
  }, {signal:events.signal});
  const observer = new ResizeObserver(resize);
  observer.observe(viewport);
  controls.addEventListener('change', render);
  document.addEventListener('visibilitychange', render, {signal: events.signal});
  const lost = () => {
    if (disposed) return;
    status.textContent = 'Graphics context lost. Reload the page to restart the 3D view.';
    fallback.hidden = false;
    canvas.hidden = true;
  };
  renderer.onDeviceLost = lost;
  canvas.addEventListener('webglcontextlost', lost, {signal: events.signal});
  function dispose() {
    if (disposed) return;
    disposed = true;
    events.abort();
    observer.disconnect();
    controls.dispose();
    renderer.dispose();
    canvas.remove();
    fallback.hidden = false;
  }
  signal.addEventListener('abort', dispose, {once: true});
  view('perspective');
  resize();
  return {scene, render, view, dispose};
}
