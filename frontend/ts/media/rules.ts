/** Pure upload rules for site background media. No imports and erasable syntax only, so `node --test` can run them (tests/unit). */

/** The five-second rule applies only to the homepage panel backgrounds. */
export const MAX_BG_SECONDS = 5;
/** The server cannot measure a clip, so 8 MB stands in for "about 5 seconds" there (media_rules.SITE_VIDEO_MAX). */
export const SITE_VIDEO_MAX_BYTES = 8 * 1048576;

/** True for a real, positive length of at most 5 seconds (0.1 s of slack: a "5 s" clip often reports 5.04). */
export function videoDurationOk(seconds: number, max: number = MAX_BG_SECONDS): boolean {
  return Number.isFinite(seconds) && seconds > 0 && seconds <= max + 0.1;
}

/** '' when a background clip is acceptable, otherwise the sentence to show. `seconds` is null when the length could not be read. */
export function backgroundVideoProblem(file: { size: number }, seconds: number | null): string {
  if (file.size > SITE_VIDEO_MAX_BYTES) return 'A background clip must be 8 MB or smaller.';
  if (seconds === null) return 'Could not read the length of that video. Use an MP4 or WebM clip of 5 seconds or less.';
  if (!videoDurationOk(seconds)) return `That clip is ${seconds.toFixed(1)} seconds long. Background clips can be at most ${MAX_BG_SECONDS} seconds.`;
  return '';
}
