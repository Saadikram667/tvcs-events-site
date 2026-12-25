export interface Me {
  username: string;
  roles: string[];
  is_superuser: boolean;
  permissions: Record<string, boolean>;
}

export interface StaffEvent {
  id: number;
  name: string;
  category: string;
  venue: string;
  starts_at: string;
  registration_opens_at: string;
  registration_closes_at: string;
  capacity: number;
  seats_taken: number;
  seats_left: number;
  state: string;
  theme: number;
  about: string;
  published: boolean;
  waitlist_count: number;
  waitlist_capacity: number;
  checked_in_count: number;
  requires_checkin: boolean;
  requires_feedback: boolean;
  /** The three independent switches (docs/API.md "Wave 3"). `state` is 'off' while registration is off. */
  registration_enabled: boolean;
  feedback_enabled: boolean;
  certificates_enabled: boolean;
  is_past?: boolean;
  cover_id?: number | null;
  cover?: { url: string; focus_x: number; focus_y: number } | null;
}

export interface Page<T> {
  results: T[];
  page: number;
  page_size: number;
  total: number;
  pages: number;
}

export interface Ctx {
  me: Me;
  /** Permission check for hiding UI. The server still enforces every action. */
  can(codename: string): boolean;
  tz: string;
  demo: boolean;
  events: StaffEvent[];
  /** Event the user last picked (shared between tabs), or preset by the opener. */
  eventId: number | null;
  refreshEvents(): Promise<void>;
  goto(tab: TabId): void;
}

/** Sections in sidebar order: Overview, Events, Past Events & Media, Registrations & Attendance, Our Team, Team Memories, Event Ideas, Feedback, Certificates, Site Settings. */
export type TabId = 'ov' | 'ev' | 'pm' | 'rg' | 'tm' | 'mm' | 'id' | 'fb' | 'ct' | 'se';

export const THEMES = ['Terminal Mint', 'Synthwave', 'Solar Flare', 'Deep Ocean', 'Crimson Core', 'Violet Pulse', 'Lime Compile', 'Arctic Ice'];

export interface TabModule {
  (body: HTMLElement, ctx: Ctx, alive: () => boolean): Promise<void> | void;
}

export const noAccess = (what: string): HTMLElement => {
  const p = document.createElement('p');
  p.className = 'note';
  p.textContent = `Your role cannot ${what}.`;
  return p;
};
