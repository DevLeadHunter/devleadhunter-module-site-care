import type { SiteCareSiteRow } from './SiteCareSiteLists'

export type SiteCareHomePillTone = 'neutral' | 'green'

export type SiteCareHomePill = {
  label: string
  tone: SiteCareHomePillTone
}

export type SiteCareHomeBlockKey = 'hacked' | 'outdated' | 'contacted' | 'care'

/** One block of the home page; `writing_label` is the button that writes its most recent sites in a row. */
export type SiteCareHomeBlock = {
  key: SiteCareHomeBlockKey
  label: string
  count_label: string
  pill: SiteCareHomePill | null
  rows: SiteCareSiteRow[]
  writing_label: string | null
}

/** The page a home block opens, and the pages of its lines and of its writing button. */
export type SiteCareHomeBlockLinks = {
  to: string
  rowPathPrefix: string
  writingTo: string | null
}

export type SiteCareHomeBlockProps = {
  block: SiteCareHomeBlock
}
