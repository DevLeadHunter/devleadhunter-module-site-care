import type { ApiServerSentEvent } from '~/services/api'
import type { ModuleAssistantHome, ModuleAssistantPastExchange } from '~/types/ModuleAssistant'
import type { SiteCareAssistantAnswer } from '../types/SiteCareAssistant'
import type {
  SiteCareCarePlan,
  SiteCareCarePlanCreatePayload,
  SiteCareCarePlanListResponse,
} from '../types/SiteCareCarePlan'
import type {
  SiteCareEmailDraft,
  SiteCareEmailDraftFailure,
  SiteCareEmailDraftListeners,
  SiteCareEmailDraftProgress,
  SiteCareEmailDraftRecipient,
  SiteCareEmailDraftRenewal,
  SiteCareEmailDraftRewrite,
} from '../types/SiteCareEmailDraft'
import type { SiteCareSearch, SiteCareSearchCreatePayload, SiteCareSearchOptions } from '../types/SiteCareSearch'
import type { SiteCareSettings } from '../types/SiteCareSettings'
import type {
  SiteCareFollowUpPayload,
  SiteCareMailKind,
  SiteCareProof,
  SiteCareSendPayload,
  SiteCareSiteDetail,
  SiteCareSiteEmailUpdate,
  SiteCareSiteMatchesResponse,
} from '../types/SiteCareSite'
import type {
  SiteCareContacted,
  SiteCareHome,
  SiteCareToContact,
  SiteCareToContactQuery,
  SiteCareWritingBatch,
} from '../types/SiteCareSiteLists'
import type { SiteCareWatchResponse } from '../types/SiteCareWatch'
import { ApiClient } from '~/services/api'

const SITE_CARE_API_BASE: string = '/api/v1/site-care'

const API_CLIENT_FALLBACK_PREFIX: string = 'API request failed'

const EMAIL_DRAFT_STREAM_PATHS: Record<SiteCareMailKind, string> = {
  first: 'email-draft/stream',
  followup: 'follow-up/draft/stream',
}

/** HTTP client of the site care module: the prospects' sites, the searches, the watch, the follow-ups, the settings. */
export class SiteCareService {
  /**
   * Read the home page: its blocks, each with its figure, what is new and its latest lines.
   * @returns The blocks, and the note of a night whose search broke.
   */
  static getHome(): Promise<SiteCareHome> {
    return ApiClient.get<SiteCareHome>(`${SITE_CARE_API_BASE}/home`)
  }

  /**
   * Read one page of « À contacter », the most recent sites first.
   * @param query - The type of issue, the words typed and the window of rows asked.
   * @returns The rows, the choices of the selector and their counts.
   */
  static listToContact(query: SiteCareToContactQuery): Promise<SiteCareToContact> {
    return ApiClient.get<SiteCareToContact>(`${SITE_CARE_API_BASE}/to-contact`, { params: query })
  }

  /**
   * Read the most recent sites of a type of issue, whose emails are written in a row.
   * @param issue - The type of issue.
   * @param searchedWords - The words the list is narrowed to, null without any.
   * @returns The sites, in the order their emails are read.
   */
  static getWritingBatch(issue: string, searchedWords: string | null): Promise<SiteCareWritingBatch> {
    return ApiClient.get<SiteCareWritingBatch>(`${SITE_CARE_API_BASE}/writing-batch`, {
      params: { issue, q: searchedWords },
    })
  }

  /**
   * Read the sites the assistant prepared, leaving out the ones that can no longer be written to.
   * @param siteIds - The sites, in the order their emails are read.
   * @returns The sites still to write to.
   */
  static getWritingBatchOfSites(siteIds: number[]): Promise<SiteCareWritingBatch> {
    return ApiClient.post<SiteCareWritingBatch>(`${SITE_CARE_API_BASE}/writing-batch`, { site_ids: siteIds })
  }

  /**
   * Read « Contactés »: the sites written to, grouped by what became of their email.
   * @returns The groups that hold at least one site.
   */
  static listContacted(): Promise<SiteCareContacted> {
    return ApiClient.get<SiteCareContacted>(`${SITE_CARE_API_BASE}/contacted`)
  }

  /**
   * Fetch the sheet of one prospect.
   * @param siteId - The site to fetch.
   * @returns What was seen on the site, the offer and the message.
   */
  static getSite(siteId: number): Promise<SiteCareSiteDetail> {
    return ApiClient.get<SiteCareSiteDetail>(`${SITE_CARE_API_BASE}/sites/${siteId}`)
  }

  /**
   * Find the sites whose name, city, address or phone number holds what was typed, every list together.
   * @param searchedText - The words or the number typed.
   * @returns The sites, the most pressing first.
   */
  static listMatchingSites(searchedText: string): Promise<SiteCareSiteMatchesResponse> {
    return ApiClient.get<SiteCareSiteMatchesResponse>(`${SITE_CARE_API_BASE}/sites/matching`, {
      params: { q: searchedText },
    })
  }

  /**
   * Type or correct the email address of a prospect by hand.
   * @param siteId - The site to update.
   * @param update - The address.
   * @returns The updated sheet.
   */
  static updateSiteEmail(siteId: number, update: SiteCareSiteEmailUpdate): Promise<SiteCareSiteDetail> {
    return ApiClient.patch<SiteCareSiteDetail>(`${SITE_CARE_API_BASE}/sites/${siteId}`, update)
  }

  /**
   * Look for the email address of a prospect on its own website.
   * @param siteId - The site to read.
   * @returns The sheet, its `email` filled when an address was found.
   */
  static findSiteEmail(siteId: number): Promise<SiteCareSiteDetail> {
    return ApiClient.post<SiteCareSiteDetail>(`${SITE_CARE_API_BASE}/sites/${siteId}/find-email`, {})
  }

  /**
   * Look at a site again, from the outside.
   * @param siteId - The site to check.
   * @returns The sheet after the new check.
   */
  static recheckSite(siteId: number): Promise<SiteCareSiteDetail> {
    return ApiClient.post<SiteCareSiteDetail>(`${SITE_CARE_API_BASE}/sites/${siteId}/recheck`, {})
  }

  /**
   * Send the message of a sheet to the prospect, now or at `send_at`: an email really leaves.
   * @param siteId - The site whose owner is written to.
   * @param payload - Whether the message carries the link of the page prepared for the prospect.
   * @returns The sheet once the message is sent or planned.
   * @throws Error carrying the reason, in plain words, when the API refuses the send (409).
   */
  static sendMessage(siteId: number, payload: SiteCareSendPayload): Promise<SiteCareSiteDetail> {
    return ApiClient.post<SiteCareSiteDetail>(`${SITE_CARE_API_BASE}/sites/${siteId}/send`, payload)
  }

  /**
   * Call off the first message planned for a site.
   * @param siteId - The site.
   * @returns The sheet, its message back to be written.
   * @throws Error carrying the reason when no message waits to leave (409).
   */
  static cancelScheduledMessage(siteId: number): Promise<SiteCareSiteDetail> {
    return ApiClient.delete<SiteCareSiteDetail>(`${SITE_CARE_API_BASE}/sites/${siteId}/scheduled-email`)
  }

  /**
   * Follow a site's email while the AI writes it, word by word.
   * @param siteId - The site.
   * @param mailKind - Which of the two emails is written.
   * @param rewrite - The email the owner did not keep and why, or a new one asked; null for the one kept, else the first.
   * @param listeners - Told who it goes to, the text as it grows, then the email to read again.
   * @param signal - Stops following, and the writing with it.
   * @returns A promise resolved once the email is written.
   * @throws Error with the reason in French when no email could be written.
   */
  static async followSiteEmailDraft(
    siteId: number,
    mailKind: SiteCareMailKind,
    rewrite: SiteCareEmailDraftRewrite | SiteCareEmailDraftRenewal | null,
    listeners: SiteCareEmailDraftListeners,
    signal: AbortSignal,
  ): Promise<void> {
    let failureDetail: string | null = null
    await ApiClient.postEventStream(
      `${SITE_CARE_API_BASE}/sites/${siteId}/${EMAIL_DRAFT_STREAM_PATHS[mailKind]}`,
      rewrite ?? {},
      (event: ApiServerSentEvent): void => {
        if (event.name === 'recipient') {
          const recipient: SiteCareEmailDraftRecipient = JSON.parse(event.data)
          listeners.onRecipient(recipient)
        } else if (event.name === 'progress') {
          const progress: SiteCareEmailDraftProgress = JSON.parse(event.data)
          listeners.onProgress(progress)
        } else if (event.name === 'draft') {
          const draft: SiteCareEmailDraft = JSON.parse(event.data)
          listeners.onDraft(draft)
        } else if (event.name === 'failure') {
          const failure: SiteCareEmailDraftFailure = JSON.parse(event.data)
          failureDetail = failure.detail
        }
      },
      signal,
    )
    if (failureDetail !== null) {
      throw new Error(failureDetail)
    }
  }

  /**
   * Send the one follow-up of a site as it was read, now or at `send_at`: an email really leaves.
   * @param siteId - The site already written to.
   * @param payload - The follow-up and when it leaves.
   * @returns The sheet once the follow-up is sent or planned.
   * @throws Error carrying the reason, in plain words, when the API refuses the send (409).
   */
  static sendFollowUp(siteId: number, payload: SiteCareFollowUpPayload): Promise<SiteCareSiteDetail> {
    return ApiClient.post<SiteCareSiteDetail>(`${SITE_CARE_API_BASE}/sites/${siteId}/follow-up/send`, payload)
  }

  /**
   * Call off the follow-up planned for a site.
   * @param siteId - The site.
   * @returns The sheet, its follow-up back to be written.
   * @throws Error carrying the reason when no follow-up waits to leave (409).
   */
  static cancelScheduledFollowUp(siteId: number): Promise<SiteCareSiteDetail> {
    return ApiClient.delete<SiteCareSiteDetail>(`${SITE_CARE_API_BASE}/sites/${siteId}/follow-up/scheduled`)
  }

  /**
   * Read the photograph that proves what was seen on a hacked site; it is taken in the background when needed.
   * @param siteId - The site.
   * @returns The photograph, or that it is being taken, or that the site shows none.
   */
  static getSiteProof(siteId: number): Promise<SiteCareProof> {
    return ApiClient.get<SiteCareProof>(`${SITE_CARE_API_BASE}/sites/${siteId}/proof`)
  }

  /**
   * Take a site out of every list.
   * @param siteId - The site to remove.
   * @returns A promise resolved once the site left the lists.
   */
  static async removeSite(siteId: number): Promise<void> {
    await ApiClient.delete(`${SITE_CARE_API_BASE}/sites/${siteId}`)
  }

  /**
   * Read what a search can target, in the user's base and on OpenStreetMap.
   * @returns The choices of both sources.
   */
  static getSearchOptions(): Promise<SiteCareSearchOptions> {
    return ApiClient.get<SiteCareSearchOptions>(`${SITE_CARE_API_BASE}/search-options`)
  }

  /**
   * Launch a search.
   * @param payload - Where to search, what for and how many prospects are wanted.
   * @returns The search, as it starts.
   * @throws Error carrying the reason when a search is already running (409).
   */
  static startSearch(payload: SiteCareSearchCreatePayload): Promise<SiteCareSearch> {
    return ApiClient.post<SiteCareSearch>(`${SITE_CARE_API_BASE}/searches`, payload)
  }

  /**
   * Read the search under way, else the last one.
   * @returns The search, or null when none was ever launched.
   */
  static async getCurrentSearch(): Promise<SiteCareSearch | null> {
    const search: SiteCareSearch | null | undefined = await ApiClient.get(`${SITE_CARE_API_BASE}/searches/current`)
    return search ?? null
  }

  /**
   * Stop the search under way; the prospects it already brought stay in the list.
   * @returns The stopped search, or null when none was ever launched.
   */
  static async stopCurrentSearch(): Promise<SiteCareSearch | null> {
    const search: SiteCareSearch | null | undefined = await ApiClient.post(
      `${SITE_CARE_API_BASE}/searches/current/stop`,
      {},
    )
    return search ?? null
  }

  /**
   * Read the watch: what changed on the prospects' sites and the dates coming up.
   * @returns The week's summary, the sites that changed and the dates coming up.
   */
  static getWatch(): Promise<SiteCareWatchResponse> {
    return ApiClient.get<SiteCareWatchResponse>(`${SITE_CARE_API_BASE}/watch`)
  }

  /**
   * List the clients in monthly follow-up.
   * @returns The three figures and the follow-ups.
   */
  static listCarePlans(): Promise<SiteCareCarePlanListResponse> {
    return ApiClient.get<SiteCareCarePlanListResponse>(`${SITE_CARE_API_BASE}/care-plans`)
  }

  /**
   * Put a prospect in monthly follow-up.
   * @param siteId - The site to follow.
   * @param payload - The monthly price agreed.
   * @returns The sheet, now carrying its follow-up.
   */
  static startCarePlan(siteId: number, payload: SiteCareCarePlanCreatePayload): Promise<SiteCareSiteDetail> {
    return ApiClient.post<SiteCareSiteDetail>(`${SITE_CARE_API_BASE}/sites/${siteId}/care-plan`, payload)
  }

  /**
   * Stop a monthly follow-up.
   * @param carePlanId - The follow-up to stop.
   * @returns A promise resolved once it is stopped.
   */
  static async stopCarePlan(carePlanId: number): Promise<void> {
    await ApiClient.delete(`${SITE_CARE_API_BASE}/care-plans/${carePlanId}`)
  }

  /**
   * Send the report of the month to a client in follow-up: an email really leaves.
   * @param carePlanId - The follow-up whose report to send.
   * @returns The follow-up once the report is sent.
   * @throws Error carrying the reason when the API refuses the send (409).
   */
  static sendCarePlanReport(carePlanId: number): Promise<SiteCareCarePlan> {
    return ApiClient.post<SiteCareCarePlan>(`${SITE_CARE_API_BASE}/care-plans/${carePlanId}/report`, {})
  }

  /**
   * Read the module's settings.
   * @returns The prices, when to write, the points looked at and who writes.
   */
  static getSettings(): Promise<SiteCareSettings> {
    return ApiClient.get<SiteCareSettings>(`${SITE_CARE_API_BASE}/settings`)
  }

  /**
   * Save the module's settings.
   * @param settings - The settings, in the shape they were read.
   * @returns The settings as saved.
   */
  static saveSettings(settings: SiteCareSettings): Promise<SiteCareSettings> {
    return ApiClient.put<SiteCareSettings>(`${SITE_CARE_API_BASE}/settings`, settings)
  }

  /**
   * Read what the assistant shows before the first question.
   * @returns The sentence under the title and the questions offered.
   */
  static getAssistantHome(): Promise<ModuleAssistantHome> {
    return ApiClient.get<ModuleAssistantHome>(`${SITE_CARE_API_BASE}/assistant`)
  }

  /**
   * Ask the assistant a question about the sites.
   * @param question - The owner's words.
   * @param history - The conversation so far, oldest first, so a follow-up question keeps its thread.
   * @returns The answer, its figures and cards read from the owner's own data.
   */
  static askAssistant(question: string, history: ModuleAssistantPastExchange[]): Promise<SiteCareAssistantAnswer> {
    return ApiClient.post<SiteCareAssistantAnswer>(`${SITE_CARE_API_BASE}/assistant/questions`, {
      question,
      history,
    })
  }

  /**
   * Pick the sentence to show after a failed call: the API's own reason (a 409 `detail`) when it gave one.
   * @param error - What the call threw.
   * @param fallback - The sentence to show when the API gave none.
   * @returns The API's own sentence, else the fallback.
   */
  static failureMessage(error: unknown, fallback: string): string {
    if (!(error instanceof Error) || error instanceof TypeError) {
      return fallback
    }
    const hasReadableSentence: boolean =
      error.message.trim() !== '' &&
      !error.message.startsWith(API_CLIENT_FALLBACK_PREFIX) &&
      !error.message.includes('[object Object]')
    return hasReadableSentence ? error.message : fallback
  }
}
