<template>
  <UiRecordRowGroup :aria-label="props.block.label" role="region">
    <template #header>
      <NuxtLink
        :to="links.to"
        class="flex items-center gap-3 py-5 pr-3.5 pl-5 transition-colors hover:bg-[var(--app-surface-2)] focus-visible:bg-[var(--app-surface-2)] focus-visible:outline-none"
      >
        <span class="flex min-w-0 flex-1 flex-col gap-1">
          <span class="text-[15px] text-[var(--app-ink-soft)]">{{ props.block.label }}</span>
          <span class="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span class="text-[28px] leading-none font-semibold text-[var(--app-ink)] tabular-nums">
              {{ props.block.count_label }}
            </span>
            <span
              v-if="props.block.pill !== null"
              class="inline-flex min-h-6 items-center rounded-full px-2.5 py-0.5 text-[13px] font-medium"
              :class="PILL_TONE_CLASSES[props.block.pill.tone]"
            >
              {{ props.block.pill.label }}
            </span>
          </span>
        </span>
        <UIcon name="i-lucide-chevron-right" class="size-5 shrink-0 text-[var(--app-ink-soft)]" aria-hidden="true" />
      </NuxtLink>
    </template>
    <UiRecordRow
      v-for="row in props.block.rows"
      :key="row.id"
      :title="row.business_name"
      :fact="row.fact"
      :to="`${links.rowPathPrefix}/${row.id}`"
    />
    <template v-if="props.block.writing_label !== null && links.writingTo !== null" #footer>
      <div class="px-5 pt-1 pb-5">
        <NuxtLink :to="links.writingTo" class="app-btn-primary app-btn-lg @4xl:w-full">
          {{ props.block.writing_label }}
        </NuxtLink>
      </div>
    </template>
  </UiRecordRowGroup>
</template>

<script lang="ts" setup>
import type { ComputedRef, PropType } from 'vue'
import type {
  SiteCareHomeBlock,
  SiteCareHomeBlockLinks,
  SiteCareHomeBlockProps,
  SiteCareHomePillTone,
} from '../../types/SiteCareHomeBlock'
import { computed } from 'vue'
import { SITE_CARE_HOME_BLOCK_LINKS } from '../../constants/siteCareModule'

const props: SiteCareHomeBlockProps = defineProps({
  block: {
    type: Object as PropType<SiteCareHomeBlock>,
    required: true,
  },
})

const PILL_TONE_CLASSES: Record<SiteCareHomePillTone, string> = {
  neutral: 'bg-[var(--app-surface-2)] text-[var(--app-ink-soft)]',
  green: 'bg-[var(--app-green-soft)] text-[var(--app-green)]',
}

const links: ComputedRef<SiteCareHomeBlockLinks> = computed(
  (): SiteCareHomeBlockLinks => SITE_CARE_HOME_BLOCK_LINKS[props.block.key],
)
</script>
