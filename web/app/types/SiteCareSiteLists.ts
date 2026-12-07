import type { SiteCareHomeBlock } from './SiteCareHomeBlock'

/** One line of a list, the same on every screen: the business, and one fact under it. */
export type SiteCareSiteRow = {
  id: number
  business_name: string
  fact: string
}

/** A line of « À contacter »; `day_label` is the day the site was found, the title of its group. */
export type SiteCareFoundSiteRow = SiteCareSiteRow & {
  day_label: string
}

/** Answer of `GET /site-care/home`; `night_note` is said only when the search of the night broke. */
export type SiteCareHome = {
  night_note: string | null
  blocks: SiteCareHomeBlock[]
}

/** A choice of the selector of « À contacter »: its value, and its label with its count. */
export type SiteCareIssueOption = {
  key: string
  label: string
}

/** Answer of `GET /site-care/to-contact`: one page of rows, with the choices of the selector and their counts. */
export type SiteCareToContact = {
  issue: string
  main_issues: SiteCareIssueOption[]
  precise_issues_label: string
  precise_issues: SiteCareIssueOption[]
  matching_count: number
  writing_label: string | null
  empty_label: string | null
  rows: SiteCareFoundSiteRow[]
}

/** Query of `GET /site-care/to-contact`; null words are left out of the request. */
export type SiteCareToContactQuery = {
  issue: string
  q: string | null
  limit: number
  offset: number
}

/** The list of « À contacter » kept between visits, with the choices its rows were read for. */
export type SiteCareToContactKeptList = {
  issue: string
  searchedWords: string
  toContact: SiteCareToContact | null
  rows: SiteCareFoundSiteRow[]
}

/** The rows of « À contacter » found the same day, under that day's name. */
export type SiteCareFoundDay = {
  label: string
  rows: SiteCareFoundSiteRow[]
}

/** Answer of the two `writing-batch` routes: the sites whose emails are written in a row, in reading order. */
export type SiteCareWritingBatch = {
  rows: SiteCareSiteRow[]
}

export type SiteCareContactedGroupKey = 'replied' | 'scheduled' | 'opened' | 'unopened' | 'bounced'

/** The contacted sites that stand at the same point; `shown_count` lines show before `more_label` is touched. */
export type SiteCareContactedGroup = {
  key: SiteCareContactedGroupKey
  label: string
  rows: SiteCareSiteRow[]
  shown_count: number
  more_label: string | null
}

/** Answer of `GET /site-care/contacted`. */
export type SiteCareContacted = {
  groups: SiteCareContactedGroup[]
  empty_label: string | null
}
