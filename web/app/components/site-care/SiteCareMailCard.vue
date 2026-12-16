<template>
  <section class="flex flex-col gap-1.5 rounded-2xl border border-[var(--app-line)] bg-[var(--app-surface)] p-5">
    <span v-if="props.label !== null" class="app-screen-label mt-0 mb-1">{{ props.label }}</span>
    <span v-if="props.recipientEmail !== ''" class="text-sm [overflow-wrap:anywhere] text-[var(--app-ink-soft)]">
      À {{ props.recipientEmail }}
    </span>
    <h2 v-if="props.subject !== ''" class="text-lg leading-snug font-semibold text-[var(--app-ink)]">
      {{ props.subject }}
    </h2>
    <p v-if="props.failureMessage !== null" class="text-[15px] leading-normal text-[var(--app-red)]" role="alert">
      {{ props.failureMessage }}
    </p>
    <p
      v-else-if="props.body !== ''"
      class="mt-1 text-base leading-[1.55] [overflow-wrap:anywhere] whitespace-pre-line text-[var(--app-ink)]"
    >
      {{ props.body }}
    </p>
    <p
      v-if="!props.isWrittenByModel && !props.isWriting && props.failureMessage === null"
      class="mt-2 text-sm text-[var(--app-ink-soft)]"
    >
      L’IA n’a pas répondu : voici le message habituel.
    </p>
    <p v-if="props.isWriting" class="mt-1 flex items-center gap-2 text-[15px] text-[var(--app-ink-soft)]" role="status">
      <UIcon name="i-lucide-loader-circle" class="size-4 animate-spin motion-reduce:animate-none" aria-hidden="true" />
      J’écris le mail
    </p>
    <form
      v-if="props.isFeedbackOpen"
      ref="feedbackForm"
      class="mt-3 flex flex-col gap-2"
      @submit.prevent="emit('rewrite')"
    >
      <label :for="props.feedbackFieldId" class="sr-only">Ce qui ne va pas dans ce mail</label>
      <textarea
        :id="props.feedbackFieldId"
        ref="feedbackField"
        v-model="feedback"
        :maxlength="SITE_CARE_MAIL_FEEDBACK_MAXIMUM_LENGTH"
        placeholder="Ce qui ne va pas"
        class="min-h-22 w-full resize-y rounded-xl border border-[var(--app-line)] bg-[var(--app-bg)] px-4 py-3 text-base text-[var(--app-ink)] outline-none placeholder:text-[var(--app-ink-soft)] focus:border-[var(--app-ink-soft)]"
      />
      <button type="submit" class="app-btn-secondary app-btn-lg @4xl:self-end" :disabled="props.isWriting">
        Réécrire ce mail
      </button>
    </form>
  </section>
</template>

<script lang="ts" setup>
import type { EmitFn, ModelRef, PropType, Ref } from 'vue'
import type { SiteCareMailCardEmits, SiteCareMailCardProps } from '../../types/SiteCareMailCard'
import { nextTick, ref, watch } from 'vue'
import { SITE_CARE_MAIL_FEEDBACK_MAXIMUM_LENGTH } from '../../constants/siteCareMails'

const props: SiteCareMailCardProps = defineProps({
  label: {
    type: String as PropType<string | null>,
    default: null,
  },
  recipientEmail: {
    type: String,
    required: true,
  },
  subject: {
    type: String,
    required: true,
  },
  body: {
    type: String,
    required: true,
  },
  isWrittenByModel: {
    type: Boolean,
    default: true,
  },
  isWriting: {
    type: Boolean,
    default: false,
  },
  failureMessage: {
    type: String as PropType<string | null>,
    default: null,
  },
  isFeedbackOpen: {
    type: Boolean,
    default: false,
  },
  feedbackFieldId: {
    type: String,
    default: 'site-care-mail-feedback',
  },
})

const emit: EmitFn<SiteCareMailCardEmits> = defineEmits<SiteCareMailCardEmits>()

const feedback: ModelRef<string> = defineModel<string>('feedback', { default: '' })

const feedbackForm: Ref<HTMLFormElement | null> = ref(null)
const feedbackField: Ref<HTMLTextAreaElement | null> = ref(null)

/**
 * Bring the field that says what is wrong into view, ready to type.
 * @returns A promise resolved once the field is shown.
 */
async function showFeedbackField(): Promise<void> {
  await nextTick()
  const prefersReducedMotion: boolean = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  feedbackForm.value?.scrollIntoView({ block: 'nearest', behavior: prefersReducedMotion ? 'auto' : 'smooth' })
  feedbackField.value?.focus({ preventScroll: true })
}

watch(
  (): boolean => props.isFeedbackOpen,
  (isOpen: boolean): void => {
    if (isOpen) {
      showFeedbackField()
    }
  },
)
</script>
