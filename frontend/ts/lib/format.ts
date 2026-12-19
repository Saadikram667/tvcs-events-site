import { pad } from './dom';

export function dur(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000)), d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return (d ? d + 'd ' : '') + pad(h) + 'h ' + pad(m) + 'm ' + pad(s % 60) + 's';
}
export function durMin(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000)), d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return (d ? d + 'd ' : '') + pad(h) + 'h ' + pad(m) + 'm';
}
export const fd = (ms: number): string => new Date(ms).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
export const fday = (ms: number): string => new Date(ms).toLocaleDateString([], { dateStyle: 'medium' });
/** "YYYY-MM-DD" (server date, no time zone) shown as a local date without shifting the day. */
export function fisoDay(d: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(d);
  return m ? fday(new Date(+m[1]!, +m[2]! - 1, +m[3]!).getTime()) : '';
}
