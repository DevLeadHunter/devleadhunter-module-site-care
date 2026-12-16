<template>
  <div
    class="sticky bottom-0 mt-auto flex gap-3 bg-[var(--app-bg)] pt-3 pb-1 shadow-[0_2.5rem_0_0_var(--app-bg)] @4xl:static @4xl:mt-0 @4xl:p-0 @4xl:shadow-none"
    :class="props.isStacked ? 'flex-col gap-2' : '*:flex-1'"
  >
    <slot />
  </div>
</template>

<script lang="ts" setup>
import type { SiteCareActionBarProps } from '../../types/SiteCareActionBar'

const props: SiteCareActionBarProps = defineProps({
  isStacked: {
    type: Boolean,
    default: false,
  },
})

defineSlots<{
  default: () => unknown
}>()
</script>
