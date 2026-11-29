<template>
  <div class="flex items-center gap-2">
    <button
      type="button"
      class="group flex min-h-16 min-w-0 flex-1 cursor-pointer items-center gap-3.5 py-3 text-left"
      @click="openPreparedPage"
    >
      <span
        class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[var(--app-violet-soft)] text-[var(--app-violet)]"
        aria-hidden="true"
      >
        <UIcon name="i-lucide-file-text" class="h-[18px] w-[18px]" />
      </span>
      <span class="min-w-0 flex-1">
        <span class="block text-[13px] font-medium text-[var(--app-ink-soft)]">La page préparée pour lui</span>
        <span class="block font-semibold break-all text-[var(--app-ink)] group-hover:underline">
          {{ pageAddressLabel }}
        </span>
      </span>
      <UIcon
        name="i-lucide-external-link"
        class="h-[18px] w-[18px] shrink-0 text-[var(--app-ink-soft)]"
        aria-label="Lien externe"
      />
    </button>
    <button
      type="button"
      class="inline-flex size-11 shrink-0 cursor-pointer items-center justify-center rounded-full text-[var(--app-ink-soft)] transition-colors hover:bg-[var(--app-surface-2)] hover:text-[var(--app-ink)]"
      aria-label="Copier le lien de la page"
      title="Copier le lien de la page"
      @click="copyPageAddress"
    >
      <UIcon name="i-lucide-copy" class="h-[18px] w-[18px]" />
    </button>
  </div>
</template>

<script lang="ts" setup>
import type { ComputedRef } from 'vue'
import type { UseOpenExternalUrlReturn, UseToastReturn } from '~/types/Composables'
import type { SiteCarePreparedPageLinkProps } from '../../types/SiteCarePreparedPageLink'
import { computed } from 'vue'
import { useOpenExternalUrl } from '~/composables/useOpenExternalUrl'
import { useToast } from '~/composables/useToast'
import { ClipboardCopy } from '~/utils/clipboardCopy'

const props: SiteCarePreparedPageLinkProps = defineProps({
  pageUrl: {
    type: String,
    required: true,
  },
})

const { openExternalUrl }: UseOpenExternalUrlReturn = useOpenExternalUrl()
const toast: UseToastReturn = useToast()

const pageAddressLabel: ComputedRef<string> = computed((): string => props.pageUrl.replace(/^https?:\/\//, ''))

/**
 * Open the page prepared for the prospect in a new tab, marked as an internal visit so it is not counted as his.
 * @returns A promise resolved once the page is opened.
 */
async function openPreparedPage(): Promise<void> {
  await openExternalUrl(`${props.pageUrl}${props.pageUrl.includes('?') ? '&' : '?'}internal=1`)
}

/**
 * Copy the page's address as the prospect receives it, to paste it in a message.
 * @returns A promise resolved once the copy is told.
 */
async function copyPageAddress(): Promise<void> {
  const hasCopied: boolean = await ClipboardCopy.copyText(props.pageUrl)
  if (hasCopied) {
    toast.success('Lien de la page copié.')
  } else {
    toast.error('Le lien n’a pas pu être copié.')
  }
}
</script>
