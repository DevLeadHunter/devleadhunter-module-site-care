<template>
  <section
    class="flex flex-col gap-4 rounded-2xl border border-[var(--app-line)] bg-[var(--app-surface)] p-4 @2xl:p-5"
    aria-label="Mails à relire"
  >
    <header class="flex flex-col gap-3">
      <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <p class="text-sm font-semibold text-[var(--app-ink)]">{{ reviewProgressLabel }}</p>
        <p v-if="writingEmailCount > 0" class="flex items-center gap-1.5 text-xs text-[var(--app-ink-soft)]">
          <UIcon name="i-lucide-loader-circle" class="size-3.5 animate-spin motion-reduce:animate-none" />
          L’IA écrit {{ writingEmailCount }} mail{{ writingEmailCount > 1 ? 's' : '' }}…
        </p>
      </div>
      <ol class="flex flex-wrap gap-1.5" aria-label="Sites de la relecture">
        <li v-for="(email, emailIndex) in review.emails" :key="email.siteId">
          <button
            type="button"
            class="inline-flex min-h-9 max-w-64 cursor-pointer items-center gap-1.5 rounded-full border px-3 text-xs transition-colors"
            :class="
              email.siteId === currentEmail?.siteId && review.step === 'reviewing'
                ? 'border-[var(--app-ink)] bg-[var(--app-surface-2)] text-[var(--app-ink)]'
                : 'border-[var(--app-line)] text-[var(--app-ink-soft)] hover:border-[var(--app-ink-soft)]'
            "
            :aria-current="email.siteId === currentEmail?.siteId ? 'step' : undefined"
            :disabled="review.step !== 'reviewing'"
            @click="selectEmail(email.siteId)"
          >
            <UIcon
              :name="EMAIL_STATUS_ICONS[email.status].name"
              class="size-3.5 shrink-0"
              :class="[EMAIL_STATUS_ICONS[email.status].colorClass, { 'animate-spin': email.status === 'writing' }]"
            />
            <span class="truncate">{{ email.recipientName || `Site ${emailIndex + 1}` }}</span>
          </button>
        </li>
      </ol>
    </header>

    <div v-if="review.step === 'reviewing' && currentEmail !== null" class="flex flex-col gap-3">
      <dl class="grid grid-cols-[auto_minmax(0,1fr)] items-baseline gap-x-4 gap-y-1.5 text-sm">
        <dt class="text-[var(--app-ink-soft)]">À</dt>
        <dd class="min-w-0 [overflow-wrap:anywhere] text-[var(--app-ink)]">
          <span class="font-semibold">{{ currentEmail.recipientName }}</span>
          <span v-if="currentEmail.recipientEmail" class="text-[var(--app-ink-soft)]">
            · {{ currentEmail.recipientEmail }}
          </span>
        </dd>
        <dt class="text-[var(--app-ink-soft)]">Objet</dt>
        <dd class="min-w-0 font-semibold [overflow-wrap:anywhere] text-[var(--app-ink)]">
          {{ currentEmail.subject || '…' }}
        </dd>
      </dl>

      <p
        class="min-h-24 rounded-xl border border-[var(--app-line)] bg-[var(--app-bg)] px-4 py-3.5 text-[15px] leading-relaxed [overflow-wrap:anywhere] whitespace-pre-line text-[var(--app-ink)]"
      >
        {{ currentEmail.body || 'L’IA lit ce qui a été vu sur son site…' }}
      </p>

      <p v-if="currentEmail.status === 'failed'" class="text-sm text-[var(--app-red)]" role="alert">
        {{ currentEmail.failureMessage }}
      </p>
      <p v-else-if="currentEmail.status === 'ready' || currentEmail.status === 'validated'" class="text-xs">
        <span v-if="currentEmail.signatureName" class="text-[var(--app-ink-soft)]">
          Votre signature « {{ currentEmail.signatureName }} » s’ajoute en bas.
        </span>
        <span v-else class="text-[var(--app-red)]">Aucune signature par défaut : le mail partira sans signature.</span>
      </p>

      <form v-if="review.isAskingFeedback" class="flex flex-col gap-2" @submit.prevent="rewriteCurrentEmail">
        <label :for="feedbackFieldId" class="text-sm font-medium text-[var(--app-ink)]">
          Qu’est-ce qui ne va pas ?
        </label>
        <textarea
          :id="feedbackFieldId"
          v-model="review.feedbackDraft"
          rows="3"
          placeholder="Par exemple : trop long, plus direct, parler du prix plus tôt…"
          class="app-input h-auto py-2.5"
          :class="{ 'border-[var(--app-red)]': isFeedbackTooLong }"
          :aria-invalid="isFeedbackTooLong"
          :aria-describedby="isFeedbackTooLong ? feedbackLengthErrorId : undefined"
        />
        <p v-if="isFeedbackTooLong" :id="feedbackLengthErrorId" class="text-xs text-[var(--app-red)]">
          {{ feedbackLength }}/{{ FEEDBACK_MAXIMUM_LENGTH }} caractères maximum autorisés.
        </p>
        <div class="flex flex-col gap-2 @2xl:flex-row">
          <button type="button" class="app-btn-secondary h-11 @2xl:h-9" @click="review.isAskingFeedback = false">
            Annuler
          </button>
          <button type="submit" class="app-btn-primary h-11 @2xl:h-9" :disabled="!canRewriteCurrentEmail">
            <UIcon name="i-lucide-refresh-cw" class="size-4" aria-hidden="true" />
            Réécrire
          </button>
        </div>
      </form>

      <div v-else class="flex flex-col gap-2 @2xl:flex-row @2xl:items-center">
        <template v-if="currentEmail.status === 'failed'">
          <button type="button" class="app-btn-secondary h-11 @2xl:h-9" @click="retryCurrentEmail">
            <UIcon name="i-lucide-refresh-cw" class="size-4" aria-hidden="true" />
            Réessayer
          </button>
        </template>
        <template v-else>
          <button
            type="button"
            class="app-btn-danger h-11 @2xl:h-9 @2xl:flex-1"
            :disabled="!isCurrentEmailReady"
            @click="askFeedback"
          >
            <UIcon name="i-lucide-x" class="size-4" aria-hidden="true" />
            Pas comme ça
          </button>
          <button
            type="button"
            class="app-btn-success h-11 @2xl:h-9 @2xl:flex-1"
            :disabled="!isCurrentEmailReady"
            @click="validateCurrentEmail"
          >
            <UIcon name="i-lucide-check" class="size-4" aria-hidden="true" />
            Valider
          </button>
        </template>
        <button
          type="button"
          class="min-h-11 cursor-pointer px-2 text-sm text-[var(--app-ink-soft)] underline-offset-4 hover:text-[var(--app-ink)] hover:underline @2xl:min-h-9"
          @click="skipCurrentEmail"
        >
          Ne pas écrire à ce site
        </button>
      </div>
    </div>

    <div v-else-if="review.step === 'confirming'" class="flex flex-col gap-3">
      <p class="text-[15px] leading-normal text-[var(--app-ink)]">{{ confirmationSentence }}</p>
      <div class="flex flex-wrap gap-2">
        <button type="button" class="app-btn-secondary h-11 @2xl:h-9" @click="review.step = 'postponed'">
          Pas maintenant
        </button>
        <button type="button" class="app-btn-success h-11 @2xl:h-9" @click="sendNowOrProposeNextMorning">
          <UIcon name="i-lucide-send" class="size-4" aria-hidden="true" />
          Oui, les envoyer
        </button>
      </div>
    </div>

    <p v-else-if="review.step === 'checking-time'" class="flex items-center gap-2 text-sm text-[var(--app-ink-soft)]">
      <UIcon name="i-lucide-loader-circle" class="size-4 animate-spin motion-reduce:animate-none" aria-hidden="true" />
      Un instant…
    </p>

    <div
      v-else-if="review.step === 'choosing-time' && review.sendTimeProposal !== null"
      class="flex flex-col gap-3"
      role="group"
      aria-labelledby="site-care-send-time-question"
    >
      <div class="flex flex-col gap-0.5">
        <p id="site-care-send-time-question" class="text-[15px] font-medium text-[var(--app-ink)]">
          Les envoyer maintenant, ou {{ review.sendTimeProposal.suggested_label }} ?
        </p>
        <p class="text-sm text-[var(--app-ink-soft)]">
          Le soir, le dimanche ou un jour férié, un mail a moins de chances d’être lu.
        </p>
      </div>
      <div class="flex flex-wrap gap-2">
        <button type="button" class="app-btn-secondary h-11 @2xl:h-9" @click="sendValidatedEmails(null)">
          Maintenant
        </button>
        <button
          type="button"
          class="app-btn-success h-11 @2xl:h-9"
          @click="sendValidatedEmails(review.sendTimeProposal.suggested_send_at)"
        >
          <UIcon name="i-lucide-calendar-clock" class="size-4" aria-hidden="true" />
          {{ capitalizedProposalLabel }}
        </button>
      </div>
    </div>

    <p v-else-if="review.step === 'sending'" class="flex items-center gap-2 text-sm text-[var(--app-ink-soft)]">
      <UIcon name="i-lucide-loader-circle" class="size-4 animate-spin motion-reduce:animate-none" aria-hidden="true" />
      Envoi des mails : {{ handledEmailCount }} sur {{ validatedEmails.length }}…
    </p>

    <div v-else-if="review.step === 'done'" class="flex flex-col gap-2">
      <p class="flex items-start gap-2 text-[15px] leading-normal text-[var(--app-ink)]">
        <UIcon name="i-lucide-circle-check" class="mt-0.5 size-4 shrink-0 text-[var(--app-green)]" aria-hidden="true" />
        {{ outcomeSentence }}
      </p>
      <ul v-if="refusedEmails.length > 0" class="flex flex-col gap-1">
        <li v-for="email in refusedEmails" :key="email.siteId" class="text-sm text-[var(--app-red)]">
          {{ email.recipientName }} : {{ email.sendOutcome?.sentence }}
        </li>
      </ul>
    </div>

    <div v-else-if="review.step === 'postponed'" class="flex flex-col gap-3">
      <p class="text-[15px] leading-normal text-[var(--app-ink)]">
        Rien n’est parti. Les mails validés restent ici tant que cette conversation est ouverte.
      </p>
      <button type="button" class="app-btn-secondary h-11 self-start @2xl:h-9" @click="review.step = 'confirming'">
        <UIcon name="i-lucide-send" class="size-4" aria-hidden="true" />
        Les envoyer
      </button>
    </div>
  </section>
</template>

<script lang="ts" setup>
import type { ComputedRef, PropType, Ref } from 'vue'
import type { NotificationEmailSendTime } from '~/services/notificationsService'
import type { ModuleAssistantEmailReview } from '~/types/ModuleAssistant'
import type {
  SiteCareEmailDraft,
  SiteCareEmailDraftProgress,
  SiteCareEmailDraftRecipient,
  SiteCareEmailDraftRewrite,
} from '../../types/SiteCareEmailDraft'
import type {
  SiteCareEmailReviewProps,
  SiteCareEmailReviewState,
  SiteCareReviewedEmail,
  SiteCareReviewedEmailStatus,
  SiteCareReviewedEmailStatusIcon,
} from '../../types/SiteCareEmailReview'
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { NotificationsService } from '~/services/notificationsService'
import { SiteCareService } from '../../services/siteCareService'

const props: SiteCareEmailReviewProps = defineProps({
  emailReview: {
    type: Object as PropType<ModuleAssistantEmailReview>,
    required: true,
  },
  exchangeId: {
    type: Number,
    required: true,
  },
})

const MAXIMUM_PARALLEL_WRITINGS: number = 3

const FEEDBACK_MAXIMUM_LENGTH: number = 500

const DECIDED_STATUSES: SiteCareReviewedEmailStatus[] = ['validated', 'skipped']

const EMAIL_STATUS_ICONS: Record<SiteCareReviewedEmailStatus, SiteCareReviewedEmailStatusIcon> = {
  waiting: { name: 'i-lucide-circle-dashed', colorClass: 'text-[var(--app-faint)]' },
  writing: { name: 'i-lucide-loader-circle', colorClass: 'text-[var(--app-ink-soft)]' },
  ready: { name: 'i-lucide-circle', colorClass: 'text-[var(--app-ink)]' },
  validated: { name: 'i-lucide-circle-check', colorClass: 'text-[var(--app-green)]' },
  skipped: { name: 'i-lucide-circle-minus', colorClass: 'text-[var(--app-faint)]' },
  failed: { name: 'i-lucide-circle-alert', colorClass: 'text-[var(--app-red)]' },
}

const writingControllers: Map<number, AbortController> = new Map()
let isReviewMounted: boolean = false

const feedbackFieldId: string = `site-care-email-feedback-${props.exchangeId}`
const feedbackLengthErrorId: string = `site-care-email-feedback-length-${props.exchangeId}`

const review: Ref<SiteCareEmailReviewState> = useState(
  `site-care-email-review:${props.exchangeId}`,
  (): SiteCareEmailReviewState => ({
    emails: props.emailReview.record_ids.map(
      (siteId: number): SiteCareReviewedEmail => ({
        siteId,
        recipientEmail: '',
        recipientName: '',
        signatureName: null,
        subject: '',
        body: '',
        status: 'waiting',
        failureMessage: null,
        sendOutcome: null,
      }),
    ),
    step: 'reviewing',
    selectedSiteId: null,
    isAskingFeedback: false,
    feedbackDraft: '',
    sendTimeProposal: null,
    plannedSendAt: null,
  }),
)

const currentEmail: ComputedRef<SiteCareReviewedEmail | null> = computed(
  (): SiteCareReviewedEmail | null =>
    review.value.emails.find((email: SiteCareReviewedEmail): boolean => email.siteId === review.value.selectedSiteId) ??
    review.value.emails.find((email: SiteCareReviewedEmail): boolean => !DECIDED_STATUSES.includes(email.status)) ??
    null,
)

const validatedEmails: ComputedRef<SiteCareReviewedEmail[]> = computed((): SiteCareReviewedEmail[] =>
  review.value.emails.filter((email: SiteCareReviewedEmail): boolean => email.status === 'validated'),
)

const refusedEmails: ComputedRef<SiteCareReviewedEmail[]> = computed((): SiteCareReviewedEmail[] =>
  validatedEmails.value.filter((email: SiteCareReviewedEmail): boolean => email.sendOutcome?.hasLeft === false),
)

const writingEmailCount: ComputedRef<number> = computed(
  (): number =>
    review.value.emails.filter((email: SiteCareReviewedEmail): boolean => email.status === 'writing').length,
)

const handledEmailCount: ComputedRef<number> = computed(
  (): number =>
    validatedEmails.value.filter((email: SiteCareReviewedEmail): boolean => email.sendOutcome !== null).length,
)

const isCurrentEmailReady: ComputedRef<boolean> = computed(
  (): boolean => currentEmail.value?.status === 'ready' || currentEmail.value?.status === 'validated',
)

const feedbackLength: ComputedRef<number> = computed((): number => review.value.feedbackDraft.trim().length)

const isFeedbackTooLong: ComputedRef<boolean> = computed((): boolean => feedbackLength.value > FEEDBACK_MAXIMUM_LENGTH)

const canRewriteCurrentEmail: ComputedRef<boolean> = computed(
  (): boolean => isCurrentEmailReady.value && feedbackLength.value > 0 && !isFeedbackTooLong.value,
)

const reviewProgressLabel: ComputedRef<string> = computed((): string => {
  const decidedCount: number = review.value.emails.filter((email: SiteCareReviewedEmail): boolean =>
    DECIDED_STATUSES.includes(email.status),
  ).length
  return `Mails à relire · ${decidedCount} sur ${review.value.emails.length} décidés`
})

const confirmationSentence: ComputedRef<string> = computed((): string => {
  const validatedCount: number = validatedEmails.value.length
  return validatedCount > 1
    ? `Les ${validatedCount} mails sont validés. Voulez-vous les envoyer ?`
    : 'Le mail est validé. Voulez-vous l’envoyer ?'
})

const capitalizedProposalLabel: ComputedRef<string> = computed((): string => {
  const label: string = review.value.sendTimeProposal?.suggested_label ?? ''
  return label.charAt(0).toUpperCase() + label.slice(1)
})

const outcomeSentence: ComputedRef<string> = computed((): string => {
  const leftCount: number = validatedEmails.value.length - refusedEmails.value.length
  if (validatedEmails.value.length === 0) {
    return 'Aucun mail n’a été validé : rien n’est parti.'
  }
  const emailsLabel: string = `${leftCount} mail${leftCount > 1 ? 's' : ''}`
  if (review.value.plannedSendAt !== null && review.value.sendTimeProposal?.suggested_label) {
    return `${emailsLabel} programmé${leftCount > 1 ? 's' : ''} pour ${review.value.sendTimeProposal.suggested_label}.`
  }
  return `${emailsLabel} envoyé${leftCount > 1 ? 's' : ''}.`
})

/**
 * Have the AI write a site's email, the text shown as it grows.
 * @param email - The email of the review to write.
 * @param rewrite - The email the owner did not keep and why, null for the first one.
 * @returns A promise resolved once the email is written, or its failure is shown.
 */
async function writeEmail(email: SiteCareReviewedEmail, rewrite: SiteCareEmailDraftRewrite | null): Promise<void> {
  const controller: AbortController = new AbortController()
  writingControllers.get(email.siteId)?.abort()
  writingControllers.set(email.siteId, controller)
  email.status = 'writing'
  email.failureMessage = null
  try {
    await SiteCareService.followSiteEmailDraft(
      email.siteId,
      rewrite,
      {
        onRecipient: (recipient: SiteCareEmailDraftRecipient): void => {
          email.recipientEmail = recipient.recipient_email
          email.recipientName = recipient.recipient_name
          email.signatureName = recipient.signature_name
          email.subject = ''
          email.body = ''
        },
        onProgress: (progress: SiteCareEmailDraftProgress): void => {
          email.subject = progress.subject
          email.body = progress.body
        },
        onDraft: (draft: SiteCareEmailDraft): void => {
          email.subject = draft.subject
          email.body = draft.body
          email.status = 'ready'
        },
      },
      controller.signal,
    )
  } catch (error: unknown) {
    const isCurrentWriting: boolean = writingControllers.get(email.siteId) === controller
    if (!isCurrentWriting) {
      return
    }
    if (controller.signal.aborted) {
      if (email.status === 'writing') {
        email.status = 'waiting'
      }
      return
    }
    email.status = 'failed'
    email.failureMessage = SiteCareService.failureMessage(error, 'Le mail n’a pas pu être écrit. Réessayez.')
  } finally {
    if (writingControllers.get(email.siteId) === controller) {
      writingControllers.delete(email.siteId)
    }
    startWaitingWritings()
  }
}

/** Start writing the emails still waiting, a few at a time. */
function startWaitingWritings(): void {
  if (!isReviewMounted) {
    return
  }
  const waitingEmails: SiteCareReviewedEmail[] = review.value.emails.filter(
    (email: SiteCareReviewedEmail): boolean => email.status === 'waiting',
  )
  const freeWritingCount: number = MAXIMUM_PARALLEL_WRITINGS - writingEmailCount.value
  waitingEmails.slice(0, Math.max(0, freeWritingCount)).forEach((email: SiteCareReviewedEmail): void => {
    writeEmail(email, null)
  })
}

/**
 * Show one site's email of the review, whatever its state.
 * @param siteId - The site.
 */
function selectEmail(siteId: number): void {
  review.value.selectedSiteId = siteId
  review.value.isAskingFeedback = false
}

/** Go on with the next email to decide on, or to the sending once every email is decided. */
function moveToNextEmail(): void {
  review.value.selectedSiteId = null
  review.value.isAskingFeedback = false
  const isEveryEmailDecided: boolean = review.value.emails.every((email: SiteCareReviewedEmail): boolean =>
    DECIDED_STATUSES.includes(email.status),
  )
  if (isEveryEmailDecided) {
    review.value.step = validatedEmails.value.length > 0 ? 'confirming' : 'done'
  }
}

/** Keep the email shown as it is, then show the next one. */
function validateCurrentEmail(): void {
  if (currentEmail.value === null || !isCurrentEmailReady.value) {
    return
  }
  currentEmail.value.status = 'validated'
  moveToNextEmail()
}

/** Leave the site shown out of the batch, then show the next one. */
function skipCurrentEmail(): void {
  const skippedEmail: SiteCareReviewedEmail | null = currentEmail.value
  if (skippedEmail === null) {
    return
  }
  writingControllers.get(skippedEmail.siteId)?.abort()
  skippedEmail.status = 'skipped'
  moveToNextEmail()
}

/** Ask what is wrong with the email shown, to write another one. */
function askFeedback(): void {
  review.value.isAskingFeedback = true
  review.value.feedbackDraft = ''
}

/**
 * Have the AI write the email shown again, with the owner's remark.
 * @returns A promise resolved once the new email is written, or its failure is shown.
 */
async function rewriteCurrentEmail(): Promise<void> {
  const rewrittenEmail: SiteCareReviewedEmail | null = currentEmail.value
  if (rewrittenEmail === null || !canRewriteCurrentEmail.value) {
    return
  }
  const rewrite: SiteCareEmailDraftRewrite = {
    feedback: review.value.feedbackDraft.trim(),
    previous_subject: rewrittenEmail.subject,
    previous_body: rewrittenEmail.body,
  }
  review.value.isAskingFeedback = false
  review.value.selectedSiteId = rewrittenEmail.siteId
  await writeEmail(rewrittenEmail, rewrite)
}

/**
 * Write again an email whose writing failed.
 * @returns A promise resolved once the email is written, or its failure is shown.
 */
async function retryCurrentEmail(): Promise<void> {
  if (currentEmail.value !== null) {
    await writeEmail(currentEmail.value, null)
  }
}

/**
 * Send the validated emails now when it is a good time, else propose the next morning first.
 * @returns A promise resolved once the emails left or the proposal is shown.
 */
async function sendNowOrProposeNextMorning(): Promise<void> {
  review.value.step = 'checking-time'
  const sendTime: NotificationEmailSendTime | null = await NotificationsService.getEmailSendTime().catch(
    (): null => null,
  )
  if (sendTime?.suggested_send_at) {
    review.value.sendTimeProposal = sendTime
    review.value.step = 'choosing-time'
    return
  }
  await sendValidatedEmails(null)
}

/**
 * Send each validated email, one after the other, now or at the time accepted.
 * @param sendAt - When to send them (the time the API proposed), null to send them now.
 * @returns A promise resolved once every email left, was planned or was refused.
 */
async function sendValidatedEmails(sendAt: string | null): Promise<void> {
  review.value.step = 'sending'
  review.value.plannedSendAt = sendAt
  for (const email of validatedEmails.value) {
    try {
      await SiteCareService.sendMessage(email.siteId, {
        with_page_link: true,
        subject: email.subject,
        body: email.body,
        send_at: sendAt,
      })
      email.sendOutcome = { hasLeft: true, sentence: sendAt === null ? 'Envoyé' : 'Programmé' }
    } catch (error: unknown) {
      email.sendOutcome = {
        hasLeft: false,
        sentence: SiteCareService.failureMessage(error, 'Le mail n’est pas parti.'),
      }
    }
  }
  review.value.step = 'done'
}

onMounted((): void => {
  isReviewMounted = true
  review.value.emails.forEach((email: SiteCareReviewedEmail): void => {
    if (email.status === 'writing') {
      email.status = 'waiting'
    }
  })
  startWaitingWritings()
})

onBeforeUnmount((): void => {
  isReviewMounted = false
  const stoppedControllers: AbortController[] = [...writingControllers.values()]
  writingControllers.clear()
  stoppedControllers.forEach((controller: AbortController): void => controller.abort())
})
</script>
