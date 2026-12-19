/** "What members say": only quotes that organisers approved (GET /testimonials/). Hidden when there are none. Never fed from feedback. */
import { get } from '../api/client';
import { $, html, setHtml } from '../lib/dom';

interface Testimonial { quote: string; attribution: string; rating: number | null }

export async function initReviews(): Promise<void> {
  const wrap = $('#rvm-wrap');
  wrap.dataset['empty'] = '1';
  try {
    const d = await get<{ testimonials: Testimonial[] }>('testimonials/');
    const list = (d.testimonials || []).filter((t) => t && typeof t.quote === 'string' && t.quote).slice(0, 8);
    if (!list.length) return;
    const stars = (n: number | null) => (n && n >= 1 && n <= 5 ? html`<div class="s" aria-label="${n} out of 5 stars">${'★'.repeat(n) + '☆'.repeat(5 - n)}</div>` : '');
    const h = html`${list.map((t) => html`<figure class="rc">${stars(t.rating)}<p>${t.quote}</p><small>${t.attribution || 'A student'}</small></figure>`)}`;
    setHtml($('#rvt'), html`${h}<div aria-hidden="true" style="display:contents">${h}</div>`);
    wrap.dataset['empty'] = '';
  } catch { /* the strip stays hidden */ }
}
