import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

// Sundsvall Future — Rainy Stenstan 90s Cel-Shaded Prototype (Three.js / WebGL)
// Exposes deterministic window.__renderFrame(t) and nanolize-compatible window.initFilm(W, H).

const DURATION = 8.0;
const INK_HEX = 0x131922;
const SKY_TOP = 0x18232d;
const SKY_HORIZON = 0x3b4d5a;

// Deterministic PRNG for procedural textures and rain/skyline layout
function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// 4-band crisp cel/toon gradient ramp
function makeToonRamp(bands = [56, 128, 198, 255]) {
  const data = new Uint8Array(bands.length * 4);
  for (let i = 0; i < bands.length; i++) {
    const v = bands[i];
    data[i * 4 + 0] = v;
    data[i * 4 + 1] = v;
    data[i * 4 + 2] = v;
    data[i * 4 + 3] = 255;
  }
  const tex = new THREE.DataTexture(data, bands.length, 1, THREE.RGBAFormat);
  tex.minFilter = THREE.NearestFilter;
  tex.magFilter = THREE.NearestFilter;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  return tex;
}

// Canvas texture helpers for 90s painted cel surfaces
function makeCanvasTex(w, h, drawFn, repeatX = 1, repeatY = 1) {
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  drawFn(ctx, w, h);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(repeatX, repeatY);
  tex.needsUpdate = true;
  return tex;
}

function makeBrickTex(base, mortar, trim = null, repeatX = 2, repeatY = 3) {
  return makeCanvasTex(256, 256, (ctx, w, h) => {
    ctx.fillStyle = mortar;
    ctx.fillRect(0, 0, w, h);
    const rng = mulberry32(base.length * 131 + 17);
    const rows = 12, cols = 6;
    const rh = h / rows, cw = w / cols;
    for (let r = 0; r < rows; r++) {
      const off = (r % 2) * (cw * 0.5);
      for (let c = -1; c <= cols; c++) {
        const shade = (rng() - 0.5) * 20;
        ctx.fillStyle = adjustHex(base, shade);
        ctx.fillRect(c * cw + off + 2, r * rh + 2, cw - 4, rh - 4);
      }
    }
    if (trim) {
      ctx.fillStyle = trim;
      ctx.fillRect(0, 0, w, 10);
      ctx.fillRect(0, h - 10, w, 10);
    }
  }, repeatX, repeatY);
}

function makePlasterTex(base, stripe, repeatX = 1, repeatY = 2) {
  return makeCanvasTex(256, 256, (ctx, w, h) => {
    ctx.fillStyle = base;
    ctx.fillRect(0, 0, w, h);
    const rng = mulberry32(base.charCodeAt(1) * 97 + 41);
    for (let i = 0; i < 60; i++) {
      ctx.fillStyle = i % 2 ? 'rgba(20,25,35,0.06)' : 'rgba(255,245,220,0.05)';
      ctx.fillRect(rng() * w, rng() * h, 18 + rng() * 44, 6 + rng() * 14);
    }
    ctx.fillStyle = stripe;
    ctx.fillRect(0, h * 0.48, w, 8);
    ctx.fillRect(0, h - 14, w, 14);
  }, repeatX, repeatY);
}

function makeAwningTex(colA, colB) {
  return makeCanvasTex(128, 64, (ctx, w, h) => {
    const stripes = 8;
    const sw = w / stripes;
    for (let i = 0; i < stripes; i++) {
      ctx.fillStyle = i % 2 === 0 ? colA : colB;
      ctx.fillRect(i * sw, 0, sw, h);
    }
    ctx.fillStyle = '#141922';
    ctx.fillRect(0, h - 5, w, 5);
  });
}

function makeSignTex(text, bg, fg, accent) {
  return makeCanvasTex(512, 160, (ctx, w, h) => {
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = accent;
    ctx.lineWidth = 10;
    ctx.strokeRect(8, 8, w - 16, h - 16);
    ctx.fillStyle = fg;
    ctx.font = 'bold 76px monospace';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, w / 2, h / 2 + 4);
  });
}

function makeCobbleTex() {
  return makeCanvasTex(512, 512, (ctx, w, h) => {
    ctx.fillStyle = '#141a22';
    ctx.fillRect(0, 0, w, h);
    const rng = mulberry32(2089);
    const rows = 20, cols = 10;
    const rh = h / rows, cw = w / cols;
    for (let r = 0; r < rows; r++) {
      const off = (r % 2) * (cw * 0.5);
      for (let c = -1; c <= cols; c++) {
        const v = 34 + Math.floor(rng() * 28);
        ctx.fillStyle = `rgb(${v}, ${v + 8}, ${v + 18})`;
        ctx.fillRect(c * cw + off + 2, r * rh + 2, cw - 4, rh - 4);
        if (rng() > 0.72) {
          ctx.fillStyle = `rgba(110, 145, 175, ${0.12 + rng() * 0.12})`;
          ctx.fillRect(c * cw + off + 4, r * rh + 3, cw - 8, 5);
        }
      }
    }
  }, 5, 18);
}

function makeBladeSignTex(chars, bg, fg, accent) {
  return makeCanvasTex(128, 384, (ctx, w, h) => {
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = accent;
    ctx.lineWidth = 8;
    ctx.strokeRect(8, 8, w - 16, h - 16);
    ctx.fillStyle = fg;
    ctx.font = 'bold 54px monospace';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    const step = (h - 56) / chars.length;
    for (let i = 0; i < chars.length; i++) {
      ctx.fillText(chars[i], w / 2, 28 + step * (i + 0.5));
    }
  });
}

function makeGlowTex(innerRgba, outerRgba) {
  return makeCanvasTex(128, 128, (ctx, w, h) => {
    const g = ctx.createRadialGradient(w / 2, h / 2, 2, w / 2, h / 2, w / 2);
    g.addColorStop(0, innerRgba);
    g.addColorStop(0.32, outerRgba);
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
  });
}

function makeCatCardTex() {
  return makeCanvasTex(256, 256, (ctx, w, h) => {
    ctx.clearRect(0, 0, w, h);
    // Soft ground contact shadow
    ctx.fillStyle = 'rgba(12, 18, 26, 0.48)';
    ctx.beginPath();
    ctx.ellipse(132, 224, 62, 10, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.strokeStyle = '#141922';
    ctx.lineWidth = 4;
    ctx.fillStyle = '#e8e4d8';

    // Sleek organic walking cat silhouette (inspired by 01_sundsvall_stenstan_LOCKED.jpg)
    ctx.beginPath();
    ctx.moveTo(76, 152);
    // Tail sweeping gracefully back and up
    ctx.bezierCurveTo(44, 154, 24, 134, 32, 108);
    ctx.bezierCurveTo(36, 98, 48, 100, 46, 112);
    ctx.bezierCurveTo(42, 128, 56, 140, 78, 138);
    // Back arch & neck
    ctx.bezierCurveTo(106, 122, 146, 116, 174, 118);
    // Back of head & left ear
    ctx.lineTo(182, 92);
    ctx.lineTo(194, 106);
    // Right ear & forehead
    ctx.lineTo(206, 90);
    ctx.lineTo(212, 108);
    // Muzzle & chin
    ctx.bezierCurveTo(222, 114, 222, 126, 210, 132);
    ctx.bezierCurveTo(202, 138, 194, 142, 188, 152);
    // Front far leg (stepping)
    ctx.lineTo(196, 188);
    ctx.lineTo(206, 216);
    ctx.lineTo(194, 220);
    ctx.lineTo(180, 186);
    ctx.lineTo(174, 166);
    // Front near leg
    ctx.lineTo(166, 218);
    ctx.lineTo(154, 218);
    ctx.lineTo(154, 172);
    // Belly
    ctx.bezierCurveTo(136, 176, 114, 176, 102, 170);
    // Rear near leg
    ctx.lineTo(96, 218);
    ctx.lineTo(84, 218);
    ctx.lineTo(84, 176);
    // Rear far leg
    ctx.lineTo(70, 214);
    ctx.lineTo(58, 212);
    ctx.lineTo(70, 172);
    ctx.closePath();
    ctx.fill();

    // Cool cel-shadow under belly & legs
    ctx.save();
    ctx.clip();
    ctx.fillStyle = 'rgba(122, 148, 172, 0.36)';
    ctx.fillRect(40, 158, 190, 70);
    ctx.restore();

    ctx.stroke();

    // Eye & nose detail
    ctx.fillStyle = '#141922';
    ctx.beginPath();
    ctx.ellipse(208, 116, 2.8, 3.2, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#cf8c8c';
    ctx.beginPath();
    ctx.arc(217, 121, 2.2, 0, Math.PI * 2);
    ctx.fill();
  });
}

function makeUmbrellaPersonTex(coatColor = '#283645', umbrellaColor = '#3c4c5c') {
  return makeCanvasTex(192, 320, (ctx, w, h) => {
    ctx.clearRect(0, 0, w, h);
    ctx.strokeStyle = '#11161f';
    ctx.lineWidth = 4;
    // Legs
    ctx.fillStyle = '#19222c';
    ctx.fillRect(78, 224, 14, 72);
    ctx.fillRect(102, 224, 14, 72);
    // Trench coat silhouette
    ctx.fillStyle = coatColor;
    ctx.beginPath();
    ctx.moveTo(68, 232);
    ctx.lineTo(78, 134);
    ctx.lineTo(116, 134);
    ctx.lineTo(126, 232);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    // Head
    ctx.fillStyle = '#202a36';
    ctx.beginPath();
    ctx.arc(96, 118, 15, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    // Umbrella pole + canopy
    ctx.beginPath();
    ctx.moveTo(96, 108);
    ctx.lineTo(96, 62);
    ctx.stroke();
    ctx.fillStyle = umbrellaColor;
    ctx.beginPath();
    ctx.arc(96, 98, 62, Math.PI, 0, false);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    // Cyan rim highlight on umbrella
    ctx.strokeStyle = 'rgba(130, 225, 240, 0.45)';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.arc(96, 98, 59, Math.PI * 1.15, Math.PI * 1.85, false);
    ctx.stroke();
  });
}

function makeSteamPuffTex() {
  return makeCanvasTex(128, 128, (ctx, w, h) => {
    const g = ctx.createRadialGradient(w / 2, h / 2, 6, w / 2, h / 2, w / 2);
    g.addColorStop(0, 'rgba(220, 234, 242, 0.72)');
    g.addColorStop(0.55, 'rgba(175, 200, 218, 0.32)');
    g.addColorStop(1, 'rgba(140, 170, 195, 0)');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
  });
}

function adjustHex(hex, delta) {
  const n = parseInt(hex.slice(1), 16);
  const r = Math.min(255, Math.max(0, ((n >> 16) & 255) + delta));
  const g = Math.min(255, Math.max(0, ((n >> 8) & 255) + delta));
  const b = Math.min(255, Math.max(0, (n & 255) + delta));
  return `rgb(${r},${g},${b})`;
}

// Camera presets
const PRESETS = {
  locked: {
    pos: new THREE.Vector3(-0.6, 2.7, 22.5),
    target: new THREE.Vector3(0.4, 5.2, -18),
  },
  monorail: {
    pos: new THREE.Vector3(-3.2, 4.4, 21.0),
    target: new THREE.Vector3(2.0, 16.5, -34),
  },
  cat: {
    pos: new THREE.Vector3(-1.3, 1.35, 19.8),
    target: new THREE.Vector3(-2.6, 1.15, 11.5),
  },
  dolly: null,
  orbit: null,
};

function getDollyPose(t) {
  const u = (t % DURATION) / DURATION;
  // Smooth ease-in-out forward dolly along Stenstan corridor with subtle upward reveal
  const e = 0.5 - 0.5 * Math.cos(Math.PI * 2 * u);
  const sway = Math.sin(u * Math.PI * 2) * 0.45;
  const pos = new THREE.Vector3(-0.8 + sway, 2.45 + e * 0.65, 23.0 - e * 12.5);
  const target = new THREE.Vector3(0.35 - sway * 0.4, 4.7 + e * 3.1, -22.0);
  return { pos, target };
}

function buildScene(canvas, width, height) {
  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: true,
    powerPreference: 'high-performance',
    preserveDrawingBuffer: true,
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(width, height, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.08;
  renderer.shadowMap.enabled = false; // Crisp cel lighting without blurry shadow acne

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(SKY_TOP);
  scene.fog = new THREE.FogExp2(0x2d3e4c, 0.0115);

  const camera = new THREE.PerspectiveCamera(46, width / height, 0.2, 260);
  camera.position.copy(PRESETS.locked.pos);
  camera.lookAt(PRESETS.locked.target);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.06;
  controls.target.copy(PRESETS.locked.target);
  controls.enabled = false;

  // Lighting: cool Nordic storm skylight + warm tungsten street accents
  const hemi = new THREE.HemisphereLight(0x88b4cc, 0x2c2824, 0.95);
  scene.add(hemi);

  const moonKey = new THREE.DirectionalLight(0xaad4ec, 1.35);
  moonKey.position.set(-22, 42, 18);
  scene.add(moonKey);

  const warmRim = new THREE.DirectionalLight(0xffb86a, 0.65);
  warmRim.position.set(16, 10, 20);
  scene.add(warmRim);

  // Materials & outline tracking
  const ramp4 = makeToonRamp([52, 118, 192, 255]);
  const outlineMat = new THREE.MeshBasicMaterial({ color: INK_HEX, side: THREE.BackSide });
  const edgeMat = new THREE.LineBasicMaterial({ color: INK_HEX, transparent: true, opacity: 0.72 });
  const outlineObjects = [];

  function toonMat(color, opts = {}) {
    return new THREE.MeshToonMaterial({
      color,
      gradientMap: ramp4,
      ...opts,
    });
  }

  function addWithOutline(parent, geo, mat, opts = {}) {
    const mesh = new THREE.Mesh(geo, mat);
    if (opts.pos) mesh.position.set(...opts.pos);
    if (opts.rot) mesh.rotation.set(...opts.rot);
    if (opts.scale) mesh.scale.set(...opts.scale);
    parent.add(mesh);

    if (opts.outline !== false) {
      const hull = new THREE.Mesh(geo, outlineMat);
      const t = opts.outlineScale ?? 1.018;
      hull.scale.set(t, t, t);
      mesh.add(hull);
      outlineObjects.push(hull);
    }
    if (opts.edges) {
      const e = new THREE.LineSegments(new THREE.EdgesGeometry(geo, 32), edgeMat);
      mesh.add(e);
      outlineObjects.push(e);
    }
    return mesh;
  }

  // --- Stormy Overcast Sky Dome (custom GLSL stepped cloud bands) ---
  const skyGeo = new THREE.SphereGeometry(200, 32, 20);
  const skyMat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
    uniforms: {
      uTime: { value: 0 },
      uTop: { value: new THREE.Color(SKY_TOP) },
      uMid: { value: new THREE.Color(0x283846) },
      uHorizon: { value: new THREE.Color(0x4b606e) },
    },
    vertexShader: `
      varying vec3 vWorldPos;
      void main() {
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        gl_Position = projectionMatrix * viewMatrix * wp;
      }
    `,
    fragmentShader: `
      uniform float uTime;
      uniform vec3 uTop;
      uniform vec3 uMid;
      uniform vec3 uHorizon;
      varying vec3 vWorldPos;
      float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
      float noise(vec2 p) {
        vec2 i = floor(p), f = fract(p);
        f = f * f * (3.0 - 2.0 * f);
        return mix(mix(hash(i), hash(i + vec2(1,0)), f.x),
                   mix(hash(i + vec2(0,1)), hash(i + vec2(1,1)), f.x), f.y);
      }
      void main() {
        vec3 d = normalize(vWorldPos);
        float h = clamp(d.y * 1.15, 0.0, 1.0);
        vec3 col = mix(uHorizon, uMid, smoothstep(0.0, 0.28, h));
        col = mix(col, uTop, smoothstep(0.22, 0.85, h));
        vec2 uv = d.xz / (max(d.y, 0.08) + 0.22);
        float c1 = noise(uv * 2.1 + vec2(uTime * 0.015, 0.0));
        float c2 = noise(uv * 4.5 - vec2(uTime * 0.025, 0.4));
        float cloud = smoothstep(0.45, 0.78, c1 * 0.65 + c2 * 0.35);
        // Cel-stepped cloud shading
        float band = floor(cloud * 3.0) / 3.0;
        col = mix(col, col * 0.72 + vec3(0.03, 0.05, 0.07), band * smoothstep(0.03, 0.3, h));
        // Subtle horizon mist glow behind megastructures
        float glow = exp(-pow(d.x * 2.8, 2.0)) * exp(-pow((d.y - 0.06) * 5.0, 2.0));
        col += vec3(0.10, 0.16, 0.20) * glow;
        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
  scene.add(new THREE.Mesh(skyGeo, skyMat));

  // --- Wet Cobblestone Street + Planar Animated Puddle Reflection Shader ---
  const cobbleTex = makeCobbleTex();
  const streetMat = new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uCobble: { value: cobbleTex },
      uFogColor: { value: scene.fog.color },
      uFogDensity: { value: scene.fog.density },
    },
    vertexShader: `
      varying vec2 vUv;
      varying vec3 vWorldPos;
      void main() {
        vUv = uv;
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        gl_Position = projectionMatrix * viewMatrix * wp;
      }
    `,
    fragmentShader: `
      uniform float uTime;
      uniform sampler2D uCobble;
      uniform vec3 uFogColor;
      uniform float uFogDensity;
      varying vec2 vUv;
      varying vec3 vWorldPos;

      float hash(vec2 p) { return fract(sin(dot(p, vec2(41.7, 289.1))) * 43758.5453); }
      float noise(vec2 p) {
        vec2 i = floor(p), f = fract(p);
        f = f * f * (3.0 - 2.0 * f);
        return mix(mix(hash(i), hash(i + vec2(1,0)), f.x),
                   mix(hash(i + vec2(0,1)), hash(i + vec2(1,1)), f.x), f.y);
      }
      void main() {
        vec2 tileUv = vec2(vWorldPos.x * 0.28, vWorldPos.z * 0.28);
        vec3 base = texture2D(uCobble, tileUv).rgb;

        // Puddle mask
        float pMask = smoothstep(0.38, 0.68, noise(vWorldPos.xz * 0.24 + vec2(1.7, 3.1)));
        // Jittered rain ripple rings inside puddles (no visible grid)
        vec2 rc = floor(vWorldPos.xz * 0.72);
        vec2 jitter = (vec2(hash(rc), hash(rc + vec2(17.3, 9.1))) - 0.5) * 0.42;
        vec2 rf = fract(vWorldPos.xz * 0.72) - 0.5 - jitter;
        float rt = fract(uTime * 0.95 + hash(rc + vec2(3.7, 11.9)));
        float dist = length(rf);
        float ring = smoothstep(0.032, 0.0, abs(dist - rt * 0.28)) * (1.0 - rt) * pMask;

        // Reflected warm tungsten streaks from streetlamps & shopfronts along both sides
        float warmRight = exp(-pow((vWorldPos.x - 4.1) * 0.46, 2.0)) * (0.48 + 0.52 * sin(vWorldPos.z * 0.55 + 0.8) * sin(vWorldPos.z * 0.55 + 0.8));
        float warmLeft  = exp(-pow((vWorldPos.x + 4.3) * 0.48, 2.0)) * (0.48 + 0.52 * sin(vWorldPos.z * 0.48 - 0.3) * sin(vWorldPos.z * 0.48 - 0.3));
        float cyanPool  = exp(-pow((vWorldPos.x + 3.4) * 0.60, 2.0)) * exp(-pow((vWorldPos.z - 8.5) * 0.08, 2.0));
        float amberPool = exp(-pow((vWorldPos.x - 4.8) * 0.68, 2.0)) * exp(-pow((vWorldPos.z - 10.5) * 0.10, 2.0));

        // Center vanishing-point cyan sky reflection
        float skyRefl = exp(-pow(vWorldPos.x * 0.18, 2.0)) * 0.52;
        vec3 reflCol = vec3(0.34, 0.50, 0.60) * skyRefl
                     + vec3(1.00, 0.74, 0.38) * (warmRight * 0.68 + warmLeft * 0.48 + amberPool * 0.72)
                     + vec3(0.32, 0.90, 0.95) * cyanPool * 0.55;

        // Crisp wet sheen mix
        float wet = mix(0.28, 0.88, pMask);
        vec3 col = mix(base, reflCol, wet * 0.78) + vec3(0.74, 0.90, 0.98) * ring * 0.52;

        // Subtle longitudinal ink seam down gutter edges
        float curb = smoothstep(0.16, 0.02, abs(abs(vWorldPos.x) - 5.4));
        col = mix(col, col * 0.55, curb);

        // Exponential fog
        float fogDist = length(vWorldPos - cameraPosition);
        float fogFactor = 1.0 - exp(-pow(fogDist * uFogDensity, 2.0));
        col = mix(col, uFogColor, clamp(fogFactor, 0.0, 1.0));

        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
  const street = new THREE.Mesh(new THREE.PlaneGeometry(14, 150), streetMat);
  street.rotation.x = -Math.PI / 2;
  street.position.set(0, 0, -35);
  scene.add(street);

  // Raised sidewalks (left & right)
  const curbMat = toonMat(0x525c66);
  const sidewalkGeo = new THREE.BoxGeometry(5.5, 0.24, 140);
  addWithOutline(scene, sidewalkGeo, curbMat, { pos: [-8.1, 0.12, -30], outline: false, edges: true });
  addWithOutline(scene, sidewalkGeo, curbMat, { pos: [8.1, 0.12, -30], outline: false, edges: true });

  // Steaming drainage grate in left foreground (matching reference)
  const grateGeo = new THREE.BoxGeometry(1.1, 0.04, 1.5);
  addWithOutline(scene, grateGeo, toonMat(0x1e252c), { pos: [-2.2, 0.02, 13.5], outlineScale: 1.03 });
  for (let i = -3; i <= 3; i++) {
    const bar = new THREE.Mesh(new THREE.BoxGeometry(1.0, 0.05, 0.06), toonMat(0x3a444f));
    bar.position.set(-2.2, 0.03, 13.5 + i * 0.18);
    scene.add(bar);
  }

  // Shared materials for Stenstan architecture
  const ochreMat = toonMat(0xffffff, { map: makePlasterTex('#cfa56d', '#9a7445') });
  const redBrickMat = toonMat(0xffffff, { map: makeBrickTex('#8f4034', '#5c2a24', '#d8c9b0') });
  const stoneGrayMat = toonMat(0xffffff, { map: makeBrickTex('#7e7d78', '#4c4b47', '#cfc4b4') });
  const rustBaseMat = toonMat(0x888479);
  const roofSlateMat = toonMat(0x2d3a42);
  const verdigrisMat = toonMat(0x3d7d74);
  const trimCreamMat = toonMat(0xd9ccb2);
  const ironMat = toonMat(0x1b222a);
  const warmWinMat = new THREE.MeshBasicMaterial({ color: 0xffc670 });
  const dimWarmWinMat = new THREE.MeshBasicMaterial({ color: 0xe29f52 });
  const coolWinMat = new THREE.MeshBasicMaterial({ color: 0x3b4d5a });
  const cyanNeonMat = new THREE.MeshBasicMaterial({ color: 0x56eef5 });
  const amberNeonMat = new THREE.MeshBasicMaterial({ color: 0xffa842 });
  const sarsamAwningMat = toonMat(0xffffff, { map: makeAwningTex('#9e3330', '#eae4d8') });
  const darkAwningMat = toonMat(0xffffff, { map: makeAwningTex('#2b3b40', '#1d272c') });

  // Helper: arched glowing window with ink frame & mullions
  function addArchedWindow(parent, x, y, z, w, h, rotY = 0, lit = true) {
    const g = new THREE.Group();
    g.position.set(x, y, z);
    g.rotation.y = rotY;
    const mat = lit === 'dim' ? dimWarmWinMat : lit ? warmWinMat : coolWinMat;
    // Frame surround
    const frame = new THREE.Mesh(new THREE.BoxGeometry(w + 0.28, h + 0.28, 0.16), trimCreamMat);
    g.add(frame);
    // Glass pane
    const pane = new THREE.Mesh(new THREE.BoxGeometry(w, h * 0.72, 0.2), mat);
    pane.position.y = -h * 0.12;
    g.add(pane);
    // Arch top
    const arch = new THREE.Mesh(new THREE.CylinderGeometry(w / 2, w / 2, 0.2, 12, 1, false, 0, Math.PI), mat);
    arch.rotation.z = Math.PI / 2;
    arch.rotation.y = Math.PI / 2;
    arch.position.y = h * 0.24;
    g.add(arch);
    // Dark ink mullions
    const vBar = new THREE.Mesh(new THREE.BoxGeometry(0.08, h * 0.92, 0.24), ironMat);
    g.add(vBar);
    const hBar = new THREE.Mesh(new THREE.BoxGeometry(w + 0.02, 0.08, 0.24), ironMat);
    hBar.position.y = 0.05;
    g.add(hBar);
    // Sill
    const sill = new THREE.Mesh(new THREE.BoxGeometry(w + 0.44, 0.14, 0.34), trimCreamMat);
    sill.position.y = -h * 0.54;
    g.add(sill);
    parent.add(g);
  }

  // Helper: build a Stenstan stone building block
  function createStenstanBuilding(opts) {
    const {
      x, z, w, d, h, side,
      bodyMat, baseH = 4.2, floors = 3,
      turret = false, awning = false, signText = null, signColor = 0x56eef5,
    } = opts;
    const g = new THREE.Group();
    g.position.set(x, 0, z);
    const faceSign = side === 'right' ? -1 : 1; // Face inward toward street center
    const faceX = faceSign * (w / 2);
    const winRot = side === 'right' ? -Math.PI / 2 : Math.PI / 2;

    // Ground floor rusticated stone
    addWithOutline(g, new THREE.BoxGeometry(w, baseH, d), rustBaseMat, {
      pos: [0, baseH / 2, 0], outlineScale: 1.012, edges: true,
    });
    // Upper facade body
    const upperH = h - baseH;
    addWithOutline(g, new THREE.BoxGeometry(w, upperH, d), bodyMat, {
      pos: [0, baseH + upperH / 2, 0], outlineScale: 1.012, edges: true,
    });
    // Cornice bands
    addWithOutline(g, new THREE.BoxGeometry(w + 0.5, 0.45, d + 0.5), trimCreamMat, {
      pos: [0, baseH, 0], outline: false, edges: true,
    });
    addWithOutline(g, new THREE.BoxGeometry(w + 0.7, 0.55, d + 0.7), trimCreamMat, {
      pos: [0, h, 0], outline: false, edges: true,
    });

    // Pitched slate roof
    const roofGeo = new THREE.CylinderGeometry(0.1, Math.max(w, d) * 0.72, 3.6, 4);
    roofGeo.rotateY(Math.PI / 4);
    roofGeo.scale(w / Math.max(w, d), 1, d / Math.max(w, d));
    addWithOutline(g, roofGeo, roofSlateMat, { pos: [0, h + 1.9, 0], outlineScale: 1.02 });

    // Optional verdigris copper turret (classic Stenstan silhouette!)
    if (turret) {
      const tx = faceSign * (w * 0.44);
      const tz = d * 0.44;
      addWithOutline(g, new THREE.CylinderGeometry(1.35, 1.35, h + 1.8, 12), bodyMat, {
        pos: [tx, (h + 1.8) / 2, tz], outlineScale: 1.02,
      });
      addWithOutline(g, new THREE.ConeGeometry(1.55, 4.4, 12), verdigrisMat, {
        pos: [tx, h + 3.8, tz], outlineScale: 1.025,
      });
      addWithOutline(g, new THREE.CylinderGeometry(0.05, 0.1, 1.8, 6), ironMat, {
        pos: [tx, h + 6.6, tz], outline: false,
      });
    }

    // Storefront arched windows along street face
    const numZ = Math.max(2, Math.floor(d / 3.4));
    for (let i = 0; i < numZ; i++) {
      const wz = -d / 2 + (i + 0.5) * (d / numZ);
      addArchedWindow(g, faceX + faceSign * 0.05, 2.05, wz, 1.85, 2.6, winRot, i % 3 !== 2);
      for (let f = 0; f < floors; f++) {
        const wy = baseH + (f + 0.5) * (upperH / floors);
        const lit = ((i + f * 2) % 4 === 0) ? false : ((i + f) % 2 === 0 ? true : 'dim');
        addArchedWindow(g, faceX + faceSign * 0.05, wy, wz, 1.25, 1.95, winRot, lit);
      }
    }

    // Wrought-iron balcony accent on hero floor
    if (floors >= 2) {
      const by = baseH + upperH / floors;
      const bMesh = new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.16, 2.8), ironMat);
      bMesh.position.set(faceX + faceSign * 0.48, by - 1.05, d * 0.18);
      g.add(bMesh);
      const rail = new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.85, 2.8), ironMat);
      rail.position.set(faceX + faceSign * 0.48, by - 0.55, d * 0.18);
      rail.material = new THREE.MeshBasicMaterial({ color: INK_HEX, wireframe: true });
      g.add(rail);
    }

    // Optional striped shop awning
    if (awning) {
      const awMat = awning === 'red' ? sarsamAwningMat : darkAwningMat;
      const aw = new THREE.Mesh(new THREE.BoxGeometry(1.7, 0.14, d * 0.55), awMat);
      aw.position.set(faceX + faceSign * 0.78, 3.35, d * 0.1);
      aw.rotation.z = faceSign * -0.42;
      g.add(aw);
    }

    // Optional glowing cyberpunk / Swedish neon sign
    if (signText) {
      const isCyan = signColor === 0x56eef5;
      const sTex = makeSignTex(
        signText,
        isCyan ? '#0c2329' : '#2a1808',
        isCyan ? '#7bf6ff' : '#ffd17a',
        isCyan ? '#3bd6e6' : '#f29f3d',
      );
      const sMat = new THREE.MeshBasicMaterial({ map: sTex });
      const sign = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.92, 3.2), sMat);
      sign.position.set(faceX + faceSign * 0.25, 3.9, d * 0.12);
      g.add(sign);

      // Vertical hanging neon blade sign with crisp painted text
      const bladeTex = makeBladeSignTex(
        signText.replace(/\s+/g, '').slice(0, 5).split(''),
        isCyan ? '#0b2229' : '#2a1808',
        isCyan ? '#7bf6ff' : '#ffd17a',
        isCyan ? '#3bd6e6' : '#f29f3d',
      );
      const bladeMat = new THREE.MeshBasicMaterial({ map: bladeTex });
      const blade = new THREE.Mesh(new THREE.BoxGeometry(0.18, 2.65, 0.72), bladeMat);
      blade.position.set(faceX + faceSign * 0.78, 7.6, -d * 0.22);
      blade.rotation.y = Math.PI / 2;
      g.add(blade);
    }

    scene.add(g);
    return g;
  }

  // --- Right Side Stenstan Corridor (Foreground ochre SARSAM corner -> red brick turrets) ---
  createStenstanBuilding({
    x: 10.6, z: 10.0, w: 9.0, d: 14.0, h: 14.5, side: 'right',
    bodyMat: ochreMat, floors: 2, awning: 'red', signText: 'SARSAM', signColor: 0xffa842,
  });
  createStenstanBuilding({
    x: 10.8, z: -5.5, w: 9.2, d: 15.0, h: 16.5, side: 'right',
    bodyMat: redBrickMat, floors: 3, turret: true, awning: 'dark', signText: 'STENSTAN', signColor: 0x56eef5,
  });
  createStenstanBuilding({
    x: 10.9, z: -22.5, w: 9.2, d: 17.0, h: 15.5, side: 'right',
    bodyMat: ochreMat, floors: 3, awning: 'dark', signText: 'CAFÉ 2089', signColor: 0xffa842,
  });
  createStenstanBuilding({
    x: 11.0, z: -42.0, w: 9.5, d: 20.0, h: 15.0, side: 'right',
    bodyMat: redBrickMat, floors: 3, turret: true,
  });
  createStenstanBuilding({
    x: 11.2, z: -64.0, w: 9.5, d: 22.0, h: 14.0, side: 'right',
    bodyMat: stoneGrayMat, floors: 2,
  });

  // --- Left Side Stenstan Corridor (Verdigris kiosk -> classic corner building w/ clock cupola) ---
  // Iconic foreground green copper-roofed kiosk
  const kiosk = new THREE.Group();
  kiosk.position.set(-7.6, 0.24, 12.2);
  addWithOutline(kiosk, new THREE.BoxGeometry(3.8, 3.2, 6.2), toonMat(0xd6d2c4), {
    pos: [0, 1.6, 0], outlineScale: 1.02, edges: true,
  });
  addWithOutline(kiosk, new THREE.BoxGeometry(4.8, 0.26, 7.2), verdigrisMat, {
    pos: [0.3, 3.3, 0], outlineScale: 1.015,
  });
  const kRoof = new THREE.CylinderGeometry(0.2, 3.8, 1.8, 4);
  kRoof.rotateY(Math.PI / 4);
  kRoof.scale(0.85, 1, 1.2);
  addWithOutline(kiosk, kRoof, verdigrisMat, { pos: [0, 4.3, 0], outlineScale: 1.02 });
  addArchedWindow(kiosk, 1.92, 1.85, -1.6, 1.4, 2.0, Math.PI / 2, true);
  addArchedWindow(kiosk, 1.92, 1.85, 0.2, 1.4, 2.0, Math.PI / 2, true);
  addArchedWindow(kiosk, 1.92, 1.85, 1.9, 1.4, 2.0, Math.PI / 2, true);
  // Small glowing cyan kiosk neon sign (mounted on front corner post, clear of windows)
  const kSignTex = makeSignTex('24H', '#0c2329', '#7bf6ff', '#3bd6e6');
  const kSign = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.48, 0.95), new THREE.MeshBasicMaterial({ map: kSignTex }));
  kSign.position.set(2.12, 2.85, 2.75);
  kiosk.add(kSign);
  scene.add(kiosk);

  // Midground left classic corner Stenstan building
  createStenstanBuilding({
    x: -11.2, z: -4.0, w: 9.8, d: 17.5, h: 13.8, side: 'left',
    bodyMat: stoneGrayMat, floors: 2, awning: 'dark', signText: 'KINO 09', signColor: 0x56eef5,
  });
  // Clock tower / cupola rising above left building
  const cupola = new THREE.Group();
  cupola.position.set(-13.8, 13.8, -0.5);
  addWithOutline(cupola, new THREE.BoxGeometry(3.4, 3.4, 3.4), stoneGrayMat, { pos: [0, 1.7, 0] });
  addWithOutline(cupola, new THREE.CylinderGeometry(1.5, 1.7, 2.2, 12), verdigrisMat, { pos: [0, 4.3, 0] });
  addWithOutline(cupola, new THREE.ConeGeometry(1.6, 3.2, 12), verdigrisMat, { pos: [0, 6.8, 0] });
  const clockFace = new THREE.Mesh(new THREE.CircleGeometry(0.62, 16), warmWinMat);
  clockFace.position.set(1.72, 2.1, 0.0);
  clockFace.rotation.y = Math.PI / 2;
  cupola.add(clockFace);
  scene.add(cupola);

  createStenstanBuilding({
    x: -11.4, z: -24.5, w: 9.8, d: 19.0, h: 15.0, side: 'left',
    bodyMat: redBrickMat, floors: 3, turret: true, signText: 'NORR TEL', signColor: 0xffa842,
  });
  createStenstanBuilding({
    x: -11.5, z: -45.5, w: 9.8, d: 21.0, h: 14.5, side: 'left',
    bodyMat: ochreMat, floors: 3,
  });
  createStenstanBuilding({
    x: -11.6, z: -68.0, w: 10.0, d: 22.0, h: 14.0, side: 'left',
    bodyMat: stoneGrayMat, floors: 2,
  });

  // --- Classic Cast-Iron Globe Streetlamps along both curbs ---
  const lampGlobeMat = new THREE.MeshBasicMaterial({ color: 0xffefc2 });
  const lampGlowTex = makeGlowTex('rgba(255, 232, 168, 0.68)', 'rgba(255, 186, 92, 0.22)');
  const lampHaloMat = new THREE.SpriteMaterial({
    map: lampGlowTex, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false,
  });
  for (let i = 0; i < 8; i++) {
    const lz = 16.0 - i * 10.5;
    for (const sx of [-5.2, 5.2]) {
      const lamp = new THREE.Group();
      lamp.position.set(sx, 0.24, lz);
      const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.13, 4.9, 8), ironMat);
      pole.position.y = 2.45;
      lamp.add(pole);
      const globe = new THREE.Mesh(new THREE.SphereGeometry(0.32, 12, 10), lampGlobeMat);
      globe.position.y = 5.05;
      lamp.add(globe);
      const halo = new THREE.Sprite(lampHaloMat);
      halo.position.y = 5.05;
      halo.scale.set(2.8, 2.8, 1);
      lamp.add(halo);
      scene.add(lamp);
    }
  }

  // Draped overhead utility wires across corridor
  const wireMat = new THREE.LineBasicMaterial({ color: 0x111720, transparent: true, opacity: 0.75 });
  for (const wz of [12, 3, -8, -21, -36]) {
    const pts = [];
    for (let i = 0; i <= 14; i++) {
      const t = i / 14;
      const x = -6.4 + t * 12.8;
      const sag = Math.sin(t * Math.PI) * 1.15;
      pts.push(new THREE.Vector3(x, 10.4 - sag + (wz * 0.02), wz));
    }
    scene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), wireMat));
  }

  // --- Monumental Futuristic Megastructures in Background Fog ---
  const megaMat = toonMat(0x283542);
  const megaDarkMat = toonMat(0x1f2b36);
  const towerDefs = [
    [-28, -78, 16, 78, 14, true],
    [-16, -96, 16, 90, 16, false],
    [16, -90, 15, 84, 14, true],
    [30, -82, 19, 76, 16, false],
    [-46, -98, 22, 66, 18, false],
    [48, -104, 24, 62, 18, true],
    [0, -124, 28, 52, 18, false],
  ];
  for (const [tx, tz, tw, th, td, cyanStrip] of towerDefs) {
    const m = addWithOutline(scene, new THREE.BoxGeometry(tw, th, td), cyanStrip ? megaMat : megaDarkMat, {
      pos: [tx, th / 2, tz], outlineScale: 1.01, edges: true,
    });
    // Vertical glowing cyber strip slits
    const stripMat = cyanStrip ? cyanNeonMat : amberNeonMat;
    for (let s = -1; s <= 1; s += 2) {
      const slit = new THREE.Mesh(new THREE.BoxGeometry(0.42, th * 0.62, 0.25), stripMat);
      slit.position.set(s * tw * 0.28, th * 0.06, td / 2 + 0.14);
      m.add(slit);
    }
  }

  // --- Sweeping Elevated Monorail Viaduct + Animated Sky-Train ---
  const viaductGroup = new THREE.Group();
  const trackStart = new THREE.Vector3(-48, 30.5, -52);
  const trackEnd = new THREE.Vector3(44, 19.5, -42);
  const trackDir = new THREE.Vector3().subVectors(trackEnd, trackStart);
  const trackLen = trackDir.length();
  const trackMid = new THREE.Vector3().addVectors(trackStart, trackEnd).multiplyScalar(0.5);
  const trackQuat = new THREE.Quaternion().setFromUnitVectors(
    new THREE.Vector3(1, 0, 0), trackDir.clone().normalize(),
  );

  const deck = addWithOutline(viaductGroup, new THREE.BoxGeometry(trackLen, 2.1, 4.4), toonMat(0x3a4956), {
    outlineScale: 1.008, edges: true,
  });
  deck.position.copy(trackMid);
  deck.quaternion.copy(trackQuat);

  // Massive concrete piers
  for (const u of [0.22, 0.44, 0.68, 0.88]) {
    const p = new THREE.Vector3().lerpVectors(trackStart, trackEnd, u);
    addWithOutline(viaductGroup, new THREE.BoxGeometry(2.6, p.y, 3.0), toonMat(0x313e4a), {
      pos: [p.x, p.y / 2, p.z], outlineScale: 1.015, edges: true,
    });
  }

  // Animated futuristic sky-train cars with glowing warm windows
  const trainGroup = new THREE.Group();
  trainGroup.quaternion.copy(trackQuat);
  for (let c = 0; c < 4; c++) {
    const cx = (c - 1.5) * 6.4;
    const car = addWithOutline(trainGroup, new THREE.BoxGeometry(5.8, 2.2, 2.4), toonMat(0xd6e1e6), {
      pos: [cx, 2.15, 0], outlineScale: 1.025,
    });
    const winStrip = new THREE.Mesh(new THREE.BoxGeometry(5.1, 0.52, 2.52), warmWinMat);
    winStrip.position.set(cx, 2.35, 0);
    trainGroup.add(winStrip);
    if (c === 3) {
      const head = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.4, 1.8), cyanNeonMat);
      head.position.set(cx + 2.95, 1.75, 0);
      trainGroup.add(head);
    }
    void car;
  }
  viaductGroup.add(trainGroup);
  scene.add(viaductGroup);

  // --- Animated Rain Streaks (3D line segments) ---
  const rainCount = 950;
  const rngRain = mulberry32(42);
  const rainBase = new Float32Array(rainCount * 4); // x, y0, z, speed
  const rainPos = new Float32Array(rainCount * 6);
  for (let i = 0; i < rainCount; i++) {
    rainBase[i * 4 + 0] = (rngRain() - 0.5) * 38;
    rainBase[i * 4 + 1] = rngRain() * 34;
    rainBase[i * 4 + 2] = -48 + rngRain() * 76;
    rainBase[i * 4 + 3] = 22 + rngRain() * 14;
  }
  const rainGeo = new THREE.BufferGeometry();
  rainGeo.setAttribute('position', new THREE.BufferAttribute(rainPos, 3));
  const rainMat = new THREE.LineBasicMaterial({
    color: 0xaad6e8, transparent: true, opacity: 0.42,
  });
  const rainLines = new THREE.LineSegments(rainGeo, rainMat);
  scene.add(rainLines);

  // --- Cel-Shaded Steam Plume rising from left foreground grate ---
  const steamTex = makeSteamPuffTex();
  const steamSprites = [];
  for (let i = 0; i < 6; i++) {
    const sm = new THREE.SpriteMaterial({
      map: steamTex, transparent: true, opacity: 0.35, depthWrite: false,
    });
    const sp = new THREE.Sprite(sm);
    scene.add(sp);
    steamSprites.push({ sp, phase: i / 6 });
  }

  // --- 2.5D Character Silhouette / Billboard Card Slots with Parallax ---
  const cardsGroup = new THREE.Group();
  scene.add(cardsGroup);

  // Foreground white cat card (direct nod to 01_sundsvall_stenstan_LOCKED.jpg)
  const catMat = new THREE.MeshBasicMaterial({
    map: makeCatCardTex(), transparent: true, alphaTest: 0.1, side: THREE.DoubleSide,
  });
  const catCard = new THREE.Mesh(new THREE.PlaneGeometry(1.75, 1.75), catMat);
  catCard.position.set(-3.35, 0.92, 13.8);
  cardsGroup.add(catCard);

  // Distant umbrella pedestrians walking down the corridor
  const pedDefs = [
    { x: 1.5, z: -4.0, speed: -0.45, coat: '#2b3947', umb: '#394b59', scale: 1.95 },
    { x: -1.1, z: -13.5, speed: 0.35, coat: '#323442', umb: '#2b333d', scale: 1.85 },
    { x: 0.6, z: -22.0, speed: -0.25, coat: '#243038', umb: '#435362', scale: 1.85 },
  ];
  const pedCards = pedDefs.map((d) => {
    const m = new THREE.MeshBasicMaterial({
      map: makeUmbrellaPersonTex(d.coat, d.umb),
      transparent: true, alphaTest: 0.1, side: THREE.DoubleSide,
    });
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(d.scale * 0.6, d.scale), m);
    mesh.position.set(d.x, d.scale * 0.5 + 0.02, d.z);
    cardsGroup.add(mesh);
    return { mesh, def: d };
  });

  // State & deterministic update
  let activePreset = 'dolly';
  let currentT = 0;

  function applyPreset(name) {
    activePreset = name;
    controls.enabled = name === 'orbit';
    if (name !== 'dolly' && name !== 'orbit' && PRESETS[name]) {
      camera.position.copy(PRESETS[name].pos);
      camera.lookAt(PRESETS[name].target);
      controls.target.copy(PRESETS[name].target);
    }
  }

  function renderFrame(t = 0) {
    const tt = ((t % DURATION) + DURATION) % DURATION;
    currentT = tt;

    // 1. Update camera from preset (strictly deterministic function of t)
    if (activePreset === 'dolly') {
      const { pos, target } = getDollyPose(tt);
      camera.position.copy(pos);
      camera.lookAt(target);
      controls.target.copy(target);
    } else if (activePreset === 'orbit') {
      controls.update();
    } else if (PRESETS[activePreset]) {
      camera.position.copy(PRESETS[activePreset].pos);
      camera.lookAt(PRESETS[activePreset].target);
    }

    // 2. Shader time uniforms
    skyMat.uniforms.uTime.value = tt;
    streetMat.uniforms.uTime.value = tt;

    // 3. Elevated sky-train gliding smoothly across viaduct
    const trainU = -0.15 + (tt / DURATION) * 1.3;
    trainGroup.position.lerpVectors(trackStart, trackEnd, trainU);

    // 4. Falling slanted rain streaks
    if (rainLines.visible) {
      const posAttr = rainGeo.getAttribute('position');
      const arr = posAttr.array;
      for (let i = 0; i < rainCount; i++) {
        const bx = rainBase[i * 4 + 0];
        const by = rainBase[i * 4 + 1];
        const bz = rainBase[i * 4 + 2];
        const spd = rainBase[i * 4 + 3];
        const y = ((by - tt * spd) % 34 + 34) % 34;
        const x = bx - (34 - y) * 0.08;
        arr[i * 6 + 0] = x;
        arr[i * 6 + 1] = y;
        arr[i * 6 + 2] = bz;
        arr[i * 6 + 3] = x - 0.14;
        arr[i * 6 + 4] = y - 1.35;
        arr[i * 6 + 5] = bz;
      }
      posAttr.needsUpdate = true;
    }

    // 5. Rising grate steam puffs
    for (const s of steamSprites) {
      const u = (s.phase + tt * 0.28) % 1;
      s.sp.position.set(
        -2.2 + Math.sin(u * Math.PI * 2 + s.phase * 6) * 0.35 + u * 0.65,
        0.18 + u * 2.9,
        13.5 + u * 0.25,
      );
      const sz = 1.15 + u * 2.4;
      s.sp.scale.set(sz, sz, 1);
      s.sp.material.opacity = Math.sin(u * Math.PI) * 0.62;
    }

    // 6. 2.5D billboard parallax & subtle breathing/walking
    catCard.position.y = 0.92 + Math.sin(tt * 2.1) * 0.025;
    catCard.lookAt(camera.position.x, catCard.position.y, camera.position.z);
    for (const p of pedCards) {
      p.mesh.position.z = p.def.z + Math.sin(tt * (Math.PI * 2 / DURATION)) * p.def.speed * 3.5;
      p.mesh.position.y = p.def.scale * 0.5 + 0.02 + Math.abs(Math.sin(tt * 4.5 + p.def.z)) * 0.04;
      p.mesh.lookAt(camera.position.x, p.mesh.position.y, camera.position.z);
    }

    renderer.render(scene, camera);
  }

  function resize(w, h) {
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
  }

  function setOutlinesVisible(on) {
    for (const o of outlineObjects) o.visible = on;
  }

  function setCharacterCard(url) {
    new THREE.TextureLoader().load(url, (tex) => {
      tex.colorSpace = THREE.SRGBColorSpace;
      catCard.material.map = tex;
      catCard.material.needsUpdate = true;
    });
  }

  return {
    renderer,
    scene,
    camera,
    gl: renderer.getContext(),
    renderFrame,
    resize,
    applyPreset,
    setOutlinesVisible,
    setRainVisible: (on) => { rainLines.visible = on; },
    setCardsVisible: (on) => { cardsGroup.visible = on; },
    setCharacterCard,
    getTime: () => currentT,
    DURATION,
  };
}

// --- Boot interactive page & global capture hooks ---
const canvas = document.getElementById('scene');
const params = new URLSearchParams(location.search);
const isCaptureMode = params.get('capture') === '1';

const app = buildScene(canvas, window.innerWidth, window.innerHeight);

// Deterministic capture API
window.__renderFrame = (t) => app.renderFrame(Number(t));
window.__setCameraPreset = (name) => app.applyPreset(name);
window.__setCharacterCard = (url) => app.setCharacterCard(url);
window.__setHudVisible = (on) => {
  document.getElementById('hud')?.classList.toggle('hidden', !on);
  document.getElementById('title-card')?.classList.toggle('hidden', !on);
};
window.__DURATION = DURATION;
window.__sceneReady = true;

// nanolize capture.cjs compatible entry point
window.initFilm = async (W, H) => {
  app.resize(W, H);
  window.__setHudVisible(false);
  return {
    draw: (t) => app.renderFrame(t),
    gl: app.gl,
  };
};

// Initial frame
const presetParam = params.get('preset');
if (presetParam && Object.hasOwn(PRESETS, presetParam)) app.applyPreset(presetParam);
if (isCaptureMode) window.__setHudVisible(false);
app.renderFrame(0);

// Interactive HUD & animation loop
const hud = document.getElementById('hud');
const fpsEl = document.getElementById('fps');
const timeEl = document.getElementById('time-readout');
const scrubber = document.getElementById('scrubber');
const chkPlay = document.getElementById('chk-play');
let playing = !isCaptureMode;
let simTime = 0;
let lastMs = performance.now();
let fpsFrames = 0;
let fpsLast = performance.now();

document.getElementById('hud-toggle').addEventListener('click', () => hud.classList.toggle('collapsed'));
document.getElementById('presets').addEventListener('click', (e) => {
  const btn = e.target.closest('button[data-preset]');
  if (!btn) return;
  document.querySelectorAll('#presets button').forEach((b) => b.classList.toggle('active', b === btn));
  app.applyPreset(btn.dataset.preset);
  app.renderFrame(simTime);
});
document.getElementById('chk-outlines').addEventListener('change', (e) => {
  app.setOutlinesVisible(e.target.checked);
  app.renderFrame(simTime);
});
document.getElementById('chk-rain').addEventListener('change', (e) => {
  app.setRainVisible(e.target.checked);
  app.renderFrame(simTime);
});
document.getElementById('chk-cards').addEventListener('change', (e) => {
  app.setCardsVisible(e.target.checked);
  app.renderFrame(simTime);
});
chkPlay.addEventListener('change', (e) => { playing = e.target.checked; });
scrubber.addEventListener('input', (e) => {
  simTime = Number(e.target.value);
  timeEl.textContent = `${simTime.toFixed(2)}s / ${DURATION.toFixed(2)}s`;
  app.renderFrame(simTime);
});
window.addEventListener('keydown', (e) => {
  if (e.key === 'h' || e.key === 'H') {
    window.__setHudVisible(hud.classList.contains('hidden'));
  } else if (e.key === ' ') {
    e.preventDefault();
    playing = !playing;
    chkPlay.checked = playing;
  }
});
window.addEventListener('resize', () => {
  app.resize(window.innerWidth, window.innerHeight);
  app.renderFrame(simTime);
});

function tick(now) {
  requestAnimationFrame(tick);
  if (isCaptureMode) return;
  const dt = Math.min(0.1, (now - lastMs) / 1000);
  lastMs = now;
  if (playing) {
    simTime = (simTime + dt) % DURATION;
    scrubber.value = simTime.toFixed(2);
    timeEl.textContent = `${simTime.toFixed(2)}s / ${DURATION.toFixed(2)}s`;
  }
  app.renderFrame(simTime);
  fpsFrames++;
  if (now - fpsLast >= 500) {
    fpsEl.textContent = `${Math.round((fpsFrames * 1000) / (now - fpsLast))} fps`;
    fpsFrames = 0;
    fpsLast = now;
  }
}
requestAnimationFrame(tick);
