<template>
  <button v-if="props.shouldGoBackInHistory" type="button" :class="BACK_LINK_CLASSES" @click="router.back()">
    <UIcon name="i-lucide-chevron-left" class="h-4 w-4" aria-hidden="true" />
    <slot />
  </button>
  <NuxtLink v-else :to="props.to" :class="BACK_LINK_CLASSES">
    <UIcon name="i-lucide-chevron-left" class="h-4 w-4" aria-hidden="true" />
    <slot />
  </NuxtLink>
</template>

<script lang="ts" setup>
import type { PropType } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import type { SiteCareBackLinkProps } from '../../types/SiteCareBackLink'

const BACK_LINK_CLASSES: string =
  'inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-full border border-[var(--app-line)] bg-[var(--app-surface)] pr-[18px] pl-3 text-[15px] font-medium text-[var(--app-ink)] transition-colors hover:border-[var(--app-ink-soft)]'

const props: SiteCareBackLinkProps = defineProps({
  to: {
    type: [String, Object] as PropType<RouteLocationRaw>,
    required: true,
  },
  shouldGoBackInHistory: {
    type: Boolean,
    default: false,
  },
})

const router: ReturnType<typeof useRouter> = useRouter()
</script>
