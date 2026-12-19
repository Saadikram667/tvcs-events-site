/** Admin > Team Memories: the team gallery (photos and clips with no event). An event's own photos are managed in Past Events & Media.
 *  Only Team, Behind the scenes and Certificates & awards files are listed: event covers, site media and profile photos never appear here. */
import { h } from '../dom';
import type { TabModule } from '../types';
import { mayTry, mediaManager } from '../ui2';

export const memories: TabModule = (body, ctx, alive) => {
  body.append(
    h('p', { class: 'note', text: 'Team photos and clips shown on the Memories page, in three groups: Team, Behind the scenes, and Certificates & awards. Photos and videos for one event are added under Past Events & Media.' }),
    mediaManager({ eventId: null, chooseGroup: true, alive, empty: 'No team memories uploaded yet.', canUpload: mayTry(ctx, 'manage_media') }));
};
