import type { NotificationCaseScreenshots } from '~/services/notificationsService'
import type { SiteCareSiteDetail } from './SiteCareSite'

export type SiteCareFindingCardProps = {
  site: SiteCareSiteDetail
  isRechecking: boolean
  isActionPending: boolean
  screenshots: NotificationCaseScreenshots | null
}

export type SiteCareFindingCardEmits = {
  recheck: []
}
