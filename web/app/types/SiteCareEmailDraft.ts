/** Who a site's first email goes to, sent before its first words. */
export type SiteCareEmailDraftRecipient = {
  recipient_email: string
  recipient_name: string
  signature_name: string | null
}

/** The email as the AI has written it so far. */
export type SiteCareEmailDraftProgress = {
  subject: string
  body: string
}

/** The email once written and checked; `is_written_by_model` is false when the module's own message stands in. */
export type SiteCareEmailDraft = {
  subject: string
  body: string
  is_written_by_model: boolean
  signature_name: string | null
}

export type SiteCareEmailDraftFailure = {
  detail: string
}

/** The email the owner did not keep, with what he did not like, for the AI to write another one. */
export type SiteCareEmailDraftRewrite = {
  feedback: string
  previous_subject: string
  previous_body: string
}

/** A new email asked in place of the one kept for the site. */
export type SiteCareEmailDraftRenewal = {
  rewrite: true
}

export type SiteCareEmailDraftListeners = {
  onRecipient: (recipient: SiteCareEmailDraftRecipient) => void
  onProgress: (progress: SiteCareEmailDraftProgress) => void
  onDraft: (draft: SiteCareEmailDraft) => void
}
