<template>
  <SiteCareReturnLink :to="props.to" :should-go-back-in-history="props.shouldGoBackInHistory" class="app-screen-back">
    <UIcon name="i-lucide-chevron-left" class="size-5" aria-hidden="true" />
    <slot />
  </SiteCareReturnLink>
</template>

<script lang="ts" setup>
import type { PropType } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import type { SiteCareBackLinkProps } from '../../types/SiteCareBackLink'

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
</script>
