<template>
  <div class="flex min-h-full flex-col gap-7">
    <div class="flex items-center justify-between gap-4">
      <SiteCareBackLink :to="backDestination.to" :should-go-back-in-history="backDestination.shouldGoBackInHistory">
        {{ backDestination.label }}
      </SiteCareBackLink>
      <div v-if="queuePosition !== null" class="flex items-center gap-1">
        <span class="text-sm text-[var(--app-ink-soft)]">Site {{ queuePosition }} sur {{ queuedSiteIds.length }}</span>
        <NuxtLink
          v-if="nextQueuedSiteRoute !== null && isSiteStillToHandle"
          :to="nextQueuedSiteRoute"
          class="inline-flex h-11 w-11 items-center justify-center rounded-full text-[var(--app-ink-soft)] transition-colors hover:bg-[var(--app-surface-2)] hover:text-[var(--app-ink)]"
          aria-label="Passer au site suivant sans écrire"
          title="Passer au site suivant sans écrire"
        >
          <UIcon name="i-lucide-chevron-right" class="h-5 w-5" />
        </NuxtLink>
      </div>
    </div>

    <UiLoader v-if="site === null && isLoadingSite" label="Chargement du site…" />

    <UiEmptyState
      v-else-if="site === null"
      title="Ce site n’a pas pu être chargé"
      description="Il a peut-être été retiré de vos prospects. Revenez à la liste, ou réessayez."
    >
      <template #action>
        <button type="button" class="app-btn-secondary" @click="loadSite">
          <UIcon name="i-lucide-refresh-cw" class="h-4 w-4" />
          Réessayer
        </button>
      </template>
    </UiEmptyState>

    <div v-else class="flex flex-wrap items-start gap-7">
      <div class="flex min-w-0 flex-[999_1_30rem] flex-col gap-5">
        <SiteCarePageHeader :title="site.business_name" :description="tradeAndCityLabel" has-large-title />

        <SiteCareFindingCard
          v-if="step === 'finding'"
          :site="site"
          :screenshots="screenshots"
          :is-rechecking="pendingAction === 'recheck'"
          :is-action-pending="pendingAction !== null"
          @recheck="recheckSite"
        />

        <SiteCareEmailEditorCard
          v-else-if="step === 'message'"
          v-model:subject="subject"
          v-model:body="body"
          :recipient-label="recipientLabel"
          :signature-name="signatureName"
          :is-written-by-model="isWrittenByModel"
          :is-drafting="isDrafting"
          :has-writing-started="hasWritingStarted"
          :is-sending="isSending"
          :draft-failure-message="draftFailureMessage"
          :page-url="site.page_url"
          @rewrite="rewriteEmail"
        />

        <SiteCareOutcomeCard
          v-else-if="step === 'sent'"
          :title="sentOutcomeTitle"
          :description="sentOutcomeDescription"
        />

        <SiteCareOutcomeCard
          v-else-if="step === 'removed'"
          title="Retiré de vos prospects"
          :description="`${site.business_name} sort de la liste. Son site ne sera plus relu.`"
          :has-check-mark="false"
        />
      </div>

      <SiteCareStepActionCard
        class="flex-[1_1_22rem] @4xl:max-w-[26rem]"
        :title="stepTitle"
        :step-count="isWritingFlowShown ? WRITING_STEPS.length : 0"
        :reached-step-count="writingStepNumber"
      >
        <SiteCareOfferList
          v-if="site.offer.length > 0 && step !== 'removed'"
          :offer-lines="site.offer"
          :monthly-label="site.monthly_label"
        />

        <SiteCareProspectEmail
          v-if="step === 'finding' && site.message !== null"
          v-model:email-draft="emailDraft"
          :email="site.email"
          :email-source-label="site.email_source_label"
          :email-search-result="emailSearchResult"
          :is-form-open="isEmailFormOpen"
          :can-save="canSaveEmail"
          :is-saving="pendingAction === 'save-email'"
          :is-action-pending="pendingAction !== null"
          @open-form="openEmailForm"
          @save="saveEmail"
        />

        <p v-if="refusalSentence" class="text-[15px] leading-relaxed text-[var(--app-ink-soft)]">
          {{ refusalSentence }}
        </p>

        <SiteCareSentMessageList
          v-if="site.sent_messages.length > 0 && step !== 'removed'"
          :sent-messages="site.sent_messages"
        />

        <SiteCareCarePlanDetails
          v-if="isCarePlanShown && step !== 'removed'"
          v-model:monthly-euros="carePlanMonthlyEuros"
          :care-plan-summary="carePlanSummary"
          :is-form-open="isCarePlanFormOpen"
          :can-start="canStartCarePlan"
          :is-starting="pendingAction === 'start-care-plan'"
          :is-action-pending="pendingAction !== null"
          @start="startCarePlan"
        />

        <p v-if="actionFailureMessage" class="text-sm leading-relaxed text-[var(--app-red)]" role="alert">
          {{ actionFailureMessage }}
        </p>

        <div class="flex flex-col gap-2.5">
          <template v-if="step === 'finding'">
            <SiteCareButton
              v-if="site.scheduled_message_label !== null"
              variant="secondary"
              size="large"
              class="w-full"
              leading-icon="i-lucide-x"
              :is-disabled="pendingAction !== null"
              :is-loading="pendingAction === 'cancel-scheduled-message'"
              @click="cancelScheduledMessage"
            >
              Annuler l’envoi programmé
            </SiteCareButton>
            <SiteCareButton
              v-if="canWrite"
              size="large"
              class="w-full"
              trailing-icon="i-lucide-arrow-right"
              @click="goToStep('message')"
            >
              Écrire le message
            </SiteCareButton>
            <SiteCareButton
              v-else-if="isEmailMissing"
              size="large"
              class="w-full"
              leading-icon="i-lucide-search"
              :is-disabled="pendingAction !== null"
              :is-loading="pendingAction === 'find-email'"
              @click="findEmail"
            >
              Chercher son email
            </SiteCareButton>
            <SiteCareButton
              v-else-if="site.tab === 'review'"
              size="large"
              class="w-full"
              leading-icon="i-lucide-refresh-cw"
              :is-disabled="pendingAction !== null"
              :is-loading="pendingAction === 'recheck'"
              @click="recheckSite"
            >
              Recontrôler le site
            </SiteCareButton>
            <SiteCareButton
              v-if="isEmailMissing && !isEmailFormOpen"
              variant="secondary"
              size="large"
              class="w-full"
              @click="openEmailForm"
            >
              La saisir à la main
            </SiteCareButton>
            <SiteCareButton
              v-if="canOfferCarePlan"
              variant="secondary"
              size="large"
              class="w-full"
              leading-icon="i-lucide-repeat"
              @click="openCarePlanForm"
            >
              Passer en suivi mensuel
            </SiteCareButton>
            <SiteCareButton
              v-if="site.care_plan !== null"
              variant="secondary"
              size="large"
              class="w-full"
              :is-disabled="pendingAction !== null"
              :is-loading="pendingAction === 'stop-care-plan'"
              @click="stopCarePlanConfirmModal?.open()"
            >
              Arrêter le suivi
            </SiteCareButton>
            <SiteCareButton
              variant="secondary"
              size="large"
              class="w-full"
              :is-disabled="pendingAction !== null"
              :is-loading="pendingAction === 'remove'"
              @click="removeConfirmModal?.open()"
            >
              Retirer de la liste
            </SiteCareButton>
          </template>

          <template v-else-if="step === 'message'">
            <p v-if="sendFailureMessage" class="text-sm leading-relaxed text-[var(--app-red)]" role="alert">
              {{ sendFailureMessage }}
            </p>
            <div
              v-if="sendTimeProposal !== null"
              class="flex flex-col gap-2.5"
              role="group"
              aria-labelledby="site-care-send-time-question"
            >
              <div class="flex items-start gap-2">
                <div class="flex min-w-0 flex-1 flex-col gap-0.5">
                  <p id="site-care-send-time-question" class="text-[15px] font-medium text-[var(--app-ink)]">
                    Programmer l’envoi pour {{ sendTimeProposal.suggested_label }} ?
                  </p>
                  <p class="text-sm text-[var(--app-ink-soft)]">
                    Le soir, le dimanche ou un jour férié, un mail a moins de chances d’être lu.
                  </p>
                </div>
                <button
                  type="button"
                  class="flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-lg text-[var(--app-ink-soft)] hover:bg-[var(--app-surface-2)] hover:text-[var(--app-ink)] pointer-coarse:size-11"
                  aria-label="Fermer la proposition"
                  :disabled="isSending"
                  @click="dismissSendTimeProposal"
                >
                  <UIcon name="i-lucide-x" class="h-4 w-4" />
                </button>
              </div>
              <SiteCareButton
                variant="secondary"
                size="large"
                class="w-full"
                :is-disabled="isSending"
                :is-loading="isSending && !isSchedulingEmail"
                @click="sendWrittenEmail(null)"
              >
                Envoyer maintenant
              </SiteCareButton>
              <SiteCareButton
                size="large"
                class="w-full"
                leading-icon="i-lucide-calendar-clock"
                :is-disabled="isSending"
                :is-loading="isSending && isSchedulingEmail"
                @click="sendWrittenEmail(sendTimeProposal.suggested_send_at)"
              >
                Programmer
              </SiteCareButton>
            </div>
            <SiteCareButton
              v-else
              size="large"
              class="w-full"
              leading-icon="i-lucide-send"
              :is-disabled="!canSend || !site.can_send"
              :is-loading="isSending || isCheckingSendTime"
              @click="sendWrittenEmailOrProposeLater"
            >
              Envoyer par email
            </SiteCareButton>
            <SiteCareButton
              variant="secondary"
              size="large"
              class="w-full"
              leading-icon="i-lucide-arrow-left"
              :is-disabled="isSending"
              @click="goToStep('finding')"
            >
              Revenir au constat
            </SiteCareButton>
          </template>

          <template v-else>
            <SiteCareButton
              v-if="nextQueuedSiteRoute !== null"
              :to="nextQueuedSiteRoute"
              size="large"
              class="w-full"
              trailing-icon="i-lucide-arrow-right"
            >
              Site suivant
            </SiteCareButton>
            <SiteCareButton
              :to="SITE_CARE_SECTION_PATH"
              :variant="nextQueuedSiteRoute !== null ? 'secondary' : 'primary'"
              size="large"
              class="w-full"
            >
              Revenir à mes prospects
            </SiteCareButton>
          </template>
        </div>
      </SiteCareStepActionCard>
    </div>

    <UiConfirmModal
      ref="removeConfirmModal"
      title="Retirer de la liste"
      :message="removeConfirmMessage"
      confirm-text="Retirer"
      cancel-text="Annuler"
      @confirm="removeSite"
    />
    <UiConfirmModal
      ref="stopCarePlanConfirmModal"
      title="Arrêter le suivi"
      :message="stopCarePlanConfirmMessage"
      confirm-text="Arrêter le suivi"
      cancel-text="Annuler"
      @confirm="stopCarePlan"
    />
  </div>
</template>

<script lang="ts" setup>
import type { ComputedRef, Ref } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import type { NotificationCaseScreenshots } from '~/services/notificationsService'
import type { UseDashboardScrollReturn, UseEmailDraftReturn, UseToastReturn } from '~/types/Composables'
import type { UiConfirmModalHandle } from '~/types/UiConfirmModal'
import type { UseSiteCareWritingQueueReturn } from '../../../../composables/useSiteCareWritingQueue'
import type { SiteCareBackDestination, SiteCareBackDestinationRule } from '../../../../types/SiteCareBackLink'
import type { SiteCareSettings } from '../../../../types/SiteCareSettings'
import type { SiteCareSiteDetail } from '../../../../types/SiteCareSite'
import type {
  SiteCareSiteAction,
  SiteCareSiteActionOutcome,
  SiteCareSiteOutcomeStep,
  SiteCareSitePageStep,
  SiteCareSiteWritingStep,
} from '../../../../types/SiteCareSitePage'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useDashboardScroll } from '~/composables/useDashboardScroll'
import { useEmailDraft } from '~/composables/useEmailDraft'
import { useToast } from '~/composables/useToast'
import { formatEuros } from '~/utils/currency'
import { formatLongMonthDate } from '~/utils/date'
import { FieldsValidation } from '~/utils/fieldsValidation'
import { useSiteCareWritingQueue } from '../../../../composables/useSiteCareWritingQueue'
import {
  SITE_CARE_BACK_DESTINATION_RULES,
  SITE_CARE_PROSPECTS_BACK_DESTINATION,
  SITE_CARE_PROSPECTS_LABEL,
  SITE_CARE_SECTION_PATH,
  SITE_CARE_SITES_PATH,
  SITE_CARE_WRITING_QUEUE_QUERY,
} from '../../../../constants/siteCareModule'
import { SiteCareService } from '../../../../services/siteCareService'
import { SiteCareBusinessLabels } from '../../../../utils/siteCareBusinessLabels'

definePageMeta({ layout: 'dashboard', middleware: ['auth', 'site-care-module'] })

const route: ReturnType<typeof useRoute> = useRoute()
const toast: UseToastReturn = useToast()
const { scrollToTop }: UseDashboardScrollReturn = useDashboardScroll()
const { queuedSiteIds, ensureQueue }: UseSiteCareWritingQueueReturn = useSiteCareWritingQueue()
const {
  recipientLabel,
  subject,
  body,
  isWrittenByModel,
  signatureName,
  isDrafting,
  hasWritingStarted,
  isSending,
  isSchedulingEmail,
  isCheckingSendTime,
  sendTimeProposal,
  draftFailureMessage,
  sendFailureMessage,
  canSend,
  followEmail,
  rewriteEmail,
  saveChangesAndStopFollowing,
  sendOrProposeLater,
  send,
  dismissSendTimeProposal,
}: UseEmailDraftReturn = useEmailDraft()

const CENTS_PER_EURO: number = 100

const SCREENSHOT_POLL_INTERVAL_MS: number = 5000

const SCREENSHOT_POLL_LIMIT: number = 48

const WRITING_STEPS: SiteCareSiteWritingStep[] = ['finding', 'message']

const WRITING_STEP_NAMES: Record<SiteCareSiteWritingStep, string> = {
  finding: 'le constat',
  message: 'le message',
}

const OUTCOME_STEP_TITLES: Record<SiteCareSiteOutcomeStep, string> = {
  sent: 'Message envoyé',
  removed: 'Retiré de vos prospects',
}

const site: Ref<SiteCareSiteDetail | null> = ref(null)
const isLoadingSite: Ref<boolean> = ref(true)
const step: Ref<SiteCareSitePageStep> = ref('finding')
const screenshots: Ref<NotificationCaseScreenshots | null> = ref(null)
const sentLabel: Ref<string | null> = ref(null)
const pendingAction: Ref<SiteCareSiteAction | null> = ref(null)
const actionFailureMessage: Ref<string | null> = ref(null)
const isEmailFormOpen: Ref<boolean> = ref(false)
const emailDraft: Ref<string> = ref('')
const emailSearchResult: Ref<string | null> = ref(null)
const isCarePlanFormOpen: Ref<boolean> = ref(false)
const carePlanMonthlyEuros: Ref<number | null> = ref(null)
const removeConfirmModal: Ref<UiConfirmModalHandle | null> = ref(null)
const stopCarePlanConfirmModal: Ref<UiConfirmModalHandle | null> = ref(null)
const backDestination: Ref<SiteCareBackDestination> = ref<SiteCareBackDestination>(SITE_CARE_PROSPECTS_BACK_DESTINATION)

let screenshotPollTimer: ReturnType<typeof setTimeout> | null = null
let screenshotPollCount: number = 0

const pageTitle: ComputedRef<string> = computed(
  (): string => `${site.value?.business_name ?? 'Un prospect'} · DevLeadHunter`,
)

const siteId: ComputedRef<number | null> = computed((): number | null => {
  const rawSiteId: string | string[] | undefined = route.params.siteId
  const parsedSiteId: number = Number(Array.isArray(rawSiteId) ? rawSiteId[0] : rawSiteId)
  return Number.isInteger(parsedSiteId) && parsedSiteId > 0 ? parsedSiteId : null
})

const isInWritingQueue: ComputedRef<boolean> = computed(
  (): boolean => route.query.queue === SITE_CARE_WRITING_QUEUE_QUERY.queue,
)

const queuePosition: ComputedRef<number | null> = computed((): number | null => {
  if (!isInWritingQueue.value || siteId.value === null) {
    return null
  }
  const queueIndex: number = queuedSiteIds.value.indexOf(siteId.value)
  return queueIndex === -1 ? null : queueIndex + 1
})

const nextQueuedSiteId: ComputedRef<number | null> = computed((): number | null => {
  if (!isInWritingQueue.value) {
    return null
  }
  const queueIndex: number = siteId.value === null ? -1 : queuedSiteIds.value.indexOf(siteId.value)
  const nextSiteIds: number[] = queuedSiteIds.value
    .slice(queueIndex + 1)
    .filter((queuedSiteId: number): boolean => queuedSiteId !== siteId.value)
  return nextSiteIds[0] ?? null
})

const nextQueuedSiteRoute: ComputedRef<RouteLocationRaw | null> = computed((): RouteLocationRaw | null =>
  nextQueuedSiteId.value === null
    ? null
    : { path: `${SITE_CARE_SITES_PATH}/${nextQueuedSiteId.value}`, query: SITE_CARE_WRITING_QUEUE_QUERY },
)

const tradeAndCityLabel: ComputedRef<string> = computed((): string =>
  site.value === null ? '' : SiteCareBusinessLabels.placeOf(site.value.trade_label, site.value.city),
)

const canWrite: ComputedRef<boolean> = computed(
  (): boolean => site.value !== null && site.value.message !== null && site.value.can_send,
)

const isEmailMissing: ComputedRef<boolean> = computed(
  (): boolean => site.value !== null && site.value.message !== null && site.value.email === null,
)

const isWritingFlowShown: ComputedRef<boolean> = computed(
  (): boolean =>
    step.value !== 'removed' &&
    (canWrite.value || isEmailMissing.value || step.value === 'message' || step.value === 'sent'),
)

const isSiteStillToHandle: ComputedRef<boolean> = computed(
  (): boolean => step.value === 'finding' || step.value === 'message',
)

const writingStepNumber: ComputedRef<number> = computed((): number => {
  const currentStep: SiteCareSitePageStep = step.value
  if (currentStep === 'sent' || currentStep === 'removed') {
    return WRITING_STEPS.length
  }
  return WRITING_STEPS.indexOf(currentStep) + 1
})

const stepTitle: ComputedRef<string> = computed((): string => {
  const currentStep: SiteCareSitePageStep = step.value
  if (currentStep === 'sent' && isEmailPlanned.value) {
    return 'Message programmé'
  }
  if (currentStep === 'sent' || currentStep === 'removed') {
    return OUTCOME_STEP_TITLES[currentStep]
  }
  if (!isWritingFlowShown.value) {
    return site.value?.state.label ?? ''
  }
  return `Étape ${writingStepNumber.value} sur ${WRITING_STEPS.length} : ${WRITING_STEP_NAMES[currentStep]}`
})

const refusalSentence: ComputedRef<string | null> = computed((): string | null => {
  if (step.value !== 'finding' || site.value === null || site.value.message === null || site.value.email === null) {
    return null
  }
  return site.value.can_send ? null : site.value.send_refusal
})

const canSaveEmail: ComputedRef<boolean> = computed(
  (): boolean => FieldsValidation.isEmail(emailDraft.value) && emailDraft.value.trim() !== (site.value?.email ?? ''),
)

const isCarePlanShown: ComputedRef<boolean> = computed(
  (): boolean =>
    site.value !== null &&
    (site.value.care_plan !== null || site.value.sent_messages.length > 0 || isCarePlanFormOpen.value),
)

const canOfferCarePlan: ComputedRef<boolean> = computed(
  (): boolean =>
    site.value !== null &&
    site.value.care_plan === null &&
    site.value.sent_messages.length > 0 &&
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

const isEmailPlanned: ComputedRef<boolean> = computed(
  (): boolean => (site.value?.scheduled_message_label ?? null) !== null,
)

const sentOutcomeTitle: ComputedRef<string> = computed(
  (): string => sentLabel.value ?? `Message envoyé à ${site.value?.business_name ?? 'ce prospect'}`,
)

const sentOutcomeDescription: ComputedRef<string> = computed((): string =>
  isEmailPlanned.value
    ? 'Il part à l’heure prévue. Jusque-là, « Annuler l’envoi programmé » sur cette fiche l’arrête.'
    : 'Il passe dans « Écrits ». Son ouverture et la réponse s’affichent dans « Suivi des emails ».',
)

const removeConfirmMessage: ComputedRef<string> = computed(
  (): string => `${site.value?.business_name ?? 'Ce prospect'} sort de vos prospects, et son site ne sera plus relu.`,
)

const stopCarePlanConfirmMessage: ComputedRef<string> = computed(
  (): string =>
    `Le suivi mensuel de ${site.value?.business_name ?? 'ce client'} s’arrête : son site n’est plus regardé chaque mois.`,
)

useSeoMeta({ title: pageTitle })

/**
 * Where « back » leads: the page just left in the dashboard (the assistant, the watch…), else « Mes prospects ».
 * Another site's sheet, left by « Site suivant », leads to the list rather than to the previous site.
 * @returns The page to go back to and its name.
 */
function readBackDestination(): SiteCareBackDestination {
  const previousPath: unknown = window.history.state?.back
  if (typeof previousPath !== 'string' || previousPath.startsWith(SITE_CARE_SITES_PATH)) {
    return SITE_CARE_PROSPECTS_BACK_DESTINATION
  }
  if (previousPath === SITE_CARE_SECTION_PATH || previousPath.startsWith(`${SITE_CARE_SECTION_PATH}?`)) {
    return { to: previousPath, label: SITE_CARE_PROSPECTS_LABEL, shouldGoBackInHistory: true }
  }
  const matchingRule: SiteCareBackDestinationRule | undefined = SITE_CARE_BACK_DESTINATION_RULES.find(
    (rule: SiteCareBackDestinationRule): boolean => previousPath.startsWith(rule.pathPrefix),
  )
  return matchingRule === undefined
    ? SITE_CARE_PROSPECTS_BACK_DESTINATION
    : { to: previousPath, label: matchingRule.label, shouldGoBackInHistory: true }
}

/** Forget everything about the site shown before, so nothing of it lingers on the next one. */
function resetPage(): void {
  saveChangesAndStopFollowing()
  stopScreenshotPolling()
  screenshotPollCount = 0
  screenshots.value = null
  sentLabel.value = null
  site.value = null
  step.value = 'finding'
  pendingAction.value = null
  actionFailureMessage.value = null
  isEmailFormOpen.value = false
  emailDraft.value = ''
  emailSearchResult.value = null
  isCarePlanFormOpen.value = false
  carePlanMonthlyEuros.value = null
}

/**
 * Read the walk of « Traiter les sites » when the page belongs to it; a failure only hides the counter.
 * @returns A promise resolved once the walk is read, or given up.
 */
async function loadWritingQueueIfWalking(): Promise<void> {
  if (isInWritingQueue.value) {
    await ensureQueue().catch((): void => undefined)
  }
}

/**
 * Load the site of the address, and the walk of « Traiter les sites » when the page belongs to it.
 * @returns A promise resolved once the site is shown, or its failure is.
 */
async function loadSite(): Promise<void> {
  const requestedSiteId: number | null = siteId.value
  isLoadingSite.value = true
  try {
    if (requestedSiteId === null) {
      site.value = null
      return
    }
    const [loadedSite]: [SiteCareSiteDetail, unknown] = await Promise.all([
      SiteCareService.getSite(requestedSiteId),
      loadWritingQueueIfWalking(),
    ])
    if (requestedSiteId === siteId.value) {
      showSite(loadedSite)
      loadScreenshots()
    }
  } catch {
    if (requestedSiteId === siteId.value) {
      site.value = null
    }
  } finally {
    if (requestedSiteId === siteId.value) {
      isLoadingSite.value = false
    }
  }
}

/**
 * Show a site as the API returned it, with its address ready to be corrected.
 * @param shownSite - The site to show.
 */
function showSite(shownSite: SiteCareSiteDetail): void {
  site.value = shownSite
  emailDraft.value = shownSite.email ?? ''
}

/** Stop looking again for the photographs being taken. */
function stopScreenshotPolling(): void {
  if (screenshotPollTimer !== null) {
    clearTimeout(screenshotPollTimer)
    screenshotPollTimer = null
  }
}

/**
 * Read the photographs of the site shown, and look again in a few seconds while they are being taken.
 * @returns A promise resolved once the photographs are shown; a failure keeps what is shown.
 */
async function loadScreenshots(): Promise<void> {
  const requestedSiteId: number | null = site.value?.id ?? null
  stopScreenshotPolling()
  if (requestedSiteId === null) {
    return
  }
  const loadedScreenshots: NotificationCaseScreenshots | null = await SiteCareService.getSiteScreenshots(
    requestedSiteId,
  ).catch((): NotificationCaseScreenshots | null => screenshots.value)
  if (requestedSiteId !== site.value?.id) {
    return
  }
  screenshots.value = loadedScreenshots
  if (loadedScreenshots?.status === 'pending' && screenshotPollCount < SCREENSHOT_POLL_LIMIT) {
    screenshotPollTimer = setTimeout((): void => {
      screenshotPollCount += 1
      loadScreenshots()
    }, SCREENSHOT_POLL_INTERVAL_MS)
  }
}

/**
 * Show a step of the page and bring it back to its top.
 * @param nextStep - The step to show.
 */
function goToStep(nextStep: SiteCareSitePageStep): void {
  actionFailureMessage.value = null
  if (nextStep === 'message' && site.value !== null) {
    followEmail(SiteCareService.siteEmailSource(site.value.id, showSiteIfStillShown))
  } else if (step.value === 'message') {
    saveChangesAndStopFollowing()
  }
  step.value = nextStep
  scrollToTop()
}

/**
 * Run one action on the site shown, then show the site as the API returned it.
 * @param action - The action, shown as pending meanwhile.
 * @param request - The call to make for the site.
 * @param failureFallback - The sentence to give when the API says nothing readable about a failure.
 * @returns The updated site, or the sentence saying why the action failed; neither when another action is pending.
 */
async function runSiteAction(
  action: SiteCareSiteAction,
  request: (actedSiteId: number) => Promise<SiteCareSiteDetail>,
  failureFallback: string,
): Promise<SiteCareSiteActionOutcome> {
  const actedSiteId: number | null = site.value?.id ?? null
  if (actedSiteId === null || pendingAction.value !== null) {
    return { updatedSite: null, failureMessage: null }
  }
  pendingAction.value = action
  actionFailureMessage.value = null
  try {
    const updatedSite: SiteCareSiteDetail = await request(actedSiteId)
    if (actedSiteId === site.value?.id) {
      showSite(updatedSite)
    }
    return { updatedSite, failureMessage: null }
  } catch (error: unknown) {
    return { updatedSite: null, failureMessage: SiteCareService.failureMessage(error, failureFallback) }
  } finally {
    pendingAction.value = null
  }
}

/**
 * Show a site the API returned after a send, unless the page moved on to another site meanwhile.
 * @param sentSite - The site as the API returned it.
 */
function showSiteIfStillShown(sentSite: SiteCareSiteDetail): void {
  if (sentSite.id === site.value?.id) {
    showSite(sentSite)
  }
}

/**
 * Show what left, or when it will, once the email written by the AI was sent or planned for the site still shown.
 * @param sentEmailLabel - What the send said, null when nothing left (the reason is shown in the card).
 * @param sentSiteId - The site the email was written for.
 */
function showSentEmail(sentEmailLabel: string | null, sentSiteId: number | null): void {
  if (sentEmailLabel === null || sentSiteId !== site.value?.id) {
    return
  }
  sentLabel.value = sentEmailLabel
  goToStep('sent')
}

/**
 * Send the email written by the AI now when it is a good time, else propose the next morning first.
 * @returns A promise resolved once the email left, or the proposal or the failure is shown.
 */
async function sendWrittenEmailOrProposeLater(): Promise<void> {
  const sentSiteId: number | null = site.value?.id ?? null
  showSentEmail(await sendOrProposeLater(), sentSiteId)
}

/**
 * Send the email written by the AI now, or at the time accepted.
 * @param sendAt - When to send it (the time the API proposed), null to send it now.
 * @returns A promise resolved once the email left or was planned, or its failure is shown.
 */
async function sendWrittenEmail(sendAt: string | null): Promise<void> {
  const sentSiteId: number | null = site.value?.id ?? null
  showSentEmail(await send(sendAt), sentSiteId)
}

/**
 * Call off the first message planned for the site; its message can then be written again.
 * @returns A promise resolved once the message is called off, or the failure is shown.
 */
async function cancelScheduledMessage(): Promise<void> {
  const outcome: SiteCareSiteActionOutcome = await runSiteAction(
    'cancel-scheduled-message',
    (actedSiteId: number): Promise<SiteCareSiteDetail> => SiteCareService.cancelScheduledMessage(actedSiteId),
    'L’envoi programmé n’a pas pu être annulé.',
  )
  if (outcome.updatedSite !== null) {
    toast.success('Envoi programmé annulé.')
  }
  actionFailureMessage.value = outcome.failureMessage
}

/**
 * Look for the prospect's address on its website; the form to type it opens when none is found.
 * @returns A promise resolved once the result is shown.
 */
async function findEmail(): Promise<void> {
  emailSearchResult.value = null
  const outcome: SiteCareSiteActionOutcome = await runSiteAction(
    'find-email',
    (actedSiteId: number): Promise<SiteCareSiteDetail> => SiteCareService.findSiteEmail(actedSiteId),
    'La recherche de l’adresse n’a pas abouti. Réessayez dans un instant.',
  )
  if (outcome.updatedSite !== null) {
    const foundEmail: string | null = outcome.updatedSite.email
    emailSearchResult.value =
      foundEmail === null
        ? 'Aucune adresse trouvée sur son site. Vous pouvez la saisir.'
        : 'Adresse trouvée sur son site.'
    isEmailFormOpen.value = foundEmail === null
  }
  actionFailureMessage.value = outcome.failureMessage
}

/** Open the field that types or corrects the prospect's address. */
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
  const outcome: SiteCareSiteActionOutcome = await runSiteAction(
    'save-email',
    (actedSiteId: number): Promise<SiteCareSiteDetail> =>
      SiteCareService.updateSiteEmail(actedSiteId, { email: typedEmail }),
    'L’adresse n’a pas pu être enregistrée.',
  )
  if (outcome.updatedSite !== null) {
    isEmailFormOpen.value = false
    emailSearchResult.value = null
    toast.success('Adresse enregistrée.')
  }
  actionFailureMessage.value = outcome.failureMessage
}

/**
 * Look at the site again from the outside.
 * @returns A promise resolved once the new check is shown, or the failure is.
 */
async function recheckSite(): Promise<void> {
  const outcome: SiteCareSiteActionOutcome = await runSiteAction(
    'recheck',
    (actedSiteId: number): Promise<SiteCareSiteDetail> => SiteCareService.recheckSite(actedSiteId),
    'Le site n’a pas pu être recontrôlé.',
  )
  if (outcome.updatedSite !== null) {
    toast.success('Site recontrôlé.')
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
 * Put the prospect in monthly follow-up at the price typed.
 * @returns A promise resolved once the follow-up started, or the failure is shown.
 */
async function startCarePlan(): Promise<void> {
  const monthlyEuros: number | null = carePlanMonthlyEuros.value
  if (!canStartCarePlan.value || monthlyEuros === null) {
    return
  }
  const outcome: SiteCareSiteActionOutcome = await runSiteAction(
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
 * Stop the monthly follow-up of the prospect, once confirmed, then read the site again.
 * @returns A promise resolved once the follow-up stopped, or the failure is shown.
 */
async function stopCarePlan(): Promise<void> {
  const carePlanId: number | null = site.value?.care_plan?.id ?? null
  if (carePlanId === null) {
    return
  }
  const outcome: SiteCareSiteActionOutcome = await runSiteAction(
    'stop-care-plan',
    async (actedSiteId: number): Promise<SiteCareSiteDetail> => {
      await SiteCareService.stopCarePlan(carePlanId)
      return SiteCareService.getSite(actedSiteId)
    },
    'L’arrêt du suivi n’a pas pu être confirmé. Rechargez la page pour vérifier.',
  )
  if (outcome.updatedSite !== null) {
    toast.success('Suivi arrêté.')
  }
  actionFailureMessage.value = outcome.failureMessage
}

/**
 * Take the prospect out of the list, once confirmed.
 * @returns A promise resolved once the prospect is removed, or the failure is shown.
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
    goToStep('removed')
  } catch (error: unknown) {
    actionFailureMessage.value = SiteCareService.failureMessage(error, 'Le prospect n’a pas pu être retiré.')
  } finally {
    pendingAction.value = null
  }
}

watch(
  (): number | null => siteId.value,
  async (): Promise<void> => {
    resetPage()
    backDestination.value = readBackDestination()
    scrollToTop()
    await loadSite()
  },
)

onMounted(async (): Promise<void> => {
  backDestination.value = readBackDestination()
  await loadSite()
})

onBeforeUnmount((): void => {
  saveChangesAndStopFollowing()
  stopScreenshotPolling()
})
</script>
