type Point = [number, number];
type CatalogScene = { html: string; description: string };

const n = (value: number) => Number(value.toFixed(2));
const xy = (point: Point) => point.map(n).join(',');
const escape = (value: string) => value.replaceAll('&', '&amp;').replaceAll('<', '&lt;')
  .replaceAll('>', '&gt;').replaceAll('"', '&quot;');
const path = (points: Point[], cls = 'model-member', close = false) =>
  '<path class="' + cls + '" d="M' + points.map(xy).join('L') + (close ? 'Z' : '') + '"/>';
const text = (x: number, y: number, value: string, cls = '', anchor = 'middle') =>
  '<text x="' + x + '" y="' + y + '" class="' + cls + '" text-anchor="' + anchor + '">' + escape(value) + '</text>';
const circle = (point: Point, radius: number, cls = 'model-node') =>
  '<circle cx="' + n(point[0]) + '" cy="' + n(point[1]) + '" r="' + radius + '" class="' + cls + '"/>';
const neutral = (points: Point[]) =>
  '<path class="model-rest" style="stroke-dasharray:none" d="M' + points.map(xy).join('L') + '"/>';

function arrow(from: Point, to: Point, cls = 'model-force') {
  const angle = Math.atan2(to[1] - from[1], to[0] - from[0]);
  const size = Math.min(7, Math.hypot(to[0] - from[0], to[1] - from[1]) * .35);
  const head = (offset: number): Point => [to[0] - size * Math.cos(angle + offset), to[1] - size * Math.sin(angle + offset)];
  return path([from, to], cls) + path([head(-.5), to, head(.5)], cls);
}

function clamp(x: number, top: number, bottom: number) {
  return path([[x - 11, top], [x, top], [x, bottom], [x - 11, bottom]], 'model-support', true)
    + [0, 1, 2, 3].map(i => neutral([[x - 18, top + 8 + i * (bottom - top - 8) / 4], [x - 11, top + i * (bottom - top - 8) / 4]])).join('');
}

function spring(top: Point, bottom: Point) {
  const dx = bottom[0] - top[0], dy = bottom[1] - top[1], length = Math.hypot(dx, dy);
  const points: Point[] = [top, [top[0] + .15 * dx, top[1] + .15 * dy]];
  for (let i = 0; i <= 8; i++) {
    const t = .2 + .6 * i / 8, offset = i === 0 || i === 8 ? 0 : i % 2 ? 6 : -6;
    points.push([top[0] + t * dx - offset * dy / length, top[1] + t * dy + offset * dx / length]);
  }
  points.push([top[0] + .85 * dx, top[1] + .85 * dy], bottom);
  return path(points);
}

function gauge(from: Point, to: Point) {
  const dx = to[0] - from[0], dy = to[1] - from[1], length = Math.hypot(dx, dy);
  const tick: Point = [-4 * dy / length, 4 * dx / length];
  return path([from, to], 'model-dimension') + [from, to].map(p => path([
    [p[0] - tick[0], p[1] - tick[1]], [p[0] + tick[0], p[1] + tick[1]],
  ], 'model-dimension')).join('');
}

function scene(description: string, drawing: string): CatalogScene {
  return {
    html: '<svg xmlns="http://www.w3.org/2000/svg" class="model-catalog-svg" viewBox="0 0 420 230" role="img" focusable="false" aria-label="'
      + escape(description) + '">' + drawing + '</svg>',
    description,
  };
}

function alphaWrap() {
  const input: Point[][] = [
    [[82,64],[124,64],[82,112]], [[124,64],[124,112],[82,112]],
    [[82,112],[124,112],[82,164]], [[124,112],[124,164],[82,164]],
    [[124,138],[192,138],[124,164]], [[192,138],[192,164],[124,164]],
    [[215,138],[264,138],[215,164]], [[264,138],[264,164],[215,164]],
    [[264,64],[310,64],[264,112]], [[310,64],[310,112],[264,112]],
    [[264,112],[310,112],[264,164]], [[310,112],[310,164],[264,164]],
  ];
  return scene('Schematic top view: a coarse wrap encloses triangle input, retains a large concavity and bridges a small gap. Alpha and offset control the enclosure before a separate grid controls graph density.',
    path([[58,43],[146,43],[158,99],[236,99],[248,43],[334,43],[350,187],[57,187]], 'model-surface', true)
    + input.map(triangle => path(triangle, 'model-mesh', true)).join('')
    + text(104,27,'Input triangles') + neutral([[104,32],[104,59]])
    + text(312,27,'Wrap boundary') + neutral([[312,32],[332,43]])
    + text(205,216,'Small gap bridged') + neutral([[205,200],[205,164]]));
}

function timoshenko() {
  // Qualitative kinematics: section rotation follows bending, while shear also changes the centreline slope.
  const point = (t: number): Point => [63 + 284 * t, 88 + 40 * t * t * (3 - t) / 2 + 24 * t];
  const sections = [.3,.55,.8,1].map(t => {
    const p = point(t), rotation = Math.atan(40 * (3 * t - 1.5 * t * t) / 284);
    return path([[p[0] + 19 * Math.sin(rotation), p[1] - 19 * Math.cos(rotation)],
      [p[0] - 19 * Math.sin(rotation), p[1] + 19 * Math.cos(rotation)]]);
  }).join('');
  const marked = point(.8);
  return scene('Schematic cantilever: a transverse tip force bends the member while its sections rotate. Timoshenko kinematics retain shear deformation, so section rotation need not equal the centreline slope; this is not a solved displacement field.',
    clamp(63,66,113) + path([[63,88],[347,88]], 'model-rest')
    + path(Array.from({ length: 25 }, (_, i) => point(i / 24))) + sections
    + path([[marked[0],marked[1]-26],[marked[0],marked[1]+24]], 'model-rest')
    + arrow([347,65], point(1)) + text(367,92,'F','model-force-text')
    + text(50,144,'Fixed') + text(253,39,'Section rotation')
    + neutral([[253,47],[278,79],[marked[0]+4,marked[1]-19]])
    + text(213,210,'Bending + shear'));
}

function cstMembrane() {
  const original: Point[] = [[91,55],[91,174],[283,114]];
  const stretched: Point[] = [[91,55],[91,174],[332,114]];
  return scene('Schematic CST element: moving one vertex in the sheet plane gives a linear displacement field and a constant strain inside the triangle. It carries in-plane extension and shear; independent transverse bending is absent.',
    clamp(91,55,174) + path(stretched, 'model-surface', true) + path(original, 'model-rest', true)
    + stretched.map(point => circle(point,5)).join('') + arrow([332,114],[388,114])
    + text(373,96,'F','model-force-text') + arrow([283,179],[332,179],'model-motion')
    + text(243,208,'In-plane extension','model-motion-text')
    + text(210,30,'Constant strain') + text(64,204,'Fixed edge'));
}

function mitc3plus() {
  const project = (x: number, y: number): Point => [75 + 230 * x + 28 * y, 101 - 43 * y];
  let mesh = path([project(0,0),project(1,0),project(1,1),project(0,1)], 'model-surface', true);
  for (let i = 0; i < 4; i++) mesh += path([project(i/4,0),project((i+1)/4,1)], 'model-mesh')
    + path([project((i+1)/4,0),project((i+1)/4,1)], 'model-mesh');
  const side = (t: number): Point => [76 + 263 * t, 151 + 36 * t * t * (3 - t) / 2 + 7 * t];
  const sections = [.35,.65,.9].map(t => {
    const p = side(t), rotation = Math.atan(36 * (3 * t - 1.5 * t * t) / 263);
    return path([[p[0]+13*Math.sin(rotation),p[1]-13*Math.cos(rotation)],
      [p[0]-13*Math.sin(rotation),p[1]+13*Math.cos(rotation)]]);
  }).join('');
  return scene('Schematic shell response: in-plane deformation is joined by out-of-plane bending and transverse shear. MITC3+ uses vertex rotations and an assumed shear field to reduce artificial shear stiffness in thin-sheet bending.',
    mesh + arrow([89,80],[43,80]) + arrow([319,80],[369,80]) + text(211,30,'In plane')
    + text(54,130,'Side view') + clamp(76,138,169) + path([[76,151],[339,151]], 'model-rest')
    + path(Array.from({ length: 25 }, (_, i) => side(i/24))) + sections
    + arrow([339,139],side(1)) + text(362,158,'F','model-force-text')
    + text(214,221,'Bending + shear + rotation'));
}

function staticCondensation() {
  const panel = (left: number, reduced: boolean) => {
    const boundary: Point[] = [[left,64],[left+115,64],[left+115,155],[left,155]];
    const center: Point = [left+57.5,109.5];
    return clamp(left,64,155) + path(boundary, 'model-surface', true)
      + (reduced ? '' : boundary.map(p => path([p,center], 'model-mesh')).join('') + circle(center,6,'model-support'))
      + boundary.map(p => circle(p,5)).join('')
      + arrow([left+115,39],[left+115,64]) + arrow([left+115,155],[left+115,177],'model-motion');
  };
  return scene('Schematic reduction: solve unloaded internal coordinates in equilibrium, then retain only the boundary coordinates in the global system. The condensed stiffness preserves this discrete linear static boundary response, while internal modes are not retained.',
    panel(38,false) + panel(252,true) + arrow([184,110],[222,110],'model-member')
    + text(96,26,'Full sheet') + text(309,26,'Boundary solve')
    + text(96,188,'Internal qᵢ') + neutral([[96,172],[96,116]])
    + text(309,188,'Retained qᵦ')
    + text(210,220,'Same static boundary response'));
}

function modalAnalysis() {
  const mode = (baseline: number, order: number) => {
    const points = Array.from({ length: 49 }, (_, i): Point => [65 + 290 * i / 48, baseline - 26 * Math.sin(order*Math.PI*i/48)]);
    return path([[65,baseline],[355,baseline]], 'model-rest') + path(points)
      + [65,355].map(x => path([[x,baseline],[x-8,baseline+14],[x+8,baseline+14]], 'model-support', true)).join('');
  };
  return scene('Schematic bending modes at equal display amplitude: the higher mode has more changes of sign along this idealized member. Frequencies follow stiffness and mass in Kφ = ω²Mφ; the drawn amplitude is arbitrary.',
    text(210,28,'Lower frequency') + mode(77,1)
    + text(210,125,'Higher frequency') + mode(161,2)
    + text(210,220,'Equal display amplitude'));
}

function reducedDynamics() {
  const mounts: Point[] = [[94,69],[255,69],[159,102],[320,102]];
  const hubs: Point[] = [[94,151],[255,151],[159,187],[320,187]];
  let drawing = mounts.map((point,i) => spring(point,[hubs[i][0],hubs[i][1]-19])).join('')
    + path([mounts[0],mounts[1],mounts[3],mounts[2]], 'model-surface', true)
    + mounts.map(point => circle(point,4)).join('');
  hubs.forEach((point,i) => {
    drawing += circle(point,16,'model-wheel') + circle(point,3)
      + arrow([point[0]-27,point[1]+12],[point[0]-27,point[1]-19],'model-motion')
      + '<path class="model-motion" d="M' + (point[0]+19) + ',' + (point[1]-20)
      + ' A28,28 0 0 1 ' + (point[0]+25) + ',' + (point[1]+12) + '"/>'
      + arrow([point[0]+27,point[1]+5],[point[0]+25,point[1]+12],'model-motion')
      + text(point[0]-42,point[1]+4,'z' + ['₁','₂','₃','₄'][i],'model-motion-text');
  });
  return scene('Schematic reduced vehicle: body motion couples through suspension forces to four wheel-hop coordinates and four wheel-spin coordinates. Selected coordinates make repeated force-balance comparisons practical; this development reference is separate from the native BeamNG graph.',
    drawing + arrow([208,71],[208,38],'model-motion')
    + text(208,26,'Body motion','model-motion-text') + text(365,202,'ωᵢ','model-motion-text'));
}

function virtualWork() {
  const pivot: Point = [64,163], hub: Point = [329,118], attachment: Point = [210,138.2];
  return scene('Schematic ideal arm with enlarged virtual motion: upward wheel travel dw shortens the spring by ds, while the spring and wheel forces do opposite virtual work. For the two applied loads shown in frictionless incremental balance, their magnitudes satisfy Fs ds = Fw dw; no measured motion ratio is plotted.',
    clamp(64,145,181) + path([pivot,[333,163]], 'model-rest') + circle([333,163],24,'model-rest')
    + path([pivot,hub]) + circle(pivot,6) + circle(hub,24,'model-wheel') + circle(hub,4)
    + path([[192,35],[228,35],[228,45],[192,45]], 'model-support', true)
    + spring([210,45],attachment) + circle(attachment,5)
    + arrow([210,88],attachment) + text(235,96,'Fs','model-force-text')
    + arrow([329,201],hub) + text(351,185,'Fw','model-force-text')
    + gauge([178,163],[178,138.2]) + text(163,154,'ds','model-motion-text')
    + gauge([381,163],[381,118]) + text(395,146,'dw','model-motion-text')
    + text(210,224,'Fs ds = Fw dw'));
}

function kineticEnergy() {
  return scene('Schematic planar rigid arm: its centre of mass translates while the body rotates about the fixed pivot. Translational energy and rotational energy about the COM together give the inertia referred to wheel travel; the arrows show kinematics.',
    clamp(63,117,158) + path([[63,138],[347,138]]) + circle([63,138],6)
    + circle([205,138],12,'model-mass') + circle([205,138],3) + circle([347,138],5)
    + arrow([205,126],[205,64],'model-motion') + text(205,48,'vCOM','model-motion-text')
    + '<path class="model-motion" d="M118,138 A55,55 0 0 0 108,106"/>'
    + arrow([112,112],[108,106],'model-motion') + text(105,90,'ω','model-motion-text')
    + arrow([347,130],[347,46],'model-motion') + text(368,55,'q̇','model-motion-text')
    + text(205,170,'COM') + text(210,215,'T = ½m v² + ½ICOM ω²'));
}

function tireSaturation() {
  const origin: Point = [190,125], corner: Point = [252,125], resultant: Point = [252,75];
  return scene('Schematic combined-slip budget: longitudinal and lateral force components form one resultant bounded by μN. Sharing the radius means increasing one component leaves less capacity for the other; the circle is a limit, not a measured tire curve.',
    circle(origin,80,'model-member') + neutral([[67,125],[352,125]]) + neutral([[190,208],[190,22]])
    + path([[190,75],resultant], 'model-rest')
    + arrow(origin,corner) + arrow(corner,resultant) + arrow(origin,resultant)
    + text(365,131,'Fx') + text(177,26,'Fy') + text(262,65,'F','model-force-text')
    + text(292,60,'μN') + neutral([[280,66],[255,79]])
    + text(210,225,'Fx² + Fy² ≤ (μN)²'));
}

function tireTable() {
  // Illustrative coordinates explain piecewise interpolation; they are explicitly not tire evidence.
  const samples: Point[] = [[61,175],[101,133],[151,98],[216,81],[284,87],[340,96]];
  return scene('Schematic samples, not measured tire data: force divided by normal load is tabulated against slip magnitude. Straight segments show the implemented linear interpolation between adjacent pure-slip samples; this sketch does not establish a combined-slip law.',
    neutral([[61,29],[61,175],[378,175]]) + path(samples)
    + samples.map(point => circle(point,4.5)).join('')
    + text(143,26,'Force / load') + text(235,214,'Slip magnitude')
    + text(284,51,'Schematic samples')
    + text(251,145,'Linear interpolation') + neutral([[228,130],[184,90]]));
}

function parallelAxis() {
  const axis = (point: Point) => circle(point,10,'model-member') + circle(point,2.5);
  return scene('Schematic scalar parallel-axis shift: the reference axis and the axis through the component COM point out of the page, separated by perpendicular distance d. The same body has Iref = ICOM + m d² about the reference axis; the implementation uses the full tensor form.',
    path([[181,73],[329,73],[329,149],[181,149]], 'model-surface', true)
    + path([[95,112],[255,112]], 'model-rest') + axis([95,112]) + axis([255,112])
    + text(210,24,'Parallel axes out of page') + text(255,57,'Same body · mass m')
    + text(95,150,'Reference axis') + text(255,175,'COM axis')
    + gauge([95,192],[255,192]) + text(175,184,'d','model-motion-text')
    + text(210,224,'Iref = ICOM + m d²'));
}

/** Small, explicitly schematic method diagrams; no recorded or computed vehicle results. */
export function modelCatalogScene(id: string): CatalogScene {
  switch (id) {
    case 'alpha-wrap': return alphaWrap();
    case 'timoshenko': return timoshenko();
    case 'cst-membrane': return cstMembrane();
    case 'mitc3plus': return mitc3plus();
    case 'static-condensation': return staticCondensation();
    case 'modal-analysis': return modalAnalysis();
    case 'reduced-dynamics': return reducedDynamics();
    case 'virtual-work': return virtualWork();
    case 'kinetic-energy': return kineticEnergy();
    case 'tire-saturation': return tireSaturation();
    case 'tire-table': return tireTable();
    case 'parallel-axis': return parallelAxis();
    default: throw new RangeError('Unknown model catalog method: ' + id);
  }
}
