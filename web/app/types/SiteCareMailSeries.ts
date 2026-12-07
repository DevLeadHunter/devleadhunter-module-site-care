import type { ComputedRef, Ref } from 'vue'
import type { SiteCareMailKind } from './SiteCareSite'
import type { SiteCareSiteRow } from './SiteCareSiteLists'

export type SiteCareSeriesMailStatus = 'waiting' | 'writing' | 'ready' | 'validated' | 'skipped' | 'failed'

/** One site's email in a series, as the AI writes it and the owner decides on it. */
export type SiteCareSeriesMail = {
  siteId: number
  businessName: string
  fact: string
  recipientEmail: string
  subject: string
  body: string
  isWrittenByModel: boolean
  status: SiteCareSeriesMailStatus
  failureMessage: string | null
  sendRefusal: string | null
}

export type SiteCareMailSeriesPhase = 'review' | 'send' | 'sending' | 'done'

/** What a send did: how many emails left or were planned, and the time they were planned for, null when sent now. */
export type SiteCareMailSeriesOutcome = {
  sentCount: number
  scheduledLabel: string | null
}

/** A series of emails, kept while the app lives so leaving its page for another one loses no decision. */
export type SiteCareMailSeriesState = {
  batchKey: string
  mailKind: SiteCareMailKind
  mails: SiteCareSeriesMail[]
  currentIndex: number
  phase: SiteCareMailSeriesPhase
  isFeedbackOpen: boolean
  feedbackDraft: string
  outcome: SiteCareMailSeriesOutcome | null
}

export type UseSiteCareMailSeriesReturn = {
  series: Ref<SiteCareMailSeriesState>
  currentMail: ComputedRef<SiteCareSeriesMail | null>
  validatedMails: ComputedRef<SiteCareSeriesMail[]>
  refusedMails: ComputedRef<SiteCareSeriesMail[]>
  isCurrentMailReady: ComputedRef<boolean>
  startSeries: (rows: SiteCareSiteRow[], mailKind: SiteCareMailKind) => void
  validateCurrentMail: () => void
  skipCurrentMail: () => void
  toggleFeedback: () => void
  rewriteCurrentMail: () => Promise<void>
  retryCurrentMail: () => Promise<void>
  reviewMailsAgain: () => void
  sendValidatedMails: (sendAt: string | null) => Promise<SiteCareMailSeriesOutcome>
  stopWritings: () => void
}

export type SiteCareMailSeriesProps = {
  loadBatch: () => Promise<SiteCareSiteRow[]>
  stateKey: string
  isStartedFromAssistant: boolean
}

export type SiteCareMailSeriesBatchStatus = 'loading' | 'loaded' | 'failed'

export type SiteCareMailSeriesFinishDestination = {
  to: string
  label: string
  shouldGoBackInHistory: boolean
}
