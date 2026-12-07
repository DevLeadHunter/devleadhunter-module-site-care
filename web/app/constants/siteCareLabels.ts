import type { SiteCareLeadKind, SiteCareTone } from '../types/SiteCareSite'

export const SITE_CARE_ISSUE_KIND_ICONS: Record<SiteCareLeadKind, string> = {
  hack: 'i-lucide-shield-alert',
  security: 'i-lucide-lock',
  risk: 'i-lucide-triangle-alert',
  late: 'i-lucide-refresh-cw',
  mail: 'i-lucide-mail',
  mobile: 'i-lucide-smartphone',
  contact: 'i-lucide-phone',
  dated: 'i-lucide-calendar',
  google: 'i-lucide-search',
  ok: 'i-lucide-check',
  review: 'i-lucide-circle-help',
}

export const SITE_CARE_TONE_CLASSES: Record<SiteCareTone, string> = {
  red: 'bg-[var(--app-red-soft)] text-[var(--app-red)]',
  amber: 'bg-[var(--app-accent-soft)] text-[var(--app-accent-ink)]',
  green: 'bg-[var(--app-green-soft)] text-[var(--app-green)]',
  violet: 'bg-[var(--app-violet-soft)] text-[var(--app-violet)]',
  ink: 'bg-[var(--app-ink)] text-[var(--app-bg)]',
  neutral: 'bg-[var(--app-surface-2)] text-[var(--app-ink-soft)]',
}
