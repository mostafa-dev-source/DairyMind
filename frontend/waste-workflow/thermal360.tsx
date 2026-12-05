
import { useEffect, useRef, useState } from 'react';
import { Box, CircleAlert, Thermometer } from 'lucide-react';
import * as T from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { Badge, Chart, Table, number } from '../ui';

type Asset = {asset_id: string; asset_type: string; temperature_limit_c: number | null; capacity_kg: number};
type Sample = {asset_id: string; timestamp: string; temperature_c: number; power_available: number; refrigeration_fault: number};
export type ThermalData = {day: string; first: string; last: string; excursions: number; assets: Asset[]; samples: Sample[];
  events: {asset_id: string; event_type: string; repair_cost_qar: number}[]};
const layout: Record<string, {x: number; z: number; label: string}> = {
  ROOM01: {x: -5, z: -2.8, label: 'Cold room 01'}, ROOM02: {x: 0, z: -2.8, label: 'Cold room 02'},
  TANK01: {x: 5, z: -2.8, label: 'Milk tank 01'}, PROD01: {x: -5, z: 2.5, label: 'Production room'},
  TRUCK01: {x: 0, z: 2.5, label: 'Truck 01'}, TRUCK02: {x: 5, z: 2.5, label: 'Truck 02'},
  OUTSIDE: {x: 8.5, z: -.6, label: 'Outside air'},
};

function color(asset: Asset, sample?: Sample) {
  if (!sample || asset.temperature_limit_c === null) return '#78a7d6';
  if (sample.temperature_c > asset.temperature_limit_c + 3) return '#ff6a79';
  if (sample.temperature_c > asset.temperature_limit_c) return '#f7ad68';
  return '#70d7b5';
}

function Plant({data, frame, selected, select}: {data: ThermalData; frame: Record<string, Sample>; selected: string; select: (key: string) => void}) {
  const host = useRef<HTMLDivElement>(null);
  const live = useRef({data, frame, selected, select});
  live.current = {data, frame, selected, select};
  const [fallback, setFallback] = useState(false);
  useEffect(() => {
    const container = host.current!;
    let renderer: T.WebGLRenderer;
    try {renderer = new T.WebGLRenderer({antialias: true, alpha: true});}
    catch {setFallback(true); return;}
    renderer.setPixelRatio(Math.min(1.6, devicePixelRatio));
    renderer.toneMapping = T.ACESFilmicToneMapping;
    container.appendChild(renderer.domElement);
    const scene = new T.Scene();
    const camera = new T.OrthographicCamera(-11, 11, 7, -7, .1, 125);
    camera.position.set(17, 19, 25);
    const orbit = new OrbitControls(camera, renderer.domElement);
    orbit.target.set(.65, .15, 0);
    orbit.enableDamping = true;
    orbit.maxPolarAngle = Math.PI * .48;
    orbit.minZoom = .6;
    orbit.maxZoom = 3.5;
    scene.add(new T.HemisphereLight('#d8ecff', '#263d55', 2.25));
    const sun = new T.DirectionalLight('#e3f0ff', 2.75);
    sun.position.set(-7, 13, 5);
    scene.add(sun);
    const grid = new T.GridHelper(60, 52, '#3a5065', '#263746');
    grid.position.y = -.29;
    scene.add(grid);
    const metal = new T.MeshStandardMaterial({color: '#bbced7', metalness: .32, roughness: .41});
    const dark = new T.MeshStandardMaterial({color: '#33485c', roughness: .8});
    const light = new T.MeshStandardMaterial({color: '#7794a7', roughness: .68});
    const glass = new T.MeshStandardMaterial({color: '#507992', roughness: .38});
    const accent = new T.MeshStandardMaterial({color: '#b3dccd', metalness: .15, roughness: .5});
    const units = new Map<string, {group: T.Group; floor: T.MeshStandardMaterial; signal: T.MeshStandardMaterial}>();
    function box(parent: T.Object3D, material: T.Material, x: number, y: number, z: number, w: number, h: number, d: number) {
      const mesh = new T.Mesh(new T.BoxGeometry(w, h, d), material);
      mesh.position.set(x, y, z); parent.add(mesh); return mesh;
    }
    function cylinder(parent: T.Object3D, material: T.Material, x: number, y: number, z: number, radius: number, height: number) {
      const mesh = new T.Mesh(new T.CylinderGeometry(radius, radius, height, 24), material);
      mesh.position.set(x, y, z); parent.add(mesh); return mesh;
    }
    box(scene, dark, 0, -.12, -.15, 15.4, .32, 10.45);
    box(scene, light, 0, .08, -.1, 14.6, .04, .06);
    for (const asset of live.current.data.assets) {
      const id = asset.asset_id;
      const anchor = layout[id];
      if (!anchor) continue;
      const group = new T.Group();
      group.position.set(anchor.x, 0, anchor.z);
      group.userData.asset = id;
      scene.add(group);
      const floor = new T.MeshStandardMaterial({color: '#274453', emissive: '#193a40', emissiveIntensity: .18, roughness: .8});
      const signal = new T.MeshStandardMaterial({color: '#6ed5ab', emissive: '#6ed5ab', emissiveIntensity: .65});
      units.set(id, {group, floor, signal});
      const outside = asset.asset_type === 'ambient';
      box(group, floor, 0, .13, 0, outside ? 1.4 : 4.52, .26, outside ? 2.5 : 4.25);
      cylinder(group, signal, outside ? 0 : 1.83, .41, outside ? 0 : 1.66, .105, .32);
      if (asset.asset_type === 'truck') {
        box(group, dark, 0, .46, 0, 3.55, .33, 1.25);
        box(group, metal, -.36, 1.11, 0, 2.53, 1.27, 1.23);
        box(group, light, 1.29, .91, 0, .73, .94, 1.23);
        box(group, glass, 1.67, 1.08, 0, .04, .44, .98);
        for (const x of [-1.19, 1.12]) for (const z of [-.67, .67]) {
          cylinder(group, dark, x, .45, z, .29, .17).rotation.x = Math.PI / 2;
        }
        for (const z of [-.615, .615]) box(group, signal, -.45, .78, z, 2.35, .045, .036);
      } else if (asset.asset_type === 'tank') {
        for (const x of [-.94, .92]) {
          cylinder(group, dark, x, .36, 0, .70, .30);
          cylinder(group, metal, x, 1.25, 0, .72, 1.64);
          cylinder(group, light, x, 2.07, 0, .72, .12);
          cylinder(group, metal, x, 2.18, 0, .24, .12);
          box(group, signal, x, 1.26, .73, .10, .84, .06);
        }
        cylinder(group, accent, 0, 2.06, -.35, .063, 2.9).rotation.z = Math.PI / 2;
      } else if (asset.asset_type === 'cold_room') {
        box(group, metal, 0, 1.08, -1.81, 4.25, 1.63, .16);
        box(group, metal, -2.02, .93, -.22, .13, 1.35, 3.20);
        for (const x of [-1.25, -.05, 1.13]) {
          box(group, light, x, .65, -.64, .80, .72, .64);
          box(group, accent, x, 1.15, -.64, .76, .31, .6);
        }
        box(group, dark, 1.34, 1.57, -1.66, 1.16, .41, .27);
        box(group, signal, 1.34, 1.57, -1.51, .73, .055, .035);
      } else if (asset.asset_type === 'production_room') {
        for (const x of [-.95, .94]) {
          cylinder(group, metal, x, .92, -.65, .55, 1.26);
          cylinder(group, light, x, 1.56, -.64, .53, .16);
        }
        box(group, dark, 0, .52, .65, 3.55, .28, .75);
        for (let i = 0; i < 9; i++) box(group, metal, -1.55 + .39 * i, .67, .65, .08, .11, .65);
      } else {
        cylinder(group, metal, 0, .79, 0, .06, 1.16);
        box(group, accent, 0, 1.39, 0, .57, .15, .39);
        box(group, signal, 0, 1.51, 0, .23, .11, .21);
      }
    }
    const ray = new T.Raycaster();
    let pressed: [number, number] = [0, 0];
    function down(event: PointerEvent) {pressed = [event.clientX, event.clientY];}
    function up(event: PointerEvent) {
      if (Math.hypot(pressed[0] - event.clientX, pressed[1] - event.clientY) > 5) return;
      const rect = container.getBoundingClientRect();
      ray.setFromCamera(new T.Vector2(2 * (event.clientX - rect.left) / rect.width - 1, 1 - 2 * (event.clientY - rect.top) / rect.height), camera);
      let match: T.Object3D | null = ray.intersectObjects([...units.values()].map(unit => unit.group), true)[0]?.object ?? null;
      while (match && !match.userData.asset) match = match.parent;
      if (match) live.current.select(match.userData.asset);
    }
    renderer.domElement.addEventListener('pointerdown', down);
    renderer.domElement.addEventListener('pointerup', up);
    let dirty = true;
    const resize = new ResizeObserver(() => {
      const width = container.clientWidth, height = container.clientHeight;
      if (!width || !height) return;
      const aspect = width / height, vertical = Math.max(6.25, 10.2 / aspect);
      Object.assign(camera, {left: -vertical * aspect, right: vertical * aspect, top: vertical, bottom: -vertical});
      camera.updateProjectionMatrix();
      renderer.setSize(width, height);
      dirty = true;
    });
    resize.observe(container);
    let previous: typeof live.current | null = null;
    renderer.setAnimationLoop(() => {
      const next = live.current;
      if (next !== previous) {
        previous = next;
        for (const asset of next.data.assets) {
          const unit = units.get(asset.asset_id);
          if (!unit) continue;
          const shade = new T.Color(color(asset, next.frame[asset.asset_id]));
          unit.signal.color.copy(shade); unit.signal.emissive.copy(shade);
          unit.floor.color.copy(shade).multiplyScalar(.38);
          unit.floor.emissive.copy(shade).multiplyScalar(asset.asset_id === next.selected ? .47 : .19);
        }
        dirty = true;
      }
      const moved = orbit.update();
      if (dirty || moved) {renderer.render(scene, camera); dirty = false;}
    });
    return () => {
      renderer.setAnimationLoop(null);
      resize.disconnect(); orbit.dispose();
      const materials = new Set<T.Material>();
      scene.traverse(node => {
        if (node instanceof T.Mesh || node instanceof T.LineSegments) {
          node.geometry.dispose();
          const attached = Array.isArray(node.material) ? node.material : [node.material];
          attached.forEach(material => materials.add(material));
        }
      });
      materials.forEach(material => material.dispose());
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);
  return <div className="wf-thermal-viewport" ref={host} aria-label="Dataset 360 3D factory thermal replay">
    {fallback && <div className="wf-thermal-fallback"><Box size={24}/><p>WebGL is unavailable. The sensor records and timeline are available below.</p></div>}
  </div>;
}

export default function Thermal360({initial}: {initial: ThermalData}) {
  const [data, setData] = useState(initial);
  const [selected, select] = useState('ROOM02');
  const [input, setInput] = useState(initial.day);
  const [step, changeStep] = useState(() => {
    const assets = Object.fromEntries(initial.assets.map(asset => [asset.asset_id, asset.temperature_limit_c]));
    const hottest = initial.samples.filter(sample => assets[sample.asset_id] != null)
      .reduce((best, item) => (item.temperature_c - assets[item.asset_id]!) > (best.temperature_c - assets[best.asset_id]!) ? item : best);
    return Number(hottest.timestamp.slice(11, 13)) / 3;
  });
  const [failure, setFailure] = useState('');
  const [loading, setLoading] = useState(false);
  const slots = [...new Set(data.samples.map(sample => sample.timestamp))].sort();
  const frame = Object.fromEntries(data.samples.filter(sample => sample.timestamp === slots[step]).map(sample => [sample.asset_id, sample]));
  const current = frame[selected];
  const asset = data.assets.find(row => row.asset_id === selected)!;
  const daily = data.samples.filter(sample => sample.asset_id === selected).sort((a, b) => a.timestamp.localeCompare(b.timestamp));
  async function load() {
    if (loading || !input || input === data.day) return;
    setLoading(true); setFailure('');
    try {
      const response = await fetch('/api/waste-workflow/industrial360/temperatures?day=' + encodeURIComponent(input));
      const record = await response.json();
      if (!response.ok) throw new Error(record.detail || 'The recorded samples could not be retrieved.');
      setData(record); changeStep(0);
    } catch (error) {setFailure((error as Error).message);}
    finally {setLoading(false);}
  }
  return <>
    <div className="wf-fields"><label>Historical sensor day<input aria-label="Historical sensor day" type="date" value={input} min={data.first} max={data.last} onChange={event => setInput(event.target.value)}/></label>
      <button onClick={() => void load()} disabled={loading || input === data.day}>Load recorded day</button>
      <Badge tone="blue">Synthetic archive · Three-hour samples</Badge></div>
    {failure && <p role="alert" className="error-strip">{failure}</p>}
    <div className="wf-thermal-stage">
      <Plant data={data} frame={frame} selected={selected} select={select}/>
      <div className="wf-thermal-readout"><Thermometer size={16}/> {layout[selected]?.label} <strong>{current ? number(current.temperature_c, 2) + '°C' : 'Unavailable'}</strong></div>
    </div>
    <div className="wf-thermal-slider"><label>Sample time
      <input aria-label="Sample time" type="range" min={0} max={slots.length - 1} value={step} onChange={event => changeStep(Number(event.target.value))}/>
    </label><time>{data.day} · {slots[step]?.slice(11, 16)}</time></div>
    <div className="wf-thermal-assets">{data.assets.map(item => <button key={item.asset_id} type="button" onClick={() => select(item.asset_id)} aria-pressed={item.asset_id === selected}>
      <i style={{background: color(item, frame[item.asset_id])}}/><span>{layout[item.asset_id]?.label ?? item.asset_id}</span>
      <b>{frame[item.asset_id] ? number(frame[item.asset_id].temperature_c, 1) + '°C' : '—'}</b>
    </button>)}</div>
    <p className="help">{data.excursions} readings exceed an asset limit on this day. Blue denotes an asset without a supplied limit. Orange and red show readings above a supplied limit. Drag the schematic to orbit.</p>
    <div className="inline">
      <Badge>{asset.temperature_limit_c === null ? 'No supplied threshold' : 'Dataset limit ' + asset.temperature_limit_c + '°C'}</Badge>
      {current?.power_available === 0 && <Badge tone="red"><CircleAlert size={13}/> Power interrupted</Badge>}
      {current?.refrigeration_fault === 1 && <Badge tone="red">Recorded refrigeration fault</Badge>}
    </div>
    <Chart title={layout[selected]?.label + ' sampled temperatures'} unit="°" labels={daily.map(sample => sample.timestamp.slice(11, 16))}
      traces={[{name: layout[selected]?.label ?? selected, color: '#7cc9f3', values: daily.map(sample => sample.temperature_c)}]}
      threshold={asset.temperature_limit_c ?? undefined}/>
    {data.events.length ? <Table columns={['Asset or site', 'Recorded event', 'Reported repair cost']} rows={data.events.map(event => [
      event.asset_id, event.event_type.replaceAll('_', ' '), 'QAR ' + number(event.repair_cost_qar, 2),
    ])}/> : <p className="help">No equipment events are recorded for this day.</p>}
    <p className="help">Geometry is schematic. Samples and thresholds come from the archive. Duration above threshold cannot be determined from these snapshots.</p>
  </>;
}
