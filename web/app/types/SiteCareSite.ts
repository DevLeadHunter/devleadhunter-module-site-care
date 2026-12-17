export type SiteCareIssueKind =
  | 'hack'
  | 'security'
  | 'risk'
  | 'late'
  | 'mail'
  | 'mobile'
  | 'contact'
  | 'dated'
  | 'google'

/** What the tag of a row names: a type of issue, « nothing to report » (`ok`) or « site to look at again » (`review`). */
export type SiteCareLeadKind = SiteCareIssueKind | 'ok' | 'review'

export type SiteCareTone = 'red' | 'amber' | 'green' | 'neutral' | 'ink' | 'violet'

export type SiteCareSiteTab = 'to_write' | 'written' | 'no_email' | 'nothing' | 'review' | 'all'

export type SiteCareSiteStateKey =
  | 'to_write'
  | 'no_email'
  | 'written'
  | 'replied'
  | 'care'
  | 'nothing'
  | 'review'
  | 'do_not_contact'

export type SiteCarePointKey =
  | 'https'
  | 'php'
  | 'cms'
  | 'hacked'
  | 'contact_mail'
  | 'spf'
  | 'dmarc'
  | 'google_phone'
  | 'tel_link'
  | 'year'
  | 'mobile'
  | 'search'

export type SiteCareSiteLead = {
  kind: SiteCareLeadKind
  kind_label: string
  tone: SiteCareTone
  tech: string | null
  sentence: string
}

export type SiteCareSiteState = {
  key: SiteCareSiteStateKey
  label: string
  tone: SiteCareTone
}

/** One site as an assistant's card shows it; `price_label` is the price the message names, null when there is nothing to write. */
export type SiteCareSiteListItem = {
  id: number
  business_name: string
  trade_label: string
  city: string | null
  country: string
  domain: string
  website: string
  email: string | null
  tab: SiteCareSiteTab
  state: SiteCareSiteState
  lead: SiteCareSiteLead
  also: string | null
  price_label: string | null
  checked_at: string
}

export type SiteCareSitePoint = {
  key: SiteCarePointKey
  kind: SiteCareIssueKind
  kind_label: string
  tone: SiteCareTone
  tech: string | null
  fact: string
}

export type SiteCareOfferLine = {
  label: string
  price_label: string
}

/** What proves the point that leads the sheet: the links a hacked page hides, how to check it oneself. */
export type SiteCareEvidence = {
  title: string
  items: string[]
}

export type SiteCareMessage = {
  subject: string
  paragraphs: string[]
  paragraphs_with_link: string[]
}

export type SiteCareSentMessage = {
  kind: string
  kind_label: string
  subject: string
  sent_at: string
  status_label: string
}

export type SiteCareSiteCarePlan = {
  id: number
  monthly_price_cents: number
  started_at: string
}

export type SiteCareSiteStage = 'to_contact' | 'scheduled' | 'contacted' | 'other'

export type SiteCareTimelineStepState = 'done' | 'bad' | 'waiting'

/** One step of what became of a site's emails; `bad` when the address refused the email. */
export type SiteCareTimelineStep = {
  label: string
  when_label: string | null
  state: SiteCareTimelineStepState
}

export type SiteCareMailKind = 'first' | 'followup'

/** An email of a site as it left or as it waits for its time; `label` is « Relance » over a follow-up. */
export type SiteCareSheetMail = {
  kind: SiteCareMailKind
  label: string | null
  recipient_email: string
  subject: string
  body: string
}

/** What the business wrote back, its own words without the email it quotes. */
export type SiteCareSheetReply = {
  label: string
  text: string
}

export type SiteCareSiteDetail = SiteCareSiteListItem & {
  email_source_label: string | null
  phone: string | null
  google_rating: number | null
  google_reviews_count: number | null
  google_maps_url: string | null
  unread_text: string | null
  fixes: SiteCareSitePoint[]
  watches: SiteCareSitePoint[]
  good_points: string[]
  good_line: string | null
  hidden_line: string | null
  evidence: SiteCareEvidence[]
  offer: SiteCareOfferLine[]
  monthly_label: string
  message: SiteCareMessage | null
  page_url: string | null
  can_send: boolean
  send_refusal: string | null
  scheduled_message_label: string | null
  sent_messages: SiteCareSentMessage[]
  care_plan: SiteCareSiteCarePlan | null
  place_label: string
  title: string
  offer_label: string | null
  stage: SiteCareSiteStage
  timeline: SiteCareTimelineStep[]
  mails: SiteCareSheetMail[]
  replies: SiteCareSheetReply[]
  can_follow_up: boolean
  scheduled_follow_up_label: string | null
}

export type SiteCareProofStatus = 'none' | 'pending' | 'ready' | 'failed'

/** Answer of `GET /site-care/sites/{id}/proof`: the photograph that proves a hack, with the day it was taken. */
export type SiteCareProof = {
  status: SiteCareProofStatus
  title: string | null
  url: string | null
  full_url: string | null
  caption: string | null
}

/** Body of `POST /site-care/sites/{id}/follow-up/send`: the one follow-up, as it was read. */
export type SiteCareFollowUpPayload = {
  subject: string
  body: string
  send_at: string | null
}

export type SiteCareSiteEmailUpdate = {
  email: string
}

/** Body of `POST /site-care/sites/{id}/send`: a message read again elsewhere leaves with its `subject` and `body`. */
export type SiteCareSendPayload = {
  with_page_link: boolean
  subject?: string
  body?: string
  send_at?: string | null
}

/** A site the search of the whole dashboard found; `is_contacted` says whether it shows in « Contactés ». */
export type SiteCareSiteMatch = {
  id: number
  business_name: string
  city: string | null
  phone: string | null
  is_contacted: boolean
}

/** Answer of `GET /site-care/sites/matching`: the sites found, the most pressing first. */
export type SiteCareSiteMatchesResponse = {
  sites: SiteCareSiteMatch[]
}
