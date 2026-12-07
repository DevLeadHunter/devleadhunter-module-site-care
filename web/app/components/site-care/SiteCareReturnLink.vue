<template>
  <button v-if="props.shouldGoBackInHistory" type="button" @click="router.back()">
    <slot />
  </button>
  <NuxtLink v-else :to="props.to">
    <slot />
  </NuxtLink>
</template>

<script lang="ts" setup>
import type { PropType } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import type { SiteCareReturnLinkProps } from '../../types/SiteCareReturnLink'

const props: SiteCareReturnLinkProps = defineProps({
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
