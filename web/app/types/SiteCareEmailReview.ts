import type { NotificationEmailSendTime } from '~/services/notificationsService'
import type { ModuleAssistantEmailReview } from '~/types/ModuleAssistant'

export type SiteCareEmailReviewProps = {
  emailReview: ModuleAssistantEmailReview
  exchangeId: number
}

export type SiteCareReviewedEmailStatus = 'waiting' | 'writing' | 'ready' | 'validated' | 'skipped' | 'failed'

export type SiteCareReviewedEmailStatusIcon = {
  name: string
  colorClass: string
}

/** What happened to a validated email once the owner sent the batch. */
export type SiteCareReviewedEmailSendOutcome = {
  hasLeft: boolean
  sentence: string
}

/** One site's email in the review, as the AI writes it and the owner decides on it. */
export type SiteCareReviewedEmail = {
  siteId: number
  recipientEmail: string
  recipientName: string
  signatureName: string | null
  subject: string
  body: string
  status: SiteCareReviewedEmailStatus
  failureMessage: string | null
  sendOutcome: SiteCareReviewedEmailSendOutcome | null
}

export type SiteCareEmailReviewStep =
  | 'reviewing'
  | 'confirming'
  | 'checking-time'
  | 'choosing-time'
  | 'sending'
  | 'done'
  | 'postponed'

/** The whole review, kept while the conversation lives so leaving the page for a site's sheet loses nothing. */
export type SiteCareEmailReviewState = {
  emails: SiteCareReviewedEmail[]
  step: SiteCareEmailReviewStep
  selectedSiteId: number | null
  isAskingFeedback: boolean
  feedbackDraft: string
  sendTimeProposal: NotificationEmailSendTime | null
  plannedSendAt: string | null
}
