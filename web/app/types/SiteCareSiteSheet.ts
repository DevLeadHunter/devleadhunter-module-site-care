import type { SiteCareBackDestination } from './SiteCareBackLink'
import type { SiteCareSiteDetail } from './SiteCareSite'

/** `ownSectionPath` is the list the sheet sits under, so « back » never leads to another site's sheet. */
export type SiteCareSiteSheetProps = {
  siteId: number | null
  defaultBackDestination: SiteCareBackDestination
  ownSectionPath: string
}

/** What the sheet shows: what was seen or sent, the email being read, what it became, or that the site is gone. */
export type SiteCareSiteSheetStep = 'finding' | 'mail' | 'outcome' | 'removed'

export type SiteCareSiteSheetAction =
  | 'cancel-scheduled-message'
  | 'cancel-scheduled-follow-up'
  | 'find-email'
  | 'save-email'
  | 'recheck'
  | 'start-care-plan'
  | 'stop-care-plan'
  | 'remove'

export type SiteCareSiteSheetActionOutcome = {
  updatedSite: SiteCareSiteDetail | null
  failureMessage: string | null
}

/** The one action at the bottom of the sheet; `pendingAction` names the call whose wait it shows, null without one. */
export type SiteCareSiteSheetMainAction = {
  label: string
  isSecondary: boolean
  pendingAction: SiteCareSiteSheetAction | null
  run: () => void | Promise<void>
}
