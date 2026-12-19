/**
 * Studio Ghibli / Nintendo-grade 3D Cel-Plush Rendering Library (Three.js).
 *
 * Shared across Oh-Totoro, Chu-Totoro, Chibi-Totoro, and Susuwatari so every
 * character has true 3D sculpted volume, real PCF soft shadows, warm chromatic
 * cel-plush lighting, velvet Fresnel rim highlights, procedural fur bump maps,
 * subtle warm-ink silhouette outlines, and crisp transparent RGBA output.
 */

import * as THREE from '/_tools/studio3d/node_modules/three/build/three.module.js';

export { THREE };

/* -------------------------------------------------------------------------- */
/*  Deterministic noise & procedural fur / fabric textures                    */
/* -------------------------------------------------------------------------- */

function hash2(x, y) {
  const s = Math.sin(x * 127.1 + y * 311.7) * 43758.5453123;
  return s - Math.floor(s);
}

function valueNoise(x, y) {
  const ix = Math.floor(x);
  const iy = Math.floor(y);
  const fx = x - ix;
  const fy = y - iy;
  const ux = fx * fx * (3 - 2 * fx);
  const uy = fy * fy * (3 - 2 * fy);
  const a = hash2(ix, iy);
  const b = hash2(ix + 1, iy);
  const c = hash2(ix, iy + 1);
  const d = hash2(ix + 1, iy + 1);
  return a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy;
}

export function createFurBumpTexture(size = 256, stretchY = 3.2, intensity = 1.0) {
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  const img = ctx.createImageData(size, size);
  const d = img.data;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const u = (x / size) * 44.0;
      const v = (y / size) * (44.0 / stretchY);
      const n1 = valueNoise(u, v);
      const n2 = valueNoise(u * 2.1 + 7.3, v * 2.1 + 3.1) * 0.5;
      const val = Math.max(0, Math.min(255, Math.round((0.5 + ((n1 + n2) / 1.5 - 0.5) * intensity) * 255)));
      const i = (y * size + x) * 4;
      d[i] = d[i + 1] = d[i + 2] = val;
      d[i + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(3, 3);
  return tex;
}

export function createClothBumpTexture(size = 256) {
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  const img = ctx.createImageData(size, size);
  const d = img.data;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const weave = (Math.sin(x * 0.9) * Math.sin(y * 0.9)) * 0.28;
      const grain = (valueNoise(x * 0.16, y * 0.16) - 0.5) * 0.55;
      const val = Math.max(0, Math.min(255, Math.round((0.5 + weave + grain) * 255)));
      const i = (y * size + x) * 4;
      d[i] = d[i + 1] = d[i + 2] = val;
      d[i + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(2.5, 2.5);
  return tex;
}

/* -------------------------------------------------------------------------- */
/*  Studio Ghibli / Nintendo Cel-Plush Material                               */
/* -------------------------------------------------------------------------- */

/**
 * Creates a physical plush/cel hybrid material that uses Three.js real shadow
 * maps while remapping diffuse irradiance through a stylized warm-chromatic
 * Ghibli cel-soft curve + plush velvet rim lighting.
 */
export function createGhibliMaterial({
  color = 0x8e7c71,
  shadowTint = 0x453433,
  rimColor = 0xfff0dc,
  rimStrength = 0.24,
  rimPower = 2.6,
  celSoftness = 0.16,
  celThreshold = 0.18,
  roughness = 0.84,
  metalness = 0.0,
  sheen = 0.65,
  sheenColor = 0xe8d9ca,
  sheenRoughness = 0.72,
  map = null,
  bumpMap = null,
  bumpScale = 0.014,
  side = THREE.FrontSide,
  transparent = false,
  opacity = 1.0,
} = {}) {
  const mat = new THREE.MeshStandardMaterial({
    color,
    map,
    bumpMap,
    bumpScale,
    roughness,
    metalness,
    side,
    transparent,
    opacity,
  });

  const uShadowTint = { value: new THREE.Color(shadowTint) };
  const uRimColor = { value: new THREE.Color(rimColor) };
  const uRimStrength = { value: rimStrength };
  const uRimPower = { value: rimPower };
  const uCelSoftness = { value: celSoftness };
  const uCelThreshold = { value: celThreshold };

  mat.onBeforeCompile = (shader) => {
    shader.uniforms.uShadowTint = uShadowTint;
    shader.uniforms.uRimColor = uRimColor;
    shader.uniforms.uRimStrength = uRimStrength;
    shader.uniforms.uRimPower = uRimPower;
    shader.uniforms.uCelSoftness = uCelSoftness;
    shader.uniforms.uCelThreshold = uCelThreshold;

    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
        uniform vec3 uShadowTint;
        uniform vec3 uRimColor;
        uniform float uRimStrength;
        uniform float uRimPower;
        uniform float uCelSoftness;
        uniform float uCelThreshold;`
      )
      .replace(
        '#include <dithering_fragment>',
        `
        // Stylized Ghibli warm-chromatic shadow & plush velvet Fresnel rim (NaN-safe).
        vec3 nView = normalize(normal + vec3(1e-5));
        vec3 vDir = normalize(vViewPosition + vec3(1e-5));
        float ndv = clamp(dot(nView, vDir), 0.0, 1.0);
        float fresnel = pow(max(0.0, 1.0 - ndv), uRimPower);

        // Gently shape luminance for Studio Ghibli 3D cel warmth while keeping sunlit tones bright & creamy.
        float lum = dot(gl_FragColor.rgb, vec3(0.299, 0.587, 0.114));
        float celBand = smoothstep(uCelThreshold - uCelSoftness, uCelThreshold + uCelSoftness, lum);
        vec3 deepShadow = mix(gl_FragColor.rgb * 0.94, uShadowTint * max(diffuseColor.rgb, vec3(0.36)) * 1.65, 0.30);
        vec3 litBoost = gl_FragColor.rgb * 1.12;
        gl_FragColor.rgb = mix(deepShadow, litBoost, mix(0.50, 1.0, celBand));

        // Soft velvet plush Fresnel rim highlight
        float rimLit = mix(0.35, 1.0, celBand);
        gl_FragColor.rgb = clamp(gl_FragColor.rgb + uRimColor * fresnel * uRimStrength * rimLit, 0.0, 1.0);

        #include <dithering_fragment>
        `
      );
  };
  mat.customProgramCacheKey = () =>
    `ghibli-${celSoftness.toFixed(2)}-${celThreshold.toFixed(2)}-${rimStrength.toFixed(2)}`;
  return mat;
}

/**
 * Adds a thin, warm-ink inverted-hull outline child mesh (Zelda TotK / Ghibli 3D look).
 */
export function addOutline(mesh, thickness = 0.018, color = 0x2d211b, opacity = 0.92) {
  const geom = mesh.geometry.clone();
  // Smooth-average vertex normals by quantized position so outline never splits at UV seams.
  const pos = geom.attributes.position;
  const norm = geom.attributes.normal;
  if (pos && norm) {
    const map = new Map();
    for (let i = 0; i < pos.count; i++) {
      const k = `${Math.round(pos.getX(i) * 2000)},${Math.round(pos.getY(i) * 2000)},${Math.round(pos.getZ(i) * 2000)}`;
      let acc = map.get(k);
      if (!acc) {
        acc = [0, 0, 0];
        map.set(k, acc);
      }
      acc[0] += norm.getX(i);
      acc[1] += norm.getY(i);
      acc[2] += norm.getZ(i);
    }
    for (let i = 0; i < pos.count; i++) {
      const k = `${Math.round(pos.getX(i) * 2000)},${Math.round(pos.getY(i) * 2000)},${Math.round(pos.getZ(i) * 2000)}`;
      const acc = map.get(k);
      const len = Math.hypot(acc[0], acc[1], acc[2]) || 1.0;
      pos.setXYZ(
        i,
        pos.getX(i) + (acc[0] / len) * thickness,
        pos.getY(i) + (acc[1] / len) * thickness,
        pos.getZ(i) + (acc[2] / len) * thickness
      );
    }
    pos.needsUpdate = true;
  }
  const mat = new THREE.MeshBasicMaterial({
    color,
    side: THREE.BackSide,
    transparent: opacity < 0.999,
    opacity,
    depthWrite: true,
  });
  const outline = new THREE.Mesh(geom, mat);
  outline.castShadow = false;
  outline.receiveShadow = false;
  outline.name = `${mesh.name || 'mesh'}_outline`;
  mesh.add(outline);
  return outline;
}

/* -------------------------------------------------------------------------- */
/*  Sculpted Organic 3D Geometry Builders                                     */
/* -------------------------------------------------------------------------- */

/**
 * Builds a high-res sculpted 3D pear/Totoro body mesh with front-belly
 * protrusion, plush shoulder taper, subtle cheek fullness, and clean front UV
 * coordinates (u=0.5 is front center +Z, v=0 is bottom, v=1 is crown).
 */
export function buildSculptedBodyGeometry({
  height = 1.95,
  radiusFn = null,
  bellyBulge = 0.14,
  backFlatness = 0.08,
  cheekBulge = 0.04,
  furFlare = 0.0,
  radialSegments = 88,
  heightSegments = 68,
} = {}) {
  const rFn =
    radiusFn ||
    ((t) => {
      // t in [0, 1] from bottom to crown
      const base = Math.sin(Math.pow(t, 0.78) * Math.PI);
      const pear = 1.0 + 0.34 * Math.exp(-Math.pow((t - 0.34) / 0.28, 2));
      const dome = 1.0 - 0.12 * Math.exp(-Math.pow((t - 0.86) / 0.18, 2));
      return Math.max(0.002, base * pear * dome * 0.72);
    });

  const positions = [];
  const uvs = [];
  const indices = [];

  for (let iy = 0; iy <= heightSegments; iy++) {
    const v = iy / heightSegments;
    const y = v * height;
    const baseR = rFn(v);
    const bellyBand = Math.exp(-Math.pow((v - 0.38) / 0.27, 2));
    const cheekBand = Math.exp(-Math.pow((v - 0.74) / 0.12, 2));

    for (let ix = 0; ix <= radialSegments; ix++) {
      const u = ix / radialSegments;
      // theta = 0 at -Z (back), PI at +Z (front center -> u = 0.5)
      const theta = u * Math.PI * 2.0 - Math.PI;
      const sinT = Math.sin(theta);
      const cosT = Math.cos(theta);

      // Front is +Z (cosT > 0). Protrude plush belly forward, slightly flatten upper back.
      const frontMask = Math.max(0, cosT);
      const backMask = Math.max(0, -cosT);
      const sideMask = Math.pow(Math.abs(sinT), 1.6);

      let rx = baseR * (1.0 + cheekBulge * cheekBand * sideMask);
      let rz = baseR * (1.0 + bellyBulge * bellyBand * Math.pow(frontMask, 1.3) - backFlatness * backMask);

      if (furFlare > 0) {
        const wave = Math.sin(v * 26.0) * sideMask * Math.sin(v * Math.PI);
        rx += wave * furFlare;
      }

      const x = sinT * rx;
      const z = cosT * rz;
      positions.push(x, y, z);
      uvs.push(u, v);
    }
  }

  const stride = radialSegments + 1;
  for (let iy = 0; iy < heightSegments; iy++) {
    for (let ix = 0; ix < radialSegments; ix++) {
      const a = iy * stride + ix;
      const b = a + 1;
      const c = a + stride;
      const d = c + 1;
      // Outward-facing CCW winding (dx/dtheta cross dy/dv points radially outward)
      indices.push(a, b, d);
      indices.push(a, d, c);
    }
  }

  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geom.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geom.setIndex(indices);
  geom.computeVertexNormals();
  return geom;
}

/**
 * Builds an authentic pinched-base Studio Ghibli Totoro ear (narrow furry stem
 * base that flares smoothly into a plump rounded point, concave slightly on +Z).
 */
export function buildPinchedEarGeometry({
  height = 0.68,
  maxWidth = 0.17,
  depth = 0.11,
  pinch = 0.52,
  tipRound = 0.04,
  radialSegments = 28,
  heightSegments = 26,
} = {}) {
  const positions = [];
  const uvs = [];
  const indices = [];

  for (let iy = 0; iy <= heightSegments; iy++) {
    const v = iy / heightSegments;
    const y = v * height;
    // Pinched base near v=0.06, widest around v=0.38, smooth rounded point at v=1.0
    const stemPinch = 1.0 - (1.0 - pinch) * Math.exp(-Math.pow((v - 0.05) / 0.11, 2));
    const blade = Math.sin(Math.pow(v, 0.62) * Math.PI);
    const tipCap = v > 0.9 ? Math.cos(((v - 0.9) / 0.1) * Math.PI * 0.5) : 1.0;
    const w = Math.max(0.002, maxWidth * (blade * 0.95 + tipRound * (1 - v)) * stemPinch * tipCap);
    const d = Math.max(0.002, depth * (blade * 0.92 + 0.05) * stemPinch * tipCap);
    const curveBack = -Math.sin(v * Math.PI) * 0.025;

    for (let ix = 0; ix <= radialSegments; ix++) {
      const u = ix / radialSegments;
      const theta = u * Math.PI * 2.0;
      const x = Math.cos(theta) * w;
      let z = Math.sin(theta) * d + curveBack;
      // Subtle concave dish on front face (+Z)
      if (Math.sin(theta) > 0 && v > 0.16 && v < 0.84) {
        z -= Math.sin(theta) * d * 0.24 * Math.sin(((v - 0.16) / 0.68) * Math.PI);
      }
      positions.push(x, y, z);
      uvs.push(u, v);
    }
  }

  const stride = radialSegments + 1;
  for (let iy = 0; iy < heightSegments; iy++) {
    for (let ix = 0; ix < radialSegments; ix++) {
      const a = iy * stride + ix;
      const b = a + 1;
      const c = a + stride;
      const d = c + 1;
      indices.push(a, b, d);
      indices.push(a, d, c);
    }
  }

  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geom.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geom.setIndex(indices);
  geom.computeVertexNormals();
  return geom;
}

/**
 * Lofted smooth organic 3D tube along a CatmullRomCurve3 with custom radiusFn(t)
 * and rounded end-caps — ideal for plush arms, whiskers, stems, and tails.
 */
export function buildLoftedTubeGeometry(points, radiusFn, tubularSegments = 24, radialSegments = 18) {
  const curve = new THREE.CatmullRomCurve3(points);
  const frames = curve.computeFrenetFrames(tubularSegments, false);
  const positions = [];
  const uvs = [];
  const indices = [];

  for (let i = 0; i <= tubularSegments; i++) {
    const t = i / tubularSegments;
    const p = curve.getPointAt(t);
    const N = frames.normals[i];
    const B = frames.binormals[i];
    const r = Math.max(0.001, radiusFn(t));

    for (let j = 0; j <= radialSegments; j++) {
      const u = j / radialSegments;
      const phi = u * Math.PI * 2.0;
      const cosP = Math.cos(phi);
      const sinP = Math.sin(phi);
      const vx = p.x + r * (cosP * N.x + sinP * B.x);
      const vy = p.y + r * (cosP * N.y + sinP * B.y);
      const vz = p.z + r * (cosP * N.z + sinP * B.z);
      positions.push(vx, vy, vz);
      uvs.push(u, t);
    }
  }

  const stride = radialSegments + 1;
  for (let i = 0; i < tubularSegments; i++) {
    for (let j = 0; j < radialSegments; j++) {
      const a = i * stride + j;
      const b = a + 1;
      const c = a + stride;
      const d = c + 1;
      // Outward-facing CCW winding around curve tangent
      indices.push(a, d, c);
      indices.push(a, b, d);
    }
  }

  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geom.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geom.setIndex(indices);
  geom.computeVertexNormals();
  return geom;
}

/**
 * Doubly-curved lush Studio Ghibli taro/lotus leaf canopy matching Totoro/1.jpg.
 * Tip extends toward -X (left), rounded notched stem base on +X (right).
 */
export function buildLeafCanopyGeometry({
  length = 1.65,
  width = 0.88,
  arch = 0.24,
  cup = 0.12,
  segU = 40,
  segV = 24,
} = {}) {
  const positions = [];
  const uvs = [];
  const indices = [];

  for (let iu = 0; iu <= segU; iu++) {
    // u=0 is pointed left tip (-X), u=1 is rounded stem base (+X)
    const u = iu / segU;
    const x = (u - 0.52) * length;
    // Asymmetric organic leaf half-width: sharp tip at u=0, full belly at u=0.58, rounded base at u=1
    const halfW = width * 0.5 * Math.pow(Math.sin(Math.pow(u, 0.76) * Math.PI), 0.78);
    // Arching profile along length: droops toward tip and gently curves down at stem base
    const yArch = Math.sin(u * Math.PI) * arch - (1.0 - u) * 0.08;

    for (let iv = 0; iv <= segV; iv++) {
      const v = iv / segV;
      const s = v * 2.0 - 1.0; // -1..1 across leaf width
      const z = s * halfW;
      // Cupped downward toward edges like an umbrella + subtle central vein trough
      const edgeDrop = -(s * s) * cup * (0.4 + 0.6 * Math.sin(u * Math.PI));
      const veinDip = -Math.exp(-Math.abs(s) * 9.0) * 0.018 * Math.sin(u * Math.PI);
      const y = yArch + edgeDrop + veinDip;
      positions.push(x, y, z);
      uvs.push(u, v);
    }
  }

  const stride = segV + 1;
  for (let iu = 0; iu < segU; iu++) {
    for (let iv = 0; iv < segV; iv++) {
      const a = iu * stride + iv;
      const b = a + 1;
      const c = a + stride;
      const d = c + 1;
      indices.push(a, c, d);
      indices.push(a, d, b);
    }
  }

  const geom = new THREE.BufferGeometry();
  geom.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geom.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geom.setIndex(indices);
  geom.computeVertexNormals();
  return geom;
}

export function createLeafTexture(size = 512) {
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');

  // Rich Studio Ghibli sunlit green gradient matching Totoro/1.jpg
  const grad = ctx.createLinearGradient(0, 0, size, size);
  grad.addColorStop(0.0, '#85BE52');
  grad.addColorStop(0.45, '#68A642');
  grad.addColorStop(0.82, '#4A7D30');
  grad.addColorStop(1.0, '#3B6625');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);

  // Soft sunlit highlight patch near tip/top
  const hl = ctx.createRadialGradient(size * 0.36, size * 0.42, 10, size * 0.38, size * 0.45, size * 0.32);
  hl.addColorStop(0, 'rgba(182, 232, 118, 0.55)');
  hl.addColorStop(1, 'rgba(182, 232, 118, 0.0)');
  ctx.fillStyle = hl;
  ctx.fillRect(0, 0, size, size);

  // Midrib vein & subtle lateral leaf veins
  ctx.strokeStyle = 'rgba(42, 74, 24, 0.72)';
  ctx.lineWidth = 7;
  ctx.lineCap = 'round';
  ctx.beginPath();
  ctx.moveTo(size * 0.04, size * 0.5);
  ctx.quadraticCurveTo(size * 0.5, size * 0.48, size * 0.96, size * 0.5);
  ctx.stroke();

  ctx.lineWidth = 3.2;
  ctx.strokeStyle = 'rgba(48, 86, 28, 0.42)';
  for (let i = 1; i <= 5; i++) {
    const startX = size * (0.16 + i * 0.14);
    for (const dir of [-1, 1]) {
      ctx.beginPath();
      ctx.moveTo(startX, size * 0.5);
      ctx.quadraticCurveTo(startX - size * 0.05, size * (0.5 + dir * 0.16), startX - size * 0.13, size * (0.5 + dir * 0.36));
      ctx.stroke();
    }
  }

  // Tiny warm sunlight gleam flecks (as on Totoro/1.jpg)
  ctx.fillStyle = 'rgba(246, 242, 198, 0.72)';
  ctx.beginPath();
  ctx.ellipse(size * 0.31, size * 0.46, 15, 5, -0.25, 0, Math.PI * 2);
  ctx.fill();

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/**
 * Sculpted 3D knotted cloth acorn sack for Chu-Totoro & Chibi-Totoro.
 */
export function buildAcornSackMesh({
  scale = 1.0,
  color = 0xdec29b,
  shadowTint = 0x926e49,
  outlineThickness = 0.016,
  clothBump = null,
} = {}) {
  const group = new THREE.Group();
  const bump = clothBump || createClothBumpTexture(256);

  // Lumpy gathered teardrop sack body
  const pouchGeom = buildSculptedBodyGeometry({
    height: 0.74 * scale,
    radialSegments: 48,
    heightSegments: 36,
    bellyBulge: 0.08,
    backFlatness: 0.04,
    radiusFn: (v) => {
      // Bottom plump acorn weight -> cinched neck near v=0.80 -> flared tied ears v=0.86..1.0
      if (v < 0.78) {
        const u = v / 0.78;
        return Math.max(0.02, Math.sin(Math.pow(u, 0.68) * Math.PI) * 0.34 * scale);
      }
      const neck = 0.075 * scale;
      const flare = Math.sin(((v - 0.78) / 0.22) * Math.PI) * 0.11 * scale;
      return neck + flare;
    },
  });

  // Add subtle cloth pleats around the cinched neck
  const pos = pouchGeom.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const y = pos.getY(i);
    const z = pos.getZ(i);
    const v = y / (0.74 * scale);
    const ang = Math.atan2(z, x);
    const pleat = Math.sin(ang * 7.0) * 0.018 * scale * Math.exp(-Math.pow((v - 0.72) / 0.18, 2));
    const lump = Math.sin(ang * 3.0 + v * 5.0) * 0.012 * scale * Math.sin(v * Math.PI);
    const r = Math.hypot(x, z) || 1;
    pos.setXYZ(i, x + (x / r) * (pleat + lump), y, z + (z / r) * (pleat + lump));
  }
  pouchGeom.computeVertexNormals();

  const sackMat = createGhibliMaterial({
    color,
    shadowTint,
    rimColor: 0xfff5e4,
    rimStrength: 0.22,
    roughness: 0.9,
    sheen: 0.45,
    bumpMap: bump,
    bumpScale: 0.015,
  });

  const pouch = new THREE.Mesh(pouchGeom, sackMat);
  pouch.castShadow = true;
  pouch.receiveShadow = true;
  pouch.position.y = -0.52 * scale;
  addOutline(pouch, outlineThickness, 0x3b2a1e);
  group.add(pouch);

  // Twine tie ring at the cinched neck
  const tieGeom = new THREE.TorusGeometry(0.088 * scale, 0.022 * scale, 12, 24);
  const tieMat = createGhibliMaterial({
    color: 0x9b744b,
    shadowTint: 0x5d4126,
    roughness: 0.92,
  });
  const tie = new THREE.Mesh(tieGeom, tieMat);
  tie.rotation.x = Math.PI * 0.5;
  tie.position.y = 0.055 * scale;
  tie.castShadow = true;
  group.add(tie);

  return group;
}

/**
 * Builds an expressive 3D eyeball + pupil + glossy catchlight + rotatable eyelid
 * assembly that supports smooth blinks, happy crescents, sleepy lids, and pupil look.
 */
export function buildEyeAssembly({
  radius = 0.115,
  scleraColor = 0xfaf6ee,
  pupilColor = 0x1b1513,
  lidColor = 0x7b6e64,
  lidShadow = 0x453534,
  pupilScale = 0.44,
} = {}) {
  const root = new THREE.Group();

  const scleraMat = createGhibliMaterial({
    color: scleraColor,
    shadowTint: 0xcbc2b8,
    rimColor: 0xffffff,
    rimStrength: 0.16,
    celSoftness: 0.28,
    celThreshold: 0.08,
    roughness: 0.32,
    sheen: 0.15,
  });
  const sclera = new THREE.Mesh(new THREE.SphereGeometry(radius, 28, 24), scleraMat);
  sclera.scale.set(1.0, 1.05, 0.72);
  sclera.receiveShadow = true;
  addOutline(sclera, radius * 0.11, 0x2a1f1a);
  root.add(sclera);

  // Pupil pivot rotates on sphere surface for smooth eye gaze
  const pupilPivot = new THREE.Group();
  root.add(pupilPivot);

  const pupilMat = new THREE.MeshStandardMaterial({
    color: pupilColor,
    roughness: 0.18,
    metalness: 0.05,
  });
  const pupil = new THREE.Mesh(new THREE.SphereGeometry(radius * pupilScale, 20, 16), pupilMat);
  pupil.scale.set(1.0, 1.0, 0.45);
  pupil.position.set(0, 0, radius * 0.66);
  pupilPivot.add(pupil);

  // Crisp Studio Ghibli specular catchlight dot
  const glintMat = new THREE.MeshBasicMaterial({ color: 0xffffff });
  const glint = new THREE.Mesh(new THREE.SphereGeometry(radius * pupilScale * 0.34, 12, 10), glintMat);
  glint.position.set(-radius * 0.15, radius * 0.15, radius * 0.82);
  pupilPivot.add(glint);

  // Upper eyelid dome (rotates down from open -> half-sleep -> fully shut)
  const lidMat = createGhibliMaterial({
    color: lidColor,
    shadowTint: lidShadow,
    roughness: 0.85,
    sheen: 0.55,
  });
  const upperLid = new THREE.Mesh(
    new THREE.SphereGeometry(radius * 1.11, 24, 16, 0, Math.PI * 2, 0, Math.PI * 0.54),
    lidMat
  );
  upperLid.scale.set(1.02, 1.06, 0.78);
  upperLid.rotation.x = -Math.PI * 0.58; // tucked open behind top
  upperLid.visible = false;
  root.add(upperLid);

  // Curved happy/sleep lash line shown when shut or smiling
  const lashGeom = buildLoftedTubeGeometry(
    [
      new THREE.Vector3(-radius * 0.95, 0, radius * 0.72),
      new THREE.Vector3(0, radius * 0.36, radius * 0.84),
      new THREE.Vector3(radius * 0.95, 0, radius * 0.72),
    ],
    () => radius * 0.11,
    14,
    8
  );
  const lash = new THREE.Mesh(lashGeom, new THREE.MeshBasicMaterial({ color: 0x261c17 }));
  lash.visible = false;
  root.add(lash);

  return {
    root,
    sclera,
    pupilPivot,
    upperLid,
    lash,
    setExpression({ lookX = 0, lookY = 0, blink = 0, mode = 'open' } = {}) {
      pupilPivot.rotation.y = lookX * 0.42;
      pupilPivot.rotation.x = -lookY * 0.36;
      if (mode === 'happy' || mode === 'yawn') {
        sclera.visible = false;
        pupilPivot.visible = false;
        upperLid.visible = false;
        lash.visible = true;
        lash.scale.set(1.08, 1.15, 1.0);
        lash.position.set(0, -radius * 0.1, 0);
      } else if (mode === 'sleep') {
        sclera.visible = false;
        pupilPivot.visible = false;
        upperLid.visible = false;
        lash.visible = true;
        lash.scale.set(1.05, -0.85, 1.0);
        lash.position.set(0, radius * 0.08, 0);
      } else if (mode === 'half_sleep') {
        sclera.visible = true;
        pupilPivot.visible = true;
        upperLid.visible = true;
        upperLid.rotation.x = -0.18;
        lash.visible = false;
      } else {
        sclera.visible = true;
        pupilPivot.visible = blink < 0.85;
        if (blink > 0.08) {
          upperLid.visible = true;
          upperLid.rotation.x = -Math.PI * 0.56 + blink * (Math.PI * 0.56);
        } else {
          upperLid.visible = false;
        }
        lash.visible = blink >= 0.85;
        if (lash.visible) {
          lash.scale.set(1.0, -0.7, 1.0);
          lash.position.set(0, 0, 0);
        }
        const s = mode === 'wonder' ? 1.15 : 1.0;
        sclera.scale.set(s, s * 1.05, 0.72 * s);
      }
    },
  };
}

/* -------------------------------------------------------------------------- */
/*  3D Studio Scene, Studio Ghibli 3-Point + Soft Shadow Rig & Batch Capture  */
/* -------------------------------------------------------------------------- */

export function createStudio({ width = 512, height = 512, fov = 26, orthoSize = null } = {}) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  document.body.appendChild(canvas);

  const renderer = new THREE.WebGLRenderer({
    canvas,
    alpha: true,
    antialias: true,
    preserveDrawingBuffer: true,
    powerPreference: 'high-performance',
  });
  renderer.setSize(width, height, false);
  renderer.setPixelRatio(1);
  renderer.setClearColor(0x000000, 0);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.12;

  const scene = new THREE.Scene();

  let camera;
  if (orthoSize !== null) {
    const aspect = width / height;
    const h = orthoSize * 0.5;
    camera = new THREE.OrthographicCamera(-h * aspect, h * aspect, h, -h, 0.1, 40);
  } else {
    camera = new THREE.PerspectiveCamera(fov, width / height, 0.1, 40);
  }
  camera.position.set(0, 1.25, 7.6);
  camera.lookAt(0, 1.12, 0);

  // 1. Warm golden key sunlight from upper-right-front (recreates Totoro/1.jpg shadow angle!)
  const keyLight = new THREE.DirectionalLight(0xfff1dc, 2.35);
  keyLight.position.set(3.2, 5.4, 3.8);
  keyLight.castShadow = true;
  keyLight.shadow.mapSize.set(2048, 2048);
  keyLight.shadow.camera.near = 0.5;
  keyLight.shadow.camera.far = 16;
  keyLight.shadow.camera.left = -2.8;
  keyLight.shadow.camera.right = 2.8;
  keyLight.shadow.camera.top = 3.6;
  keyLight.shadow.camera.bottom = -1.6;
  keyLight.shadow.bias = -0.0006;
  keyLight.shadow.normalBias = 0.025;
  scene.add(keyLight);

  // 2. Soft cool-lavender sky hemisphere fill + warm creamy ground bounce
  const hemi = new THREE.HemisphereLight(0xe6f0ff, 0xc4a892, 1.32);
  scene.add(hemi);

  // 3. Soft warm rim/back kicker + gentle front fill to keep faces & bellies luminous
  const rimLight = new THREE.DirectionalLight(0xffe7c4, 0.85);
  rimLight.position.set(-3.4, 2.8, -3.2);
  scene.add(rimLight);

  const frontFill = new THREE.DirectionalLight(0xfff4e8, 0.42);
  frontFill.position.set(-1.6, 0.8, 4.5);
  scene.add(frontFill);

  return {
    canvas,
    renderer,
    scene,
    camera,
    keyLight,
    renderDataURL() {
      renderer.render(scene, camera);
      return canvas.toDataURL('image/png');
    },
  };
}

/**
 * Sends a captured PNG dataURL back to the local render_3d.py server.
 */
export async function uploadFrame(name, dataURL) {
  const res = await fetch('/frame', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, dataURL }),
  });
  if (!res.ok) {
    throw new Error(`uploadFrame failed for ${name}: ${res.status}`);
  }
}

export async function signalDone(meta = {}) {
  await fetch('/done', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(meta),
  });
}

export async function signalError(error) {
  await fetch('/error', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ error: String(error && error.stack ? error.stack : error) }),
  });
}
