/**
 * Visual effects entry point. prototype.js owns the state (`paused`, admin panel open) and passes getters.
 *
 * Contract with the caller:
 *  - call `initEffects` once, after the DOM exists;
 *  - call `syncPause()` after `paused` changes (and once at start-up, which starts the animation loops);
 *  - call `rebuild()` after the light/dark theme changes.
 */
import { initBoard } from './board';
import { initChip3D } from './chip3d';
import { initCodeCard } from './codecard';
import type { EffectOptions } from './codecard';

export type { EffectOptions };
export interface Effects { rebuild(): void; syncPause(): void; destroy(): void }

export function initEffects(opts: EffectOptions): Effects {
  const board = initBoard(opts), card = initCodeCard(opts), chip = initChip3D(opts);
  return {
    rebuild() { board.rebuild(); chip.redraw(); },
    syncPause() { board.syncPause(); chip.syncPause(); },
    destroy() { board.destroy(); card.destroy(); chip.destroy(); },
  };
}
