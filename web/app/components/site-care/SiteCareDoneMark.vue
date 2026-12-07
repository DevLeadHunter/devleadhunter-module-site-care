<template>
  <div class="flex flex-col items-center gap-5 px-3 pt-16 text-center" role="status">
    <span
      class="flex size-14 items-center justify-center rounded-full bg-[var(--app-green-soft)] text-[var(--app-green)]"
      aria-hidden="true"
    >
      <UIcon name="i-lucide-check" class="size-7" />
    </span>
    <h2 class="text-xl leading-snug font-semibold text-balance text-[var(--app-ink)]">{{ props.title }}</h2>
    <slot />
  </div>
</template>

<script lang="ts" setup>
import type { SiteCareDoneMarkProps } from '../../types/SiteCareDoneMark'

const props: SiteCareDoneMarkProps = defineProps({
  title: {
    type: String,
    required: true,
  },
})

defineSlots<{
  default?: () => unknown
}>()
</script>
