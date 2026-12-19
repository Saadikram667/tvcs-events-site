/**
 * Loader for the 3D hero chip. The page works with the flat chip drawing and flat code card first; once the
 * browser is idle (and the user has not asked to save data, and WebGL exists) the scene chunk, which holds
 * three.js r128, is fetched with a dynamic import and takes over. Any failure leaves the flat hero in place.
 */
import type { EffectOptions } from './codecard';
import type { ChipScene } from './chip3d-scene';

export interface Chip3D {
  syncPause(): void;
  /** Redraw one still frame (theme change while motion is off). */
  redraw(): void;
  destroy(): void;
}

function saveData(): boolean {
  const c = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
  return !!(c && c.saveData);
}

/** Cheap probe so devices without WebGL never download the three.js chunk. */
function webglAvailable(): boolean {
  try {
    const c = document.createElement('canvas');
    const gl = (c.getContext('webgl2') || c.getContext('webgl')) as WebGLRenderingContext | WebGL2RenderingContext | null;
    if (!gl) return false;
    gl.getExtension('WEBGL_lose_context')?.loseContext();
    return true;
  } catch { return false; }
}

export function initChip3D(opts: EffectOptions): Chip3D {
  let scene: ChipScene | null = null, destroyed = false, idleId = 0, idleIsTimer = false;

  function load(): void {
    if (destroyed || saveData() || !document.querySelector('#scene') || !webglAvailable()) return;
    import('./chip3d-scene').then((m) => {
      if (!destroyed) scene = m.createChipScene(opts);
    }).catch(() => { /* stays on the flat 3D-look hero */ });
  }
  function whenIdle(f: () => void): void {
    if (typeof requestIdleCallback === 'function') idleId = requestIdleCallback(f, { timeout: 2500 });
    else { idleIsTimer = true; idleId = setTimeout(f, 800) as unknown as number; } // Safari has no requestIdleCallback
  }
  const onLoad = (): void => whenIdle(load);
  if (document.readyState === 'complete') onLoad(); else addEventListener('load', onLoad, { once: true });

  return {
    syncPause() { scene?.syncPause(); },
    redraw() { scene?.redraw(); },
    destroy() {
      destroyed = true;
      removeEventListener('load', onLoad);
      if (idleId) { if (idleIsTimer) clearTimeout(idleId); else cancelIdleCallback(idleId); }
      scene?.destroy(); scene = null;
    },
  };
}
