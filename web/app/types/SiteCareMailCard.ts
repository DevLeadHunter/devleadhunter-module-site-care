/** `label` is « Relance » over a follow-up; `failureMessage` replaces the text when the email could not be written. */
export type SiteCareMailCardProps = {
  label: string | null
  recipientEmail: string
  subject: string
  body: string
  isWrittenByModel: boolean
  isWriting: boolean
  failureMessage: string | null
  isFeedbackOpen: boolean
  feedbackFieldId: string
}

export type SiteCareMailCardEmits = {
  rewrite: []
}
