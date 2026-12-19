// Entry point. The public site: server data (events, media, testimonials) through frontend/ts/api/client.ts,
// one module per page, the approved prototype CSS and effects. No legacy prototype script remains.
// Self-hosted fonts (same families and weights the Google Fonts link served; font-display: swap).
import '@fontsource/geist/400.css';
import '@fontsource/geist/500.css';
import '@fontsource/geist/600.css';
import '@fontsource/geist-mono/400.css';
import '@fontsource/geist-mono/500.css';
import '@fontsource/playfair-display/500-italic.css';
import '../styles/wrapper.css';
import '../styles/main.css';
// One stylesheet per feature area, so parallel work never edits the same file. They load after main.css and win ties.
import '../styles/shell.css';
import '../styles/home.css';
import '../styles/past.css';
import '../styles/team.css';
import '../styles/forms.css';
import { initCertificates } from './pages/certificates';
import { initEventPage } from './pages/eventpage';
import { initFeedback } from './pages/feedback';
import { initMemories, loadTeam } from './pages/memories';
import { initPast } from './pages/past';
import { initRegister } from './pages/register';
import { initReviews } from './pages/reviews';
import { initUpcoming } from './pages/upcoming';
import { initRouter, route, afterRoute } from './lib/router';
import { initState, onFirstLoad, tick } from './lib/state';
import { initStaff } from './lib/staff';
import { buildChipSvg, initCountUp, initFooter, initMenu, initPointerEffects, initReveal, initScroll, initThemeAndEffects } from './lib/ui';
import { updateCur } from './pages/upcoming';
// Admin overlay (organisers): opens from #admb, #mm-manage, [data-evadd] and the 'tvcs:open-admin' event.
import { initAdmin } from './admin';

buildChipSvg();
initThemeAndEffects();
initReveal(); initCountUp(); initScroll(); initPointerEffects(); initMenu(); initFooter();
initRouter();
initUpcoming(); initPast(); initEventPage(); initRegister(); initFeedback(); initCertificates(); initMemories();
void initReviews();
afterRoute((i) => { updateCur(); if (i.page === 'memories') void loadTeam(); });
// A deep link such as #event-3 arrives before the events: route again once they are here.
const safeHash = (): string => { try { return decodeURIComponent(location.hash); } catch { return location.hash; } }; // "#%65vent-3" is still a deep link
onFirstLoad(() => { if (/^#event-\d/.test(safeHash())) route(); }); // routing again would scroll a visitor who has already moved
void initStaff(); // decides which organiser-only controls are shown; the server still enforces every action
initState();
tick(true);
route();
initAdmin();
