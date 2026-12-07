import type { ComputedRef, Ref } from 'vue'
import type {
  SiteCareEmailDraft,
  SiteCareEmailDraftProgress,
  SiteCareEmailDraftRecipient,
  SiteCareEmailDraftRenewal,
  SiteCareEmailDraftRewrite,
} from '../types/SiteCareEmailDraft'
import type {
  SiteCareMailSeriesOutcome,
  SiteCareMailSeriesState,
  SiteCareSeriesMail,
  SiteCareSeriesMailStatus,
  UseSiteCareMailSeriesReturn,
} from '../types/SiteCareMailSeries'
import type { SiteCareMailKind, SiteCareSiteDetail } from '../types/SiteCareSite'
import type { SiteCareSiteRow } from '../types/SiteCareSiteLists'
import { computed, onBeforeUnmount } from 'vue'
import {
  SITE_CARE_MAIL_FEEDBACK_MAXIMUM_LENGTH,
  SITE_CARE_MAXIMUM_PARALLEL_MAIL_WRITINGS,
} from '../constants/siteCareMails'
import { SiteCareService } from '../services/siteCareService'

const READABLE_STATUSES: SiteCareSeriesMailStatus[] = ['ready', 'validated']

/**
 * A series nobody started yet.
 * @returns The empty state.
 */
function buildEmptySiteCareMailSeriesState(): SiteCareMailSeriesState {
  return {
    batchKey: '',
    mailKind: 'first',
    mails: [],
    currentIndex: 0,
    phase: 'review',
    isFeedbackOpen: false,
    feedbackDraft: '',
    outcome: null,
  }
}

/**
 * The emails of one or several sites, written by the AI, read one after the other, then sent together.
 * @param stateKey - Where the series is kept, so leaving its page and coming back loses no decision.
 * @returns The series and what changes it.
 */
export function useSiteCareMailSeries(stateKey: string): UseSiteCareMailSeriesReturn {
  const series: Ref<SiteCareMailSeriesState> = useState(stateKey, buildEmptySiteCareMailSeriesState)

  const writingControllers: Map<number, AbortController> = new Map()
  let areWritingsAllowed: boolean = false

  const currentMail: ComputedRef<SiteCareSeriesMail | null> = computed(
    (): SiteCareSeriesMail | null => series.value.mails[series.value.currentIndex] ?? null,
  )

  const validatedMails: ComputedRef<SiteCareSeriesMail[]> = computed((): SiteCareSeriesMail[] =>
    series.value.mails.filter((mail: SiteCareSeriesMail): boolean => mail.status === 'validated'),
  )

  const refusedMails: ComputedRef<SiteCareSeriesMail[]> = computed((): SiteCareSeriesMail[] =>
    series.value.mails.filter((mail: SiteCareSeriesMail): boolean => mail.sendRefusal !== null),
  )

  const isCurrentMailReady: ComputedRef<boolean> = computed(
    (): boolean => currentMail.value !== null && READABLE_STATUSES.includes(currentMail.value.status),
  )

  /**
   * Have the AI write a site's email, the text shown as it grows.
   * @param mail - The email of the series to write.
   * @param rewrite - The email the owner did not keep and why, or a new one asked; null for the one kept, else the first.
   * @returns A promise resolved once the email is written, or its failure is shown.
   */
  async function writeMail(
    mail: SiteCareSeriesMail,
    rewrite: SiteCareEmailDraftRewrite | SiteCareEmailDraftRenewal | null,
  ): Promise<void> {
    const controller: AbortController = new AbortController()
    writingControllers.get(mail.siteId)?.abort()
    writingControllers.set(mail.siteId, controller)
    mail.status = 'writing'
    mail.failureMessage = null
    mail.isWrittenByModel = true
    try {
      await SiteCareService.followSiteEmailDraft(
        mail.siteId,
        series.value.mailKind,
        rewrite,
        {
          onRecipient: (recipient: SiteCareEmailDraftRecipient): void => {
            mail.recipientEmail = recipient.recipient_email
            mail.subject = ''
            mail.body = ''
          },
          onProgress: (progress: SiteCareEmailDraftProgress): void => {
            mail.subject = progress.subject
            mail.body = progress.body
          },
          onDraft: (draft: SiteCareEmailDraft): void => {
            mail.subject = draft.subject
            mail.body = draft.body
            mail.isWrittenByModel = draft.is_written_by_model
            mail.status = 'ready'
          },
        },
        controller.signal,
      )
    } catch (error: unknown) {
      if (writingControllers.get(mail.siteId) !== controller) {
        return
      }
      if (controller.signal.aborted) {
        if (mail.status === 'writing') {
          mail.status = 'waiting'
        }
        return
      }
      mail.status = 'failed'
      mail.failureMessage = SiteCareService.failureMessage(error, 'Le mail n’a pas pu être écrit.')
    } finally {
      if (writingControllers.get(mail.siteId) === controller) {
        writingControllers.delete(mail.siteId)
      }
      startWaitingWritings()
    }
  }

  /** Start writing the emails still waiting, a few at a time, in the order they are read. */
  function startWaitingWritings(): void {
    if (!areWritingsAllowed) {
      return
    }
    const writingCount: number = series.value.mails.filter(
      (mail: SiteCareSeriesMail): boolean => mail.status === 'writing',
    ).length
    const freeWritingCount: number = Math.max(0, SITE_CARE_MAXIMUM_PARALLEL_MAIL_WRITINGS - writingCount)
    series.value.mails
      .filter((mail: SiteCareSeriesMail): boolean => mail.status === 'waiting')
      .slice(0, freeWritingCount)
      .forEach((mail: SiteCareSeriesMail): void => {
        writeMail(mail, null)
      })
  }

  /**
   * Start reading the emails of some sites, or go on with the series kept when it is the same one and is not over.
   * @param rows - The sites, in the order their emails are read.
   * @param mailKind - Their first email, or their one follow-up.
   */
  function startSeries(rows: SiteCareSiteRow[], mailKind: SiteCareMailKind): void {
    const batchKey: string = `${mailKind}:${rows.map((row: SiteCareSiteRow): number => row.id).join(',')}`
    const isKeptSeries: boolean = series.value.batchKey === batchKey && series.value.phase !== 'done'

    if (!isKeptSeries) {
      series.value = {
        ...buildEmptySiteCareMailSeriesState(),
        batchKey,
        mailKind,
        mails: rows.map(
          (row: SiteCareSiteRow): SiteCareSeriesMail => ({
            siteId: row.id,
            businessName: row.business_name,
            fact: row.fact,
            recipientEmail: '',
            subject: '',
            body: '',
            isWrittenByModel: true,
            status: 'waiting',
            failureMessage: null,
            sendRefusal: null,
          }),
        ),
      }
    }
    if (series.value.phase === 'sending') {
      series.value.phase = 'send'
    }
    series.value.mails.forEach((mail: SiteCareSeriesMail): void => {
      if (mail.status === 'writing') {
        mail.status = 'waiting'
      }
    })
    areWritingsAllowed = true
    startWaitingWritings()
  }

  /** Show the next email still in the series, or the sending once the last one is decided. */
  function showNextMail(): void {
    const nextIndex: number = series.value.mails.findIndex(
      (mail: SiteCareSeriesMail, mailIndex: number): boolean =>
        mailIndex > series.value.currentIndex && mail.status !== 'skipped',
    )
    series.value.isFeedbackOpen = false
    series.value.feedbackDraft = ''
    if (nextIndex === -1) {
      series.value.phase = 'send'
      return
    }
    series.value.currentIndex = nextIndex
  }

  /** Keep the email shown as it is, then show the next one. */
  function validateCurrentMail(): void {
    if (currentMail.value === null || !isCurrentMailReady.value) {
      return
    }
    currentMail.value.status = 'validated'
    showNextMail()
  }

  /** Leave the site shown out of the series, then show the next one. */
  function skipCurrentMail(): void {
    const skippedMail: SiteCareSeriesMail | null = currentMail.value

    if (skippedMail === null) {
      return
    }
    writingControllers.get(skippedMail.siteId)?.abort()
    skippedMail.status = 'skipped'
    showNextMail()
  }

  /** Open or close the field that says what is wrong with the email shown. */
  function toggleFeedback(): void {
    series.value.isFeedbackOpen = !series.value.isFeedbackOpen
    series.value.feedbackDraft = ''
  }

  /**
   * Have the AI write the email shown again, with the owner's remark when he gave one.
   * @returns A promise resolved once the new email is written, or its failure is shown.
   */
  async function rewriteCurrentMail(): Promise<void> {
    const rewrittenMail: SiteCareSeriesMail | null = currentMail.value

    if (rewrittenMail === null || !isCurrentMailReady.value) {
      return
    }
    const feedback: string = series.value.feedbackDraft.trim().slice(0, SITE_CARE_MAIL_FEEDBACK_MAXIMUM_LENGTH)
    const rewrite: SiteCareEmailDraftRewrite | SiteCareEmailDraftRenewal =
      feedback === ''
        ? { rewrite: true }
        : { feedback, previous_subject: rewrittenMail.subject, previous_body: rewrittenMail.body }

    series.value.isFeedbackOpen = false
    series.value.feedbackDraft = ''
    await writeMail(rewrittenMail, rewrite)
  }

  /**
   * Write again an email whose writing failed.
   * @returns A promise resolved once the email is written, or its failure is shown.
   */
  async function retryCurrentMail(): Promise<void> {
    if (currentMail.value !== null) {
      await writeMail(currentMail.value, null)
    }
  }

  /** Go back from the sending to the emails, from the first one still in the series. */
  function reviewMailsAgain(): void {
    const firstIndex: number = series.value.mails.findIndex(
      (mail: SiteCareSeriesMail): boolean => mail.status !== 'skipped',
    )
    series.value.currentIndex = Math.max(0, firstIndex)
    series.value.phase = 'review'
  }

  /**
   * Send one email as it was read.
   * @param mail - The email.
   * @param sendAt - When to send it, null to send it now.
   * @returns The site's sheet once the email left or was planned.
   */
  function sendMail(mail: SiteCareSeriesMail, sendAt: string | null): Promise<SiteCareSiteDetail> {
    if (series.value.mailKind === 'followup') {
      return SiteCareService.sendFollowUp(mail.siteId, { subject: mail.subject, body: mail.body, send_at: sendAt })
    }
    return SiteCareService.sendMessage(mail.siteId, {
      with_page_link: true,
      subject: mail.subject,
      body: mail.body,
      send_at: sendAt,
    })
  }

  /**
   * Send each validated email, one after the other, now or at the time picked.
   * @param sendAt - When to send them (the morning the API gave), null to send them now.
   * @returns How many left or were planned, and the time they were planned for.
   */
  async function sendValidatedMails(sendAt: string | null): Promise<SiteCareMailSeriesOutcome> {
    const outcome: SiteCareMailSeriesOutcome = { sentCount: 0, scheduledLabel: null }

    series.value.phase = 'sending'
    for (const mail of validatedMails.value) {
      mail.sendRefusal = null
      try {
        const sentSite: SiteCareSiteDetail = await sendMail(mail, sendAt)
        outcome.sentCount += 1
        outcome.scheduledLabel ??=
          series.value.mailKind === 'followup' ? sentSite.scheduled_follow_up_label : sentSite.scheduled_message_label
      } catch (error: unknown) {
        mail.sendRefusal = SiteCareService.failureMessage(error, 'Le mail n’est pas parti.')
      }
    }
    series.value.outcome = outcome
    series.value.phase = 'done'
    return outcome
  }

  /** Stop every writing under way; the emails not written yet wait for the page to come back. */
  function stopWritings(): void {
    const stoppedControllers: AbortController[] = [...writingControllers.values()]

    areWritingsAllowed = false
    writingControllers.clear()
    stoppedControllers.forEach((controller: AbortController): void => controller.abort())
    series.value.mails.forEach((mail: SiteCareSeriesMail): void => {
      if (mail.status === 'writing') {
        mail.status = 'waiting'
      }
    })
  }

  onBeforeUnmount(stopWritings)

  return {
    series,
    currentMail,
    validatedMails,
    refusedMails,
    isCurrentMailReady,
    startSeries,
    validateCurrentMail,
    skipCurrentMail,
    toggleFeedback,
    rewriteCurrentMail,
    retryCurrentMail,
    reviewMailsAgain,
    sendValidatedMails,
    stopWritings,
  }
}
