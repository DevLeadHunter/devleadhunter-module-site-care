export type SiteCareEmailEditorCardProps = {
  recipientLabel: string
  signatureName: string | null
  isWrittenByModel: boolean
  isDrafting: boolean
  hasWritingStarted: boolean
  isSending: boolean
  draftFailureMessage: string
  pageUrl: string | null
}

export type SiteCareEmailEditorCardEmits = {
  rewrite: []
}
