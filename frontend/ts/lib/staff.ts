/**
 * Is the visitor signed-in staff? One request to GET /api/v1/staff/me/ (401/403 for everyone else).
 * This only decides what to SHOW: every staff action is still checked by the server.
 * Public pages call `onStaff(fn)` for admin-only controls; `<html data-staff>` is set for CSS (`[data-staff] .x`).
 */
import { get } from '../api/client';

export interface StaffInfo { username: string; roles: string[]; is_superuser: boolean; permissions: Record<string, boolean> }

let info: StaffInfo | null = null;
let settled = false;
const listeners: Array<(s: StaffInfo | null) => void> = [];

export const staffInfo = (): StaffInfo | null => info;
export const isStaff = (): boolean => info !== null;
/** Runs now if the answer is known, and again whenever it changes. */
export function onStaff(fn: (s: StaffInfo | null) => void): void {
  listeners.push(fn);
  if (settled) fn(info);
}

export async function initStaff(): Promise<void> {
  try {
    // viewer/ answers 200 for everyone, so a visitor's console shows no 401; staff/me/ is asked only for staff.
    const v = await get<{ staff: boolean }>('viewer/');
    const me = v && v.staff === true ? await get<StaffInfo>('staff/me/') : null;
    info = me && typeof me.username === 'string' ? me : null;
  } catch {
    info = null;
  }
  settled = true;
  document.documentElement.toggleAttribute('data-staff', info !== null);
  listeners.forEach((fn) => fn(info));
}
