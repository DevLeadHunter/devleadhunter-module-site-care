<template>
  <div class="app-screen @4xl:mx-0 @4xl:max-w-2xl">
    <template v-if="batchStatus !== 'loaded' || series.mails.length === 0">
      <SiteCareBackLink :to="backDestination.to" :should-go-back-in-history="backDestination.shouldGoBackInHistory">
        {{ backDestination.label }}
      </SiteCareBackLink>
      <UiLoader v-if="batchStatus === 'loading'" label="Chargement…" />
      <SiteCareLoadFailure
        v-else-if="batchStatus === 'failed'"
        message="Les sites ne se chargent pas"
        @retry="loadSeries"
      />
      <p v-else class="app-screen-sub py-10 text-center">Aucun mail à écrire</p>
    </template>

    <template v-else-if="series.phase === 'review' && currentMail !== null">
      <div class="flex items-center justify-between gap-4">
        <SiteCareBackLink :to="backDestination.to" :should-go-back-in-history="backDestination.shouldGoBackInHistory">
          {{ backDestination.label }}
        </SiteCareBackLink>
        <span class="font-mono text-[13px] text-[var(--app-ink-soft)]" aria-hidden="true">{{ positionLabel }}</span>
      </div>
      <div
        class="h-1 overflow-hidden rounded-full bg-[var(--app-line)]"
        role="img"
        :aria-label="`Mail ${series.currentIndex + 1} sur ${series.mails.length}`"
      >
        <div
          class="h-full rounded-full bg-[var(--app-ink)] transition-[width] duration-300 motion-reduce:transition-none"
          :style="{ width: progressWidth }"
        />
      </div>
      <div>
        <h1 class="app-screen-title">{{ currentMail.businessName }}</h1>
        <p class="app-screen-sub">{{ currentMail.fact }}</p>
      </div>
      <SiteCareMailCard
        v-model:feedback="series.feedbackDraft"
        :recipient-email="currentMail.recipientEmail"
        :subject="currentMail.subject"
        :body="currentMail.body"
        :is-written-by-model="currentMail.isWrittenByModel"
        :is-writing="currentMail.status === 'writing' || currentMail.status === 'waiting'"
        :failure-message="currentMail.failureMessage"
        :is-feedback-open="series.isFeedbackOpen"
        @rewrite="rewriteCurrentMail"
      />
      <p v-if="skipFailureMessage !== null" class="text-center text-sm text-[var(--app-red)]" role="alert">
        {{ skipFailureMessage }}
      </p>
      <button type="button" class="app-link-quiet" :disabled="isSkipping" @click="stopContactingModal?.open()">
        {{ SITE_CARE_STOP_CONTACTING_LABEL }}
      </button>
      <SiteCareActionBar>
        <button
          v-if="currentMail.status === 'failed'"
          type="button"
          class="app-btn-primary app-btn-lg"
          @click="retryCurrentMail"
        >
          Réessayer
        </button>
        <template v-else>
          <button
            type="button"
            class="app-btn-secondary app-btn-lg"
            :disabled="!isCurrentMailReady"
            :aria-expanded="series.isFeedbackOpen"
            @click="toggleFeedback"
          >
            Pas comme ça
          </button>
          <button
            type="button"
            class="app-btn-primary app-btn-lg"
            :disabled="!isCurrentMailReady"
            @click="validateCurrentMailAndScrollUp"
          >
            Valider
          </button>
        </template>
      </SiteCareActionBar>
    </template>

    <template v-else-if="series.phase === 'done'">
      <SiteCareDoneMark :title="doneTitle">
        <ul v-if="refusedMails.length > 0" class="flex flex-col gap-1 text-sm text-[var(--app-red)]">
          <li v-for="mail in refusedMails" :key="mail.siteId">{{ mail.businessName }} : {{ mail.sendRefusal }}</li>
        </ul>
      </SiteCareDoneMark>
      <SiteCareActionBar is-stacked>
        <SiteCareReturnLink
          :to="finishDestination.to"
          :should-go-back-in-history="finishDestination.shouldGoBackInHistory"
          class="app-btn-primary app-btn-lg"
        >
          {{ finishDestination.label }}
        </SiteCareReturnLink>
        <NuxtLink :to="SITE_CARE_SECTION_PATH" class="app-btn-secondary app-btn-lg">
          {{ SITE_CARE_HOME_RETURN_LABEL }}
        </NuxtLink>
      </SiteCareActionBar>
    </template>

    <template v-else>
      <button
        type="button"
        class="app-screen-back"
        :disabled="series.phase === 'sending'"
        @click="reviewMailsAgainAndScrollUp"
      >
        <UIcon name="i-lucide-chevron-left" class="size-5" aria-hidden="true" />
        Revoir les mails
      </button>
      <h1 class="app-screen-title">{{ validatedCountLabel }}</h1>
      <UiRecordRowGroup v-if="validatedMails.length > 0" class="mt-2">
        <UiRecordRow
          v-for="mail in validatedMails"
          :key="mail.siteId"
          :title="mail.businessName"
          :fact="mail.fact"
          :to="null"
        />
      </UiRecordRowGroup>
      <SiteCareActionBar is-stacked>
        <UiEmailSendChoice
          v-if="validatedMails.length > 0"
          has-large-buttons
          :is-sending="series.phase === 'sending'"
          @send="sendSeries"
        />
        <NuxtLink v-else :to="SITE_CARE_SECTION_PATH" class="app-btn-primary app-btn-lg">
          {{ SITE_CARE_HOME_RETURN_LABEL }}
        </NuxtLink>
      </SiteCareActionBar>
    </template>

    <UiConfirmModal
      ref="stopContactingModal"
      :title="SITE_CARE_STOP_CONTACTING_LABEL"
      :message="`${currentMail?.businessName ?? 'Ce site'} sort de vos listes et n’est plus relu.`"
      confirm-text="Ne plus le contacter"
      cancel-text="Annuler"
      @confirm="stopContactingCurrentSite"
    />
  </div>
</template>

<script lang="ts" setup>
import type { ComputedRef, PropType, Ref } from 'vue'
import type { UseDashboardScrollReturn } from '~/types/Composables'
import type { UseModuleAssistantConversationReturn } from '~/types/ModuleAssistant'
import type { UiConfirmModalHandle } from '~/types/UiConfirmModal'
import type { SiteCareAssistantCard } from '../../types/SiteCareAssistant'
import type { SiteCareBackDestination } from '../../types/SiteCareBackLink'
import type {
  SiteCareMailSeriesBatchStatus,
  SiteCareMailSeriesFinishDestination,
  SiteCareMailSeriesOutcome,
  SiteCareMailSeriesProps,
  UseSiteCareMailSeriesReturn,
} from '../../types/SiteCareMailSeries'
import type { SiteCareSiteRow } from '../../types/SiteCareSiteLists'
import { computed, onMounted, ref } from 'vue'
import { useDashboardScroll } from '~/composables/useDashboardScroll'
import { useModuleAssistantConversation } from '~/composables/useModuleAssistantConversation'
import { useSiteCareMailSeries } from '../../composables/useSiteCareMailSeries'
import {
  SITE_CARE_ASSISTANT_BACK_DESTINATION,
  SITE_CARE_ASSISTANT_CONVERSATION_KEY,
  SITE_CARE_ASSISTANT_PATH,
  SITE_CARE_CONTACTED_PATH,
  SITE_CARE_HOME_RETURN_LABEL,
  SITE_CARE_SECTION_PATH,
  SITE_CARE_STOP_CONTACTING_LABEL,
  SITE_CARE_TO_CONTACT_BACK_DESTINATION,
} from '../../constants/siteCareModule'
import { SiteCareService } from '../../services/siteCareService'
import { SiteCareMailWording } from '../../utils/siteCareMailWording'
import { SiteCareRouteValues } from '../../utils/siteCareRouteValues'

const props: SiteCareMailSeriesProps = defineProps({
  loadBatch: {
    type: Function as PropType<() => Promise<SiteCareSiteRow[]>>,
    required: true,
  },
  stateKey: {
    type: String,
    required: true,
  },
  isStartedFromAssistant: {
    type: Boolean,
    default: false,
  },
})

const { scrollToTop }: UseDashboardScrollReturn = useDashboardScroll()
const { appendAnsweredExchange }: UseModuleAssistantConversationReturn<SiteCareAssistantCard> =
  useModuleAssistantConversation(SITE_CARE_ASSISTANT_CONVERSATION_KEY)
const {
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
}: UseSiteCareMailSeriesReturn = useSiteCareMailSeries(props.stateKey)

const defaultBackDestination: SiteCareBackDestination = props.isStartedFromAssistant
  ? SITE_CARE_ASSISTANT_BACK_DESTINATION
  : SITE_CARE_TO_CONTACT_BACK_DESTINATION

const batchStatus: Ref<SiteCareMailSeriesBatchStatus> = ref('loading')
const backDestination: Ref<SiteCareBackDestination> = ref(defaultBackDestination)
const stopContactingModal: Ref<UiConfirmModalHandle | null> = ref(null)
const isSkipping: Ref<boolean> = ref(false)
const skipFailureMessage: Ref<string | null> = ref(null)

const positionLabel: ComputedRef<string> = computed(
  (): string => `${series.value.currentIndex + 1} / ${series.value.mails.length}`,
)

const progressWidth: ComputedRef<string> = computed(
  (): string => `${Math.round(((series.value.currentIndex + 1) / series.value.mails.length) * 100)}%`,
)

const validatedCountLabel: ComputedRef<string> = computed((): string =>
  SiteCareMailWording.buildValidatedCountLabel(validatedMails.value.length),
)

const doneTitle: ComputedRef<string> = computed((): string =>
  SiteCareMailWording.buildSeriesOutcomeLabel(series.value.outcome ?? { sentCount: 0, scheduledLabel: null }),
)

const finishDestination: ComputedRef<SiteCareMailSeriesFinishDestination> = computed(
  (): SiteCareMailSeriesFinishDestination => {
    if (!props.isStartedFromAssistant) {
      return { to: SITE_CARE_CONTACTED_PATH, label: 'Voir les contactés', shouldGoBackInHistory: false }
    }
    return {
      to: SITE_CARE_ASSISTANT_PATH,
      label: SITE_CARE_ASSISTANT_BACK_DESTINATION.returnLabel,
      shouldGoBackInHistory:
        backDestination.value.shouldGoBackInHistory && backDestination.value.to.startsWith(SITE_CARE_ASSISTANT_PATH),
    }
  },
)

/**
 * Read the sites of the series and start writing their emails; the series kept for the same sites goes on.
 * @returns A promise resolved once the first email shows, or the failure does.
 */
async function loadSeries(): Promise<void> {
  batchStatus.value = 'loading'
  try {
    startSeries(await props.loadBatch(), 'first')
    batchStatus.value = 'loaded'
  } catch {
    batchStatus.value = 'failed'
  }
}

/** Keep the email shown, then show the next one from its top. */
function validateCurrentMailAndScrollUp(): void {
  validateCurrentMail()
  scrollToTop()
}

/** Go back from the sending to the emails, shown from the top. */
function reviewMailsAgainAndScrollUp(): void {
  reviewMailsAgain()
  scrollToTop()
}

/**
 * Take the site shown out of the lists, once confirmed, then show the next email.
 * @returns A promise resolved once the site left the lists, or the failure is shown.
 */
async function stopContactingCurrentSite(): Promise<void> {
  const stoppedSiteId: number | null = currentMail.value?.siteId ?? null

  if (stoppedSiteId === null || isSkipping.value) {
    return
  }
  isSkipping.value = true
  skipFailureMessage.value = null
  try {
    await SiteCareService.removeSite(stoppedSiteId)
    if (currentMail.value?.siteId === stoppedSiteId) {
      skipCurrentMail()
      scrollToTop()
    }
  } catch (error: unknown) {
    skipFailureMessage.value = SiteCareService.failureMessage(error, 'Le site n’a pas pu être retiré.')
  } finally {
    isSkipping.value = false
  }
}

/**
 * Send the validated emails now or at the time picked, then tell the assistant when the series came from it.
 * @param sendAt - When to send them (the morning the API gave), null to send them now.
 * @returns A promise resolved once every email left, was planned or was refused.
 */
async function sendSeries(sendAt: string | null): Promise<void> {
  const readMailCount: number = series.value.mails.length
  const outcome: SiteCareMailSeriesOutcome = await sendValidatedMails(sendAt)

  scrollToTop()
  if (props.isStartedFromAssistant && outcome.sentCount > 0) {
    appendAnsweredExchange(
      SiteCareMailWording.buildAssistantRequest(readMailCount),
      SiteCareMailWording.buildAssistantReport(outcome),
      [SiteCareMailWording.OPENED_MAILS_QUESTION],
    )
  }
}

onMounted(async (): Promise<void> => {
  backDestination.value = SiteCareRouteValues.readBackDestination(defaultBackDestination)
  await loadSeries()
})
</script>
