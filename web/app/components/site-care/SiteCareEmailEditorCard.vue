<template>
  <SiteCareCard title="Votre message" title-id="site-care-message-title">
    <template #info>
      <button
        v-if="!props.draftFailureMessage"
        type="button"
        class="ml-auto inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-lg px-2.5 text-sm text-[var(--app-ink-soft)] transition-colors hover:bg-[var(--app-surface-2)] hover:text-[var(--app-ink)] disabled:cursor-not-allowed disabled:opacity-50 pointer-coarse:min-h-11"
        :disabled="props.isDrafting || props.isSending"
        @click="emit('rewrite')"
      >
        <UIcon name="i-lucide-rotate-ccw" class="h-4 w-4" aria-hidden="true" />
        Réécrire
      </button>
    </template>

    <p v-if="props.draftFailureMessage" class="text-base text-[var(--app-red)]" role="alert">
      {{ props.draftFailureMessage }}
    </p>

    <template v-else>
      <dl class="grid grid-cols-[auto_minmax(0,1fr)] items-baseline gap-x-4 gap-y-3 text-base">
        <dt class="text-[var(--app-ink-soft)]">À</dt>
        <dd class="min-w-0 font-semibold break-all text-[var(--app-ink)]">{{ props.recipientLabel || '…' }}</dd>
      </dl>

      <label class="flex flex-col gap-1.5">
        <span class="text-[13px] font-medium text-[var(--app-ink-soft)]">Objet</span>
        <input
          v-model="subject"
          type="text"
          class="app-input h-11 text-base @2xl:h-10"
          maxlength="300"
          :readonly="props.isDrafting"
        />
      </label>

      <label class="flex flex-col gap-1.5">
        <span class="text-[13px] font-medium text-[var(--app-ink-soft)]">Texte</span>
        <textarea
          ref="bodyField"
          v-model="body"
          class="app-input min-h-72 resize-y py-3 text-base leading-relaxed"
          maxlength="12000"
          :readonly="props.isDrafting"
        />
      </label>

      <p v-if="props.isDrafting" class="flex items-center gap-2 text-sm text-[var(--app-ink-soft)]" role="status">
        <UIcon name="i-lucide-loader-circle" class="h-4 w-4 shrink-0 animate-spin motion-reduce:animate-none" />
        {{ props.hasWritingStarted ? 'L’IA écrit le mail…' : 'L’IA lit ce qui a été vu sur son site…' }}
      </p>
      <div v-else class="flex flex-col gap-1 text-sm leading-relaxed">
        <p v-if="props.signatureName" class="text-[var(--app-ink-soft)]">
          Votre signature « {{ props.signatureName }} » s’ajoute en bas. Relisez et modifiez librement.
        </p>
        <p v-else class="text-[var(--app-red)]">Aucune signature par défaut : le mail partira sans signature.</p>
        <p v-if="!props.isWrittenByModel" class="text-[var(--app-ink-soft)]">
          L’IA n’a pas répondu : voici le message habituel du module, à relire.
        </p>
      </div>
    </template>

    <SiteCarePreparedPageLink
      v-if="props.pageUrl !== null"
      :page-url="props.pageUrl"
      class="border-t border-[var(--app-line)] pt-2"
    />
  </SiteCareCard>
</template>

<script lang="ts" setup>
import type { EmitFn, ModelRef, PropType, Ref } from 'vue'
import type { SiteCareEmailEditorCardEmits, SiteCareEmailEditorCardProps } from '../../types/SiteCareEmailEditorCard'
import { nextTick, ref, watch } from 'vue'

const subject: ModelRef<string> = defineModel<string>('subject', { required: true })
const body: ModelRef<string> = defineModel<string>('body', { required: true })

const props: SiteCareEmailEditorCardProps = defineProps({
  recipientLabel: {
    type: String,
    required: true,
  },
  signatureName: {
    type: String as PropType<string | null>,
    default: null,
  },
  isWrittenByModel: {
    type: Boolean,
    default: true,
  },
  isDrafting: {
    type: Boolean,
    default: false,
  },
  hasWritingStarted: {
    type: Boolean,
    default: false,
  },
  isSending: {
    type: Boolean,
    default: false,
  },
  draftFailureMessage: {
    type: String,
    default: '',
  },
  pageUrl: {
    type: String as PropType<string | null>,
    default: null,
  },
})

const emit: EmitFn<SiteCareEmailEditorCardEmits> = defineEmits<SiteCareEmailEditorCardEmits>()

const bodyField: Ref<HTMLTextAreaElement | null> = ref(null)

watch(
  (): string => body.value,
  (): void => {
    if (!props.isDrafting) {
      return
    }
    nextTick((): void => {
      if (bodyField.value) {
        bodyField.value.scrollTop = bodyField.value.scrollHeight
      }
    })
  },
)
</script>
