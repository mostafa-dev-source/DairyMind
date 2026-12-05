
import { useEffect, useRef, useState } from 'react';
import { Box, CircleAlert, Expand, Pause, Play, Thermometer } from 'lucide-react';
import * as T from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import type { Snapshot, Zone } from './types';

const areas = [
  { key: 'receiving', x: -6.2, z: 2.6, n: 1 },
  { key: 'tanks', x: -6.2, z: -2.6, n: 2 },
  { key: 'process', x: 0, z: -2.6, n: 3 },
  { key: 'pack', x: 0, z: 2.6, n: 4 },
  { key: 'cold', x: 6.2, z: -2.6, n: 5 },
  { key: 'dispatch', x: 6.2, z: 2.6, n: 6 }
];
const palette: Record<string, string> = { cold: '#589bf6', normal: '#55d4a6', warning: '#f4cf70', elevated: '#ff9865', critical: '#ff5f6d', unavailable: '#76879a' };
const modes = { normal: 'Normal', thermal: 'Thermal', health: 'Equipment health', cooling: 'Cooling activity', spoilage: 'Spoilage risk', prediction: 'Predicted temperature' };
type Mode = keyof typeof modes;
type View = { mode: Mode; zones: Zone[]; selected: string; risk: Record<string, number>; running: boolean };

function thermalColor(zone: Zone) {
  const value = zone.temperature;
  if (value === null) return palette.unavailable;
  if (value > zone.limit + 2) return palette.critical;
  if (value > zone.limit) return palette.elevated;
  if (value > (zone.limit + zone.target) / 2) return palette.warning;
  return value < zone.target - .5 ? palette.cold : palette.normal;
}

function areaColor(zone: Zone, view: View) {
  if (view.mode === 'health') return zone.efficiency < .55 ? palette.critical : zone.efficiency < .8 ? palette.warning : palette.normal;
  if (view.mode === 'cooling') return new T.Color('#263750').lerp(new T.Color('#68c8ff'), zone.duty).getStyle();
  if (view.mode === 'spoilage') return zone.key === 'cold' || zone.key === 'tanks' ?
    new T.Color('#408f87').lerp(new T.Color('#ff576a'), view.risk[zone.key] ?? 0).getStyle() : '#405568';
  return view.mode === 'normal' ? '#b7d9de' : thermalColor(zone);
}

function Scene({view, select}: {view: View; select: (key: string) => void}) {
  const host = useRef<HTMLDivElement>(null);
  const latest = useRef({view, select});
  latest.current = {view, select};
  const [fallback, setFallback] = useState(false);
  useEffect(() => {
    const el = host.current!;
    let renderer: T.WebGLRenderer;
    try { renderer = new T.WebGLRenderer({ antialias: true, alpha: true }); }
    catch { setFallback(true); return; }
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.7));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = T.PCFSoftShadowMap;
    renderer.toneMapping = T.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.45;
    el.appendChild(renderer.domElement);
    const scene = new T.Scene();
    const camera = new T.OrthographicCamera(-14, 14, 9, -9, .1, 130);
    camera.position.set(23, 25, 30);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.set(0, .2, 0);
    controls.enableDamping = true;
    controls.minZoom = .65;
    controls.maxZoom = 3.3;
    controls.maxPolarAngle = Math.PI * .49;
    scene.add(new T.HemisphereLight('#c9deff', '#3a4e59', 2.55));
    const key = new T.DirectionalLight('#eff9ff', 3.2);
    key.position.set(-11, 24, 5); key.castShadow = true;
    Object.assign(key.shadow.camera, {left: -18, right: 18, top: 14, bottom: -14});
    key.shadow.mapSize.set(1536, 1536); key.shadow.normalBias = .035;
    scene.add(key);
    const metal = new T.MeshStandardMaterial({ color: '#a0bac7', metalness: .45, roughness: .32 });
    const dark = new T.MeshStandardMaterial({ color: '#263c51', roughness: .76 });
    const light = new T.MeshStandardMaterial({ color: '#c6d4db', metalness: .2, roughness: .67 });
    const glass = new T.MeshStandardMaterial({ color: '#51d5ba', emissive: '#166d61', metalness: .25, roughness: .28 });
    const accent = new T.MeshStandardMaterial({ color: '#e6b763', roughness: .8 });
    const anchors: { key: string; group: T.Group; pad: T.MeshStandardMaterial; led: T.MeshStandardMaterial; fill: T.Mesh[]; lamp: T.Mesh; fans: T.Mesh[] }[] = [];
    function mesh(geo: T.BufferGeometry, mat: T.Material, parent: T.Object3D, x: number, y: number, z: number) {
      const object = new T.Mesh(geo, mat);
      object.position.set(x, y, z);
      object.castShadow = true;
      object.receiveShadow = true;
      parent.add(object);
      return object;
    }
    function box(parent: T.Object3D, mat: T.Material, x: number, y: number, z: number, a: number, b: number, c: number) {
      return mesh(new T.BoxGeometry(a, b, c), mat, parent, x, y, z);
    }
    function cylinder(parent: T.Object3D, mat: T.Material, x: number, y: number, z: number, radius: number, height: number) {
      return mesh(new T.CylinderGeometry(radius, radius, height, 28), mat, parent, x, y, z);
    }
    const grid = new T.GridHelper(70, 53, '#293e51', '#213142');
    grid.position.y = -.4; scene.add(grid);
    box(scene, dark, 0, -.15, 0, 19.4, .52, 11.65);
    box(scene, light, 0, .14, 0, 19.2, .12, .09);
    for (const a of areas) {
      const group = new T.Group();
      group.position.set(a.x, 0, a.z); group.userData.area = a.key;
      scene.add(group);
      const pad = new T.MeshStandardMaterial({color: '#647e8c', emissive: '#294d59', emissiveIntensity: .18, roughness: .8});
      const led = new T.MeshStandardMaterial({color: '#55d4a6', emissive: '#55d4a6', emissiveIntensity: .7});
      box(group, pad, 0, .11, 0, 5.83, .24, 4.92);
      box(group, dark, 0, .43, -2.38, 5.83, .42, .145);
      box(group, dark, -2.85, .39, 0, .13, .29, 4.85);
      box(group, light, 2.7, .31, 0, .04, .05, 4.4);
      box(group, accent, 0, .29, 2.28, 5.4, .05, .07);
      const lamp = cylinder(group, led, 2.33, .62, 1.91, .14, .58);
      const item: typeof anchors[number] = {key: a.key, group, pad, led, lamp, fill: [], fans: []};
      if (a.key === 'tanks') {
        for (const x of [-1.2, 1.2]) {
          cylinder(group, metal, x, 1.39, -.1, .85, 1.92);
          mesh(new T.SphereGeometry(.85, 24, 14, 0, Math.PI * 2, 0, Math.PI / 2), light, group, x, 2.35, -.1).scale.y = .5;
          cylinder(group, dark, x, .39, -.1, .59, .38);
          cylinder(group, accent, x, 2.72, -.1, .19, .16);
          box(group, metal, x, 1.4, 1.08, .25, 1.6, .2);
          const meter = box(group, glass, x, 1.15, 1.2, .14, 1.2, .07);
          item.fill.push(meter);
        }
        const pipe = cylinder(group, light, 0, 2.56, -.8, .12, 3.4); pipe.rotation.z = Math.PI / 2;
      } else if (a.key === 'process') {
        for (const x of [-1.35, 1.15]) {
          cylinder(group, metal, x, 1.28, -.75, .64, 1.7);
          cylinder(group, dark, x, 2.2, -.75, .54, .15);
          cylinder(group, metal, x, .99, .07, .25, 1.62).rotation.x = Math.PI / 2;
        }
        box(group, light, -.08, .87, .65, 3.45, 1.27, .7);
        for (let i = 0; i < 9; i++) box(group, dark, -1.4 + i * .32, .92, 1.02, .049, .91, .09);
        box(group, dark, 2.03, 1.35, .95, .62, 1.37, .48);
        box(group, glass, 2.03, 1.6, 1.2, .42, .33, .04);
      } else if (a.key === 'cold') {
        box(group, light, 0, 1.28, -.3, 4.65, 2.08, 3.6);
        box(group, metal, 0, 2.34, -.3, 4.8, .14, 3.73);
        for (const x of [-.93, .93]) {
          box(group, dark, x, 1.17, 1.53, 1.42, 1.68, .09);
          box(group, metal, x + .43, 1.13, 1.61, .08, .41, .06);
          box(group, glass, x, 1.76, 1.6, .62, .15, .06);
        }
        for (const x of [-1.4, 0, 1.4]) {
          cylinder(group, dark, x, 2.45, -.58, .39, .09);
          item.fans.push(box(group, metal, x, 2.51, -.58, .57, .035, .047));
        }
      } else if (a.key === 'pack') {
        box(group, metal, 0, .76, .05, 4.7, .22, 1.15);
        for (let i = 0; i < 17; i++) {
          cylinder(group, dark, -2.17 + i * .265, .94, .05, .086, .95).rotation.x = Math.PI / 2;
          if (i % 3 === 0) box(group, i % 2 ? light : glass, -2.1 + i * .265, 1.13, .05, .21, .31, .25);
        }
        box(group, light, .45, 1.55, .05, 1.32, .85, 1.52);
        box(group, glass, .45, 1.67, .82, .65, .34, .065);
      } else if (a.key === 'receiving') {
        const tank = cylinder(group, metal, -.02, 1.18, -.34, .65, 2.6); tank.rotation.z = Math.PI / 2;
        box(group, dark, 0, .63, -.34, 4.31, .28, 1.58);
        box(group, light, 1.81, 1.13, -.34, .91, .86, 1.46);
        box(group, glass, 2.29, 1.35, -.34, .05, .34, 1.17);
        for (const x of [-1.39, 1.5]) for (const z of [-1.12, .43]) cylinder(group, dark, x, .57, z, .34, .24).rotation.x = Math.PI / 2;
        for (const x of [-1.98, -1.4, -.82]) cylinder(group, accent, x, .51, 1.45, .09, .5);
      } else {
        for (const x of [-1.85, -.65, .58]) {
          for (const z of [-1.2, .04]) {
            box(group, metal, x, .37, z, 1, .17, .99);
            box(group, x < -.8 ? accent : light, x, .7, z, .86, .53, .85);
            if (z < 0) box(group, light, x + .04, 1.16, z + .03, .72, .43, .73);
          }
        }
        box(group, dark, 1.86, .53, -.06, .88, .44, 1.24);
        box(group, accent, 1.86, 1.15, -.48, .53, 1.11, .23);
      }
      if (a.key !== 'cold') {
        box(group, dark, 2.14, .86, -1.85, .77, .76, .54);
        cylinder(group, dark, 2.14, 1.27, -1.85, .25, .075);
        item.fans.push(box(group, metal, 2.14, 1.33, -1.85, .39, .035, .055));
      }
      anchors.push(item);
    }
    const ray = new T.Raycaster();
    let down = [0, 0];
    function pointerDown(e: PointerEvent) { down = [e.clientX, e.clientY]; }
    function pointerUp(e: PointerEvent) {
      if (Math.hypot(down[0] - e.clientX, down[1] - e.clientY) > 5) return;
      const rect = el.getBoundingClientRect();
      ray.setFromCamera(new T.Vector2((e.clientX - rect.left) / rect.width * 2 - 1, 1 - (e.clientY - rect.top) / rect.height * 2), camera);
      const hit = ray.intersectObjects(anchors.map(a => a.group), true)[0];
      let object: T.Object3D | null = hit?.object ?? null;
      while (object && !object.userData.area) object = object.parent;
      if (object) latest.current.select(object.userData.area);
    }
    renderer.domElement.addEventListener('pointerdown', pointerDown);
    renderer.domElement.addEventListener('pointerup', pointerUp);
    let dirty = true;
    const resize = new ResizeObserver(() => {
      const {clientWidth: w, clientHeight: h} = el;
      if (!w || !h) return;
      const scale = Math.max(8.25, 11.6 * h/w);
      Object.assign(camera, {left: -scale*w/h, right: scale*w/h, top: scale, bottom: -scale});
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
      dirty = true;
    });
    resize.observe(el);
    let rendered: View | undefined;
    let previousTime = 0;
    const duties = new Map<string, number>();
    renderer.setAnimationLoop(() => {
      const current = latest.current.view;
      const time = performance.now();
      const dt = Math.min(.06, (time - previousTime) / 1000);
      previousTime = time;
      if (rendered !== current) {
        dirty = true;
        rendered = current;
        for (const item of anchors) {
          const zone = current.zones.find(z => z.key === item.key);
          if (!zone) continue;
          const color = new T.Color(areaColor(zone, current));
          item.pad.color.copy(color).multiplyScalar(current.mode === 'normal' ? .49 : .63);
          item.pad.emissive.copy(color); item.pad.emissiveIntensity = current.selected === item.key ? .28 : .105;
          const signal = new T.Color(zone.sensor ? thermalColor(zone) : '#ff6571');
          item.led.color.copy(signal); item.led.emissive.copy(signal);
          item.lamp.scale.y = current.selected === item.key ? 1.4 : 1;
          for (const meter of item.fill) {
            const fill = Math.max(.04, Math.min(1, zone.fill));
            meter.scale.y = fill;
            meter.position.y = .55 + .6 * fill;
          }
          duties.set(item.key, zone.duty);
        }
      }
      if (current.running) {
        for (const item of anchors) {
          for (const fan of item.fans) fan.rotation.y += dt * (duties.get(item.key) ?? 0) * 12;
        }
      }
      const moving = controls.update();
      if (dirty || moving || current.running) {
        renderer.render(scene, camera);
        dirty = false;
      }
    });
    return () => {
      renderer.setAnimationLoop(null);
      resize.disconnect(); controls.dispose();
      const materials = new Set<T.Material>();
      scene.traverse(node => {
        if (node instanceof T.Mesh || node instanceof T.LineSegments) {
          node.geometry.dispose();
          for (const material of Array.isArray(node.material) ? node.material : [node.material]) materials.add(material);
        }
      });
      materials.forEach(material => material.dispose());
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);
  return <div className="twin-viewport" ref={host} aria-label="Interactive virtual dairy factory">
    {fallback && <div className="floor-fallback">{areas.map(a => {
      const zone = view.zones.find(z => z.key === a.key)!;
      return <button key={a.key} className={zone.key === view.selected ? 'selected' : ''} style={{borderColor: areaColor(zone, view)}} onClick={() => select(a.key)}>
        <Box size={24}/><strong>{zone.name}</strong><span>{zone.temperature === null ? 'Sensor unavailable' : zone.temperature.toFixed(1) + '°C'}</span>
      </button>;
    })}<span>Interactive floor plan · WebGL unavailable</span></div>}
  </div>;
}

export default function Twin({data, compact = false, open}: {data: Snapshot; compact?: boolean; open?: () => void}) {
  const [mode, setMode] = useState<Mode>('thermal');
  const [selected, select] = useState('cold');
  const [offset, setOffset] = useState(0);
  const [playing, setPlaying] = useState(false);
  const past = offset < 0 ? data.timeline.find(frame => frame.hour === data.hour + offset) : undefined;
  const future = offset > 0 ? data.climate.projections.find(frame => frame.hour === data.hour + offset) : undefined;
  const zones = data.zones.map(zone => ({
    ...zone, ...(past && past.zones[zone.key] ? {temperature: past.zones[zone.key].temperature, duty: past.zones[zone.key].duty,
      health: past.zones[zone.key].health, efficiency: past.zones[zone.key].health, fill: past.zones[zone.key].tank_fill ?? zone.fill} : {}),
    ...(future ? {temperature: future.zones[zone.key]} : {})
  }));
  const detail = zones.find(zone => zone.key === selected)!;
  const risk = Object.fromEntries(zones.map(zone => [zone.key, Math.max(0, ...data.waste.batches.filter(b => b.zone === zone.key).map(b => b.risk))]));
  const view = {mode, zones, selected, risk, running: data.running && !past && !future};
  const min = -(data.timeline.length ? data.timeline.length - 1 : 0);
  const max = data.climate.projections.length;
  useEffect(() => {
    if (!playing) return;
    const timer = window.setInterval(() => setOffset(o => Math.min(0, o + 1)), 520);
    return () => window.clearInterval(timer);
  }, [playing]);
  useEffect(() => {if (offset >= 0) setPlaying(false);}, [offset]);
  const legend = mode === 'health' ? [['Operational', palette.normal], ['Reduced capacity', palette.warning], ['Degraded', palette.critical]]
    : mode === 'cooling' ? [['Low duty', '#263750'], ['High duty', '#68c8ff']]
    : mode === 'spoilage' ? [['Low product risk', '#408f87'], ['High product risk', '#ff576a'], ['Room zone', '#405568']]
    : Object.entries(palette).slice(0, 5);
  function switchMode(next: Mode) {
    setPlaying(false);
    setMode(next);
    setOffset(next === 'prediction' ? Math.min(6, max) : 0);
  }
  return <section className={'panel twin-panel' + (compact ? ' compact' : '')}>
    <div className="panel-head"><div className="panel-title"><div className="panel-icon"><Box size={17}/></div><div><h2>Factory digital twin</h2><p>{data.company.name} · Virtual plant</p></div></div>
      {compact ? <button className="icon-button" title="Open full digital twin" aria-label="Open full digital twin" onClick={open}><Expand size={17}/></button> :
        <label className="twin-mode"><span>View</span><select aria-label="Twin view mode" value={mode} onChange={e => switchMode(e.target.value as Mode)}>{Object.entries(modes).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>}
    </div>
    <div className="twin-body">
      <div className="twin-stage"><div className="twin-badge"><span className="status-dot"/>{future ? 'Forecast' : past ? 'Playback' : 'Simulated telemetry'}</div>
        <Scene view={view} select={select}/>
        <div className="twin-caption"><span><Thermometer size={14}/> {detail.name}</span><strong>{detail.temperature === null ? 'No reading' : detail.temperature.toFixed(1) + '°C'}</strong></div>
      </div>
      {!compact && <div className="zone-nav">{zones.map(zone => <button className={zone.key === selected ? 'active' : ''} key={zone.key} onClick={() => select(zone.key)}>
        <span style={{background: areaColor(zone, view)}}/><div><strong>{zone.name}</strong><small>{zone.equipment}</small></div><b>{zone.temperature === null ? '—' : zone.temperature.toFixed(1) + '°'}</b>
      </button>)}</div>}
    </div>
    <div className="twin-footer"><div className="legend">{legend.map(([label, color]) => <span key={label}><i style={{background: color}}/>{label[0].toUpperCase() + label.slice(1)}</span>)}</div>
      {!compact && <span className="muted">Drag to rotate · Scroll to zoom</span>}
    </div>
    {!compact && <>
      <div className="playback"><label htmlFor="timeline">Temperature playback</label>
        <button className="icon-button" aria-label={playing ? 'Pause temperature playback' : 'Play temperature history'} disabled={min === 0} onClick={() => {
          if (!playing && offset >= 0) setOffset(min);
          if (mode === 'prediction') setMode('thermal');
          setPlaying(!playing);
        }}>{playing ? <Pause size={15}/> : <Play size={15}/>}</button>
        <input id="timeline" type="range" min={min} max={max} value={Math.max(min, Math.min(max, offset))} onChange={e => {const n = Number(e.target.value); setPlaying(false); setOffset(n); if (n > 0) setMode('prediction'); else if (mode === 'prediction') setMode('thermal');}}/><button onClick={() => {setPlaying(false); setOffset(0); setMode('thermal');}}>{offset === 0 ? 'Current' : (offset > 0 ? '+' : '') + offset + 'h · Return to current'}</button></div>
      <div className="zone-facts"><span><b>{detail.kind}</b>{detail.equipment}</span><span><b>{detail.target.toFixed(1)}°C</b> operating target</span><span><b>{detail.limit.toFixed(1)}°C</b> risk limit</span><span><b>{Math.round(detail.efficiency * 100)}%</b> effective capacity</span><span><b>{Math.round(detail.duty * 100)}%</b> cooling duty</span>
        {detail.key === 'tanks' && <span><b>{Math.round(Math.min(1, detail.fill) * 100)}%</b> tank fill</span>}{!detail.sensor && <span className="danger"><CircleAlert size={15}/> Sensor unavailable</span>}
      </div>
    </>}
  </section>;
}
