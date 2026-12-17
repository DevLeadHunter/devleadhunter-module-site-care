<template>
  <div class="app-screen @4xl:mx-0" :class="shouldUseTwoColumnsOnWidePage ? '@4xl:max-w-6xl' : '@4xl:max-w-2xl'">
    <button v-if="step === 'mail'" type="button" class="app-screen-back" :disabled="isSending" @click="leaveMail">
      <UIcon name="i-lucide-chevron-left" class="size-5" aria-hidden="true" />
      Fiche
    </button>
    <SiteCareBackLink
      v-else
      :to="backDestination.to"
      :should-go-back-in-history="backDestination.shouldGoBackInHistory"
    >
      {{ backDestination.label }}
    </SiteCareBackLink>

    <UiLoader v-if="site === null && isLoadingSite" label="Chargement…" />

    <SiteCareLoadFailure v-else-if="site === null" message="Ce site ne se charge pas" @retry="loadSite" />

    <template v-else>
      <div>
        <h1 class="app-screen-title">{{ site.business_name }}</h1>
        <p class="app-screen-sub">{{ site.place_label }}</p>
      </div>

      <template v-if="step === 'finding'">
        <div
          class="contents"
          :class="{
            '@4xl:grid @4xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)] @4xl:grid-rows-[auto_1fr] @4xl:gap-x-8 @4xl:gap-y-4':
              shouldUseTwoColumnsOnWidePage,
          }"
        >
          <template v-if="hasEmailHistory">
            <SiteCareTimeline
              v-if="site.timeline.length > 0"
              class="mt-2 @4xl:col-start-2 @4xl:row-start-1 @4xl:mt-0"
              :steps="site.timeline"
            />
            <div class="contents @4xl:col-start-1 @4xl:row-span-2 @4xl:row-start-1 @4xl:flex @4xl:flex-col @4xl:gap-4">
              <SiteCareMailCard
                v-for="(reply, replyIndex) in site.replies"
                :key="`reply-${replyIndex}`"
                :label="reply.label"
                recipient-email=""
                subject=""
                :body="reply.text"
              />
              <SiteCareMailCard
                v-for="mail in site.mails"
                :key="mail.kind"
                :label="mail.label"
                :recipient-email="mail.recipient_email"
                :subject="mail.subject"
                :body="mail.body"
              />
            </div>
          </template>

          <template v-else>
            <div class="flex flex-col items-start gap-3 @4xl:col-start-1 @4xl:row-span-2 @4xl:row-start-1">
              <SiteCareIssueTag :kind="site.lead.kind" :label="site.lead.kind_label" :tone="site.lead.tone" />
              <h2 class="text-lg leading-snug font-semibold text-[var(--app-ink)]">{{ site.title }}</h2>
              <SiteCareProofPhoto v-if="proof !== null" :proof="proof" :business-name="site.business_name" />
            </div>

            <div class="contents @4xl:col-start-2 @4xl:row-start-1 @4xl:flex @4xl:flex-col @4xl:gap-4">
              <div class="rounded-2xl border border-[var(--app-line)] bg-[var(--app-surface)] px-5">
                <div
                  v-if="site.offer_label !== null && site.price_label !== null"
                  class="flex min-h-14 items-center gap-3 py-2.5 text-[15px] text-[var(--app-ink)] not-first:border-t not-first:border-[var(--app-line)]"
                >
                  <span class="min-w-0 flex-1">{{ site.offer_label }}</span>
                  <b class="shrink-0 text-lg font-semibold">{{ site.price_label }}</b>
                </div>
                <form
                  v-if="isEmailFormOpen"
                  class="flex min-h-14 items-center gap-3 py-2.5 text-[15px] text-[var(--app-ink)] not-first:border-t not-first:border-[var(--app-line)]"
                  @submit.prevent="saveEmail"
                >
                  <input
                    v-model="emailDraft"
                    type="email"
                    inputmode="email"
                    autocomplete="off"
                    autocapitalize="off"
                    spellcheck="false"
                    placeholder="contact@exemple.fr"
                    aria-label="Son adresse e-mail"
                    class="h-11 min-w-0 flex-1 border-0 bg-transparent text-base text-[var(--app-ink)] outline-none placeholder:text-[var(--app-ink-soft)]"
                  />
                  <button
                    type="submit"
                    class="app-btn-secondary h-11 shrink-0"
                    :disabled="!canSaveEmail || pendingAction !== null"
                  >
                    Enregistrer
                  </button>
                </form>
                <div
                  v-else
                  class="flex min-h-14 items-center gap-3 py-2.5 text-[15px] text-[var(--app-ink)] not-first:border-t not-first:border-[var(--app-line)]"
                >
                  <span
                    class="min-w-0 flex-1 [overflow-wrap:anywhere]"
                    :class="{ 'text-[var(--app-ink-soft)]': !site.email }"
                  >
                    {{ site.email ?? 'Pas d’adresse e-mail' }}
                  </span>
                  <button
                    type="button"
                    class="-mr-3 flex size-11 shrink-0 cursor-pointer items-center justify-center rounded-full text-[var(--app-ink-soft)] hover:text-[var(--app-ink)]"
                    :aria-label="site.email ? 'Corriger son adresse' : 'Saisir son adresse'"
                    @click="openEmailForm"
                  >
                    <UIcon name="i-lucide-pencil" class="size-4" aria-hidden="true" />
                  </button>
                </div>
                <a
                  :href="site.website"
                  target="_blank"
                  rel="noopener"
                  class="flex min-h-14 items-center gap-3 py-2.5 text-[15px] text-[var(--app-ink)] not-first:border-t not-first:border-[var(--app-line)]"
                >
                  <span class="min-w-0 flex-1 [overflow-wrap:anywhere]">{{ site.domain }}</span>
                  <UIcon
                    name="i-lucide-arrow-up-right"
                    class="size-4 shrink-0 text-[var(--app-ink-soft)]"
                    aria-hidden="true"
                  />
                </a>
                <div
                  v-if="site.also"
                  class="flex min-h-14 items-center gap-3 py-2.5 text-[15px] text-[var(--app-ink-soft)] not-first:border-t not-first:border-[var(--app-line)]"
                >
                  {{ site.also }}
                </div>
              </div>

              <p v-if="refusalSentence !== null" class="app-screen-sub">{{ refusalSentence }}</p>
            </div>
          </template>

          <div class="contents @4xl:col-start-2 @4xl:row-start-2 @4xl:flex @4xl:flex-col @4xl:gap-4">
            <SiteCareCarePlanDetails
              v-if="isCarePlanShown"
              v-model:monthly-euros="carePlanMonthlyEuros"
              class="rounded-2xl border border-[var(--app-line)] bg-[var(--app-surface)] p-5"
              :care-plan-summary="carePlanSummary"
              :is-form-open="isCarePlanFormOpen"
              :can-start="canStartCarePlan"
              :is-starting="pendingAction === 'start-care-plan'"
              :is-action-pending="pendingAction !== null"
              @start="startCarePlan"
            />

            <p v-if="actionFailureMessage !== null" class="text-center text-sm text-[var(--app-red)]" role="alert">
              {{ actionFailureMessage }}
            </p>

            <div class="flex flex-col">
              <button v-if="canOfferCarePlan" type="button" class="app-link-quiet" @click="openCarePlanForm">
                Passer en suivi mensuel
              </button>
              <button
                v-if="site.care_plan !== null"
                type="button"
                class="app-link-quiet"
                :disabled="pendingAction !== null"
                @click="stopCarePlanModal?.open()"
              >
                Arrêter le suivi mensuel
              </button>
              <button
                type="button"
                class="app-link-quiet"
                :disabled="pendingAction !== null"
                @click="stopContactingModal?.open()"
              >
                {{ SITE_CARE_STOP_CONTACTING_LABEL }}
              </button>
            </div>

            <SiteCareActionBar v-if="mainAction !== null">
              <button
                type="button"
                class="app-btn-lg"
                :class="mainAction.isSecondary ? 'app-btn-secondary' : 'app-btn-primary'"
                :disabled="pendingAction !== null"
                @click="mainAction.run"
              >
                <UIcon
                  v-if="mainAction.pendingAction !== null && pendingAction === mainAction.pendingAction"
                  name="i-lucide-loader-circle"
                  class="size-4 animate-spin motion-reduce:animate-none"
                  aria-hidden="true"
                />
                {{ mainAction.label }}
              </button>
            </SiteCareActionBar>
          </div>
        </div>
      </template>

      <template v-else-if="step === 'mail' && currentMail !== null">
        <SiteCareMailCard
          v-model:feedback="series.feedbackDraft"
          class="mt-2"
          :recipient-email="currentMail.recipientEmail"
          :subject="currentMail.subject"
          :body="currentMail.body"
          :is-written-by-model="currentMail.isWrittenByModel"
          :is-writing="currentMail.status === 'writing' || currentMail.status === 'waiting'"
          :failure-message="currentMail.failureMessage"
          :is-feedback-open="series.isFeedbackOpen"
          @rewrite="rewriteCurrentMail"
        />
        <p v-if="currentMail.sendRefusal !== null" class="text-center text-sm text-[var(--app-red)]" role="alert">
          {{ currentMail.sendRefusal }}
        </p>
        <button
          v-if="isCurrentMailReady && !isSending"
          type="button"
          class="app-link-quiet"
          :aria-expanded="series.isFeedbackOpen"
          @click="toggleFeedback"
        >
          Réécrire
        </button>
        <SiteCareActionBar is-stacked>
          <button
            v-if="currentMail.status === 'failed'"
            type="button"
            class="app-btn-primary app-btn-lg"
            @click="retryCurrentMail"
          >
            Réessayer
          </button>
          <UiEmailSendChoice
            v-else
            has-large-buttons
            :is-disabled="!isCurrentMailReady"
            :is-sending="isSending"
            @send="sendMail"
          />
        </SiteCareActionBar>
      </template>

      <template v-else-if="step === 'outcome' || step === 'removed'">
        <SiteCareDoneMark :title="step === 'removed' ? 'Site retiré de vos listes' : outcomeTitle" />
        <SiteCareActionBar>
          <SiteCareReturnLink
            :to="backDestination.to"
            :should-go-back-in-history="backDestination.shouldGoBackInHistory"
            class="app-btn-primary app-btn-lg"
          >
            {{ backDestination.returnLabel }}
          </SiteCareReturnLink>
        </SiteCareActionBar>
      </template>
    </template>

    <UiConfirmModal
      ref="stopContactingModal"
      :title="SITE_CARE_STOP_CONTACTING_LABEL"
      :message="`${site?.business_name ?? 'Ce site'} sort de vos listes et n’est plus relu.`"
      confirm-text="Ne plus le contacter"
      cancel-text="Annuler"
      @confirm="removeSite"
    />
    <UiConfirmModal
      ref="stopCarePlanModal"
      title="Arrêter le suivi mensuel"
      :message="`Le site de ${site?.business_name ?? 'ce client'} n’est plus regardé chaque mois.`"
      confirm-text="Arrêter le suivi"
      cancel-text="Annuler"
      @confirm="stopCarePlan"
    />
  </div>
</template>

<script lang="ts" setup>
import type { ComputedRef, PropType, Ref } from 'vue'
import type { UseDashboardScrollReturn, UseToastReturn } from '~/types/Composables'
import type { UiConfirmModalHandle } from '~/types/UiConfirmModal'
import type { SiteCareBackDestination } from '../../types/SiteCareBackLink'
import type { SiteCareMailSeriesOutcome, UseSiteCareMailSeriesReturn } from '../../types/SiteCareMailSeries'
import type { SiteCareSettings } from '../../types/SiteCareSettings'
import type { SiteCareMailKind, SiteCareProof, SiteCareSiteDetail } from '../../types/SiteCareSite'
import type {
  SiteCareSiteSheetAction,
  SiteCareSiteSheetActionOutcome,
  SiteCareSiteSheetMainAction,
  SiteCareSiteSheetProps,
  SiteCareSiteSheetStep,
} from '../../types/SiteCareSiteSheet'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useDashboardScroll } from '~/composables/useDashboardScroll'
import { useToast } from '~/composables/useToast'
import { formatEuros } from '~/utils/currency'
import { formatLongMonthDate } from '~/utils/date'
import { FieldsValidation } from '~/utils/fieldsValidation'
import { useSiteCareMailSeries } from '../../composables/useSiteCareMailSeries'
import {
  SITE_CARE_PROOF_POLL_INTERVAL_MILLISECONDS,
  SITE_CARE_PROOF_POLL_LIMIT,
  SITE_CARE_SHEET_MAIL_STATE_KEY,
} from '../../constants/siteCareMails'
import { SITE_CARE_STOP_CONTACTING_LABEL } from '../../constants/siteCareModule'
import { SiteCareService } from '../../services/siteCareService'
import { SiteCareMailWording } from '../../utils/siteCareMailWording'
import { SiteCareRouteValues } from '../../utils/siteCareRouteValues'

const props: SiteCareSiteSheetProps = defineProps({
  siteId: {
    type: Number as PropType<number | null>,
    default: null,
  },
  defaultBackDestination: {
    type: Object as PropType<SiteCareBackDestination>,
    required: true,
  },
  ownSectionPath: {
    type: String,
    required: true,
  },
})

const toast: UseToastReturn = useToast()
const { scrollToTop }: UseDashboardScrollReturn = useDashboardScroll()
const {
  series,
  currentMail,
  isCurrentMailReady,
  startSeries,
  validateCurrentMail,
  toggleFeedback,
  rewriteCurrentMail,
  retryCurrentMail,
  reviewMailsAgain,
  sendValidatedMails,
  stopWritings,
}: UseSiteCareMailSeriesReturn = useSiteCareMailSeries(SITE_CARE_SHEET_MAIL_STATE_KEY)

const CENTS_PER_EURO: number = 100

let proofPollTimer: ReturnType<typeof setTimeout> | null = null
let proofPollCount: number = 0

const site: Ref<SiteCareSiteDetail | null> = ref(null)
const isLoadingSite: Ref<boolean> = ref(true)
const step: Ref<SiteCareSiteSheetStep> = ref('finding')
const proof: Ref<SiteCareProof | null> = ref(null)
const writtenMailKind: Ref<SiteCareMailKind> = ref('first')
const outcomeTitle: Ref<string> = ref('')
const pendingAction: Ref<SiteCareSiteSheetAction | null> = ref(null)
const actionFailureMessage: Ref<string | null> = ref(null)
const isEmailFormOpen: Ref<boolean> = ref(false)
const emailDraft: Ref<string> = ref('')
const isCarePlanFormOpen: Ref<boolean> = ref(false)
const carePlanMonthlyEuros: Ref<number | null> = ref(null)
const stopContactingModal: Ref<UiConfirmModalHandle | null> = ref(null)
const stopCarePlanModal: Ref<UiConfirmModalHandle | null> = ref(null)
const backDestination: Ref<SiteCareBackDestination> = ref(props.defaultBackDestination)

const hasEmailHistory: ComputedRef<boolean> = computed(
  (): boolean => site.value !== null && (site.value.stage === 'contacted' || site.value.stage === 'scheduled'),
)

const canShowProofPhoto: ComputedRef<boolean> = computed((): boolean => site.value?.lead.kind === 'hack')

const shouldUseTwoColumnsOnWidePage: ComputedRef<boolean> = computed(
  (): boolean => step.value === 'finding' && (hasEmailHistory.value || canShowProofPhoto.value),
)

const isSending: ComputedRef<boolean> = computed((): boolean => series.value.phase === 'sending')

const canSaveEmail: ComputedRef<boolean> = computed(
  (): boolean => FieldsValidation.isEmail(emailDraft.value) && emailDraft.value.trim() !== (site.value?.email ?? ''),
)

const refusalSentence: ComputedRef<string | null> = computed((): string | null => {
  if (site.value === null || site.value.email === null || site.value.can_send || site.value.message === null) {
    return null
  }
  return site.value.send_refusal
})

const isCarePlanShown: ComputedRef<boolean> = computed(
  (): boolean => site.value !== null && (site.value.care_plan !== null || isCarePlanFormOpen.value),
)

const canOfferCarePlan: ComputedRef<boolean> = computed(
  (): boolean =>
    site.value !== null &&
    site.value.stage === 'contacted' &&
    site.value.state.key !== 'do_not_contact' &&
    site.value.care_plan === null &&
    !isCarePlanFormOpen.value,
)

const canStartCarePlan: ComputedRef<boolean> = computed(
  (): boolean =>
    typeof carePlanMonthlyEuros.value === 'number' &&
    Number.isFinite(carePlanMonthlyEuros.value) &&
    carePlanMonthlyEuros.value > 0,
)

const carePlanSummary: ComputedRef<string | null> = computed((): string | null => {
  if (site.value === null || site.value.care_plan === null) {
    return null
  }
  const monthlyPrice: string = formatEuros(site.value.care_plan.monthly_price_cents)
  return `${monthlyPrice} par mois, depuis le ${formatLongMonthDate(site.value.care_plan.started_at)}.`
})

const mainAction: ComputedRef<SiteCareSiteSheetMainAction | null> = computed((): SiteCareSiteSheetMainAction | null => {
  const shownSite: SiteCareSiteDetail | null = site.value

  if (shownSite === null) {
    return null
  }
  if (shownSite.stage === 'scheduled') {
    return {
      label: 'Annuler l’envoi',
      isSecondary: true,
      pendingAction: 'cancel-scheduled-message',
      run: cancelScheduledMessage,
    }
  }
  if (shownSite.stage === 'contacted') {
    if (shownSite.scheduled_follow_up_label !== null) {
      return {
        label: 'Annuler la relance',
        isSecondary: true,
        pendingAction: 'cancel-scheduled-follow-up',
        run: cancelScheduledFollowUp,
      }
    }
    return shownSite.can_follow_up
      ? { label: 'Écrire une relance', isSecondary: false, pendingAction: null, run: writeFollowUp }
      : null
  }
  if (shownSite.can_send && shownSite.message !== null) {
    return { label: 'Écrire le mail', isSecondary: false, pendingAction: null, run: writeFirstMail }
  }
  if (shownSite.email === null && shownSite.message !== null) {
    return { label: 'Chercher son e-mail', isSecondary: false, pendingAction: 'find-email', run: findEmail }
  }
  return shownSite.tab === 'review'
    ? { label: 'Recontrôler le site', isSecondary: false, pendingAction: 'recheck', run: recheckSite }
    : null
})

/** Forget everything about the site shown before, so nothing of it lingers on the next one. */
function resetSheet(): void {
  stopWritings()
  stopProofPolling()
  proofPollCount = 0
  proof.value = null
  site.value = null
  step.value = 'finding'
  outcomeTitle.value = ''
  pendingAction.value = null
  actionFailureMessage.value = null
  isEmailFormOpen.value = false
  emailDraft.value = ''
  isCarePlanFormOpen.value = false
  carePlanMonthlyEuros.value = null
}

/**
 * Load the site asked for, then the photograph that proves its hack.
 * @returns A promise resolved once the site is shown, or its failure is.
 */
async function loadSite(): Promise<void> {
  const requestedSiteId: number | null = props.siteId
  isLoadingSite.value = true
  try {
    const loadedSite: SiteCareSiteDetail | null =
      requestedSiteId === null ? null : await SiteCareService.getSite(requestedSiteId)

    if (requestedSiteId === props.siteId) {
      site.value = loadedSite
      loadProof()
    }
  } catch {
    if (requestedSiteId === props.siteId) {
      site.value = null
    }
  } finally {
    if (requestedSiteId === props.siteId) {
      isLoadingSite.value = false
    }
  }
}

/** Stop looking again for the photograph being taken. */
function stopProofPolling(): void {
  if (proofPollTimer !== null) {
    clearTimeout(proofPollTimer)
    proofPollTimer = null
  }
}

/**
 * Read the photograph that proves the hack of the site shown, and look again in a few seconds while it is taken.
 * @returns A promise resolved once the photograph is shown; a failure keeps what is shown.
 */
async function loadProof(): Promise<void> {
  const shownSite: SiteCareSiteDetail | null = site.value
  stopProofPolling()
  if (shownSite === null || shownSite.lead.kind !== 'hack' || shownSite.stage === 'contacted') {
    return
  }
  const loadedProof: SiteCareProof | null = await SiteCareService.getSiteProof(shownSite.id).catch(
    (): SiteCareProof | null => proof.value,
  )

  if (shownSite.id !== site.value?.id) {
    return
  }
  proof.value = loadedProof
  if (loadedProof?.status === 'pending' && proofPollCount < SITE_CARE_PROOF_POLL_LIMIT) {
    proofPollTimer = setTimeout((): void => {
      proofPollCount += 1
      loadProof()
    }, SITE_CARE_PROOF_POLL_INTERVAL_MILLISECONDS)
  }
}

/**
 * Show the email of the site as the AI writes it.
 * @param mailKind - Its first email, or its one follow-up.
 */
function writeMail(mailKind: SiteCareMailKind): void {
  if (site.value === null) {
    return
  }
  actionFailureMessage.value = null
  writtenMailKind.value = mailKind
  startSeries([{ id: site.value.id, business_name: site.value.business_name, fact: site.value.title }], mailKind)
  step.value = 'mail'
  scrollToTop()
}

/** Show the first email of the site as the AI writes it. */
function writeFirstMail(): void {
  writeMail('first')
}

/** Show the one follow-up of the site as the AI writes it. */
function writeFollowUp(): void {
  writeMail('followup')
}

/** Go back from the email to the sheet; the email written is kept for the site. */
function leaveMail(): void {
  stopWritings()
  step.value = 'finding'
  scrollToTop()
}

/**
 * Send the email read, now or at the time picked, then say what it became.
 * @param sendAt - When to send it (the morning the API gave), null to send it now.
 * @returns A promise resolved once the email left or was planned, or its refusal is shown.
 */
async function sendMail(sendAt: string | null): Promise<void> {
  const sentSiteId: number | null = site.value?.id ?? null

  if (sentSiteId === null || !isCurrentMailReady.value) {
    return
  }
  validateCurrentMail()
  const outcome: SiteCareMailSeriesOutcome = await sendValidatedMails(sendAt)

  if (sentSiteId !== site.value?.id) {
    return
  }
  if (outcome.sentCount === 0) {
    await showSendRefusal(sentSiteId)
    return
  }
  outcomeTitle.value = SiteCareMailWording.buildSheetOutcomeLabel(writtenMailKind.value, outcome.scheduledLabel)
  step.value = 'outcome'
  scrollToTop()
  site.value = await SiteCareService.getSite(sentSiteId).catch((): SiteCareSiteDetail | null => site.value)
}

/**
 * Show why the email did not leave: on the sheet when the address was refused and taken off the site, so that
 * « Chercher son e-mail » shows, on the email otherwise.
 * @param sentSiteId - The site whose email did not leave.
 * @returns A promise resolved once the refusal is shown.
 */
async function showSendRefusal(sentSiteId: number): Promise<void> {
  const sendRefusal: string | null = currentMail.value?.sendRefusal ?? null
  const reloadedSite: SiteCareSiteDetail | null = await SiteCareService.getSite(sentSiteId).catch(
    (): SiteCareSiteDetail | null => null,
  )

  if (sentSiteId !== site.value?.id) {
    return
  }
  if (reloadedSite === null || reloadedSite.email !== null) {
    reviewMailsAgain()
    return
  }
  site.value = reloadedSite
  leaveMail()
  actionFailureMessage.value = sendRefusal
}

/**
 * Run one action on the site shown, then show the site as the API returned it.
 * @param action - The action, shown as pending meanwhile.
 * @param request - The call to make for the site.
 * @param failureFallback - The sentence to give when the API says nothing readable about a failure.
 * @returns The updated site, or the sentence saying why the action failed; neither when another action is pending.
 */
async function runSiteAction(
  action: SiteCareSiteSheetAction,
  request: (actedSiteId: number) => Promise<SiteCareSiteDetail>,
  failureFallback: string,
): Promise<SiteCareSiteSheetActionOutcome> {
  const actedSiteId: number | null = site.value?.id ?? null

  if (actedSiteId === null || pendingAction.value !== null) {
    return { updatedSite: null, failureMessage: null }
  }
  pendingAction.value = action
  actionFailureMessage.value = null
  try {
    const updatedSite: SiteCareSiteDetail = await request(actedSiteId)

    if (actedSiteId === site.value?.id) {
      site.value = updatedSite
    }
    return { updatedSite, failureMessage: null }
  } catch (error: unknown) {
    return { updatedSite: null, failureMessage: SiteCareService.failureMessage(error, failureFallback) }
  } finally {
    pendingAction.value = null
  }
}

/**
 * Call off the first email planned for the site; it can then be written again.
 * @returns A promise resolved once the email is called off, or the failure is shown.
 */
async function cancelScheduledMessage(): Promise<void> {
  const outcome: SiteCareSiteSheetActionOutcome = await runSiteAction(
    'cancel-scheduled-message',
    (actedSiteId: number): Promise<SiteCareSiteDetail> => SiteCareService.cancelScheduledMessage(actedSiteId),
    'L’envoi n’a pas pu être annulé.',
  )

  if (outcome.updatedSite !== null) {
    toast.success('Envoi annulé.')
    loadProof()
  }
  actionFailureMessage.value = outcome.failureMessage
}

/**
 * Call off the follow-up planned for the site; it can then be written again.
 * @returns A promise resolved once the follow-up is called off, or the failure is shown.
 */
async function cancelScheduledFollowUp(): Promise<void> {
  const outcome: SiteCareSiteSheetActionOutcome = await runSiteAction(
    'cancel-scheduled-follow-up',
    (actedSiteId: number): Promise<SiteCareSiteDetail> => SiteCareService.cancelScheduledFollowUp(actedSiteId),
    'La relance n’a pas pu être annulée.',
  )

  if (outcome.updatedSite !== null) {
    toast.success('Relance annulée.')
  }
  actionFailureMessage.value = outcome.failureMessage
}

/**
 * Look for the site's address on its own pages; the field to type it opens when none is found.
 * @returns A promise resolved once the result is shown.
 */
async function findEmail(): Promise<void> {
  const outcome: SiteCareSiteSheetActionOutcome = await runSiteAction(
    'find-email',
    (actedSiteId: number): Promise<SiteCareSiteDetail> => SiteCareService.findSiteEmail(actedSiteId),
    'La recherche de l’adresse n’a pas abouti.',
  )

  if (outcome.updatedSite !== null) {
    if (outcome.updatedSite.email === null) {
      toast.error('Aucune adresse sur son site.')
      openEmailForm()
    } else {
      toast.success('Adresse trouvée.')
    }
  }
  actionFailureMessage.value = outcome.failureMessage
}

/** Open the field that types or corrects the site's address. */
function openEmailForm(): void {
  emailDraft.value = site.value?.email ?? ''
  isEmailFormOpen.value = true
}

/**
 * Save the address typed or corrected by hand.
 * @returns A promise resolved once the address is saved, or the failure is shown.
 */
async function saveEmail(): Promise<void> {
  if (!canSaveEmail.value) {
    return
  }
  const typedEmail: string = emailDraft.value.trim()
  const outcome: SiteCareSiteSheetActionOutcome = await runSiteAction(
    'save-email',
    (actedSiteId: number): Promise<SiteCareSiteDetail> =>
      SiteCareService.updateSiteEmail(actedSiteId, { email: typedEmail }),
    'L’adresse n’a pas pu être enregistrée.',
  )

  if (outcome.updatedSite !== null) {
    isEmailFormOpen.value = false
    toast.success('Adresse enregistrée.')
  }
  actionFailureMessage.value = outcome.failureMessage
}

/**
 * Look at the site again from the outside.
 * @returns A promise resolved once the new check is shown, or the failure is.
 */
async function recheckSite(): Promise<void> {
  const outcome: SiteCareSiteSheetActionOutcome = await runSiteAction(
    'recheck',
    (actedSiteId: number): Promise<SiteCareSiteDetail> => SiteCareService.recheckSite(actedSiteId),
    'Le site n’a pas pu être recontrôlé.',
  )

  if (outcome.updatedSite !== null) {
    toast.success('Site recontrôlé.')
    loadProof()
  }
  actionFailureMessage.value = outcome.failureMessage
}

/**
 * Open the small form that starts the monthly follow-up, its price prefilled with the one of the settings.
 * @returns A promise resolved once the price is prefilled, or left empty when the settings cannot be read.
 */
async function openCarePlanForm(): Promise<void> {
  isCarePlanFormOpen.value = true
  if (carePlanMonthlyEuros.value !== null) {
    return
  }
  const settings: SiteCareSettings | null = await SiteCareService.getSettings().catch((): null => null)

  if (settings !== null && carePlanMonthlyEuros.value === null) {
    carePlanMonthlyEuros.value = settings.monthly_price_cents / CENTS_PER_EURO
  }
}

/**
 * Put the site in monthly follow-up at the price typed.
 * @returns A promise resolved once the follow-up started, or the failure is shown.
 */
async function startCarePlan(): Promise<void> {
  const monthlyEuros: number | null = carePlanMonthlyEuros.value

  if (!canStartCarePlan.value || monthlyEuros === null) {
    return
  }
  const outcome: SiteCareSiteSheetActionOutcome = await runSiteAction(
    'start-care-plan',
    (actedSiteId: number): Promise<SiteCareSiteDetail> =>
      SiteCareService.startCarePlan(actedSiteId, { monthly_price_cents: Math.round(monthlyEuros * CENTS_PER_EURO) }),
    'Le suivi mensuel n’a pas pu démarrer.',
  )

  if (outcome.updatedSite !== null) {
    isCarePlanFormOpen.value = false
    toast.success('Suivi mensuel démarré.')
  }
  actionFailureMessage.value = outcome.failureMessage
}

/**
 * Stop the monthly follow-up of the site, once confirmed, then read the site again.
 * @returns A promise resolved once the follow-up stopped, or the failure is shown.
 */
async function stopCarePlan(): Promise<void> {
  const carePlanId: number | null = site.value?.care_plan?.id ?? null

  if (carePlanId === null) {
    return
  }
  const outcome: SiteCareSiteSheetActionOutcome = await runSiteAction(
    'stop-care-plan',
    async (actedSiteId: number): Promise<SiteCareSiteDetail> => {
      await SiteCareService.stopCarePlan(carePlanId)
      return SiteCareService.getSite(actedSiteId)
    },
    'L’arrêt du suivi n’a pas pu être confirmé.',
  )

  if (outcome.updatedSite !== null) {
    toast.success('Suivi arrêté.')
  }
  actionFailureMessage.value = outcome.failureMessage
}

/**
 * Take the site out of every list, once confirmed.
 * @returns A promise resolved once the site is removed, or the failure is shown.
 */
async function removeSite(): Promise<void> {
  const removedSiteId: number | null = site.value?.id ?? null

  if (removedSiteId === null || pendingAction.value !== null) {
    return
  }
  pendingAction.value = 'remove'
  actionFailureMessage.value = null
  try {
    await SiteCareService.removeSite(removedSiteId)
    step.value = 'removed'
    scrollToTop()
  } catch (error: unknown) {
    actionFailureMessage.value = SiteCareService.failureMessage(error, 'Le site n’a pas pu être retiré.')
  } finally {
    pendingAction.value = null
  }
}

watch(
  (): number | null => props.siteId,
  async (): Promise<void> => {
    resetSheet()
    backDestination.value = SiteCareRouteValues.readBackDestination(props.defaultBackDestination, props.ownSectionPath)
    scrollToTop()
    await loadSite()
  },
)

onMounted(async (): Promise<void> => {
  backDestination.value = SiteCareRouteValues.readBackDestination(props.defaultBackDestination, props.ownSectionPath)
  await loadSite()
})

onBeforeUnmount(stopProofPolling)
</script>
