<template>
  <ol class="rounded-2xl border border-[var(--app-line)] bg-[var(--app-surface)] px-5">
    <li
      v-for="step in props.steps"
      :key="step.label"
      class="flex min-h-14 items-center gap-3 py-3.5 not-first:border-t not-first:border-[var(--app-line)]"
    >
      <span class="size-2.5 shrink-0 rounded-full" :class="STEP_DOT_CLASSES[step.state]" aria-hidden="true" />
      <span class="min-w-0 flex-1 text-[15px] font-semibold text-[var(--app-ink)]">{{ step.label }}</span>
      <span v-if="step.when_label !== null" class="shrink-0 text-sm text-[var(--app-ink-soft)]">
        {{ step.when_label }}
      </span>
    </li>
  </ol>
</template>

<script lang="ts" setup>
import type { PropType } from 'vue'
import type { SiteCareTimelineStep, SiteCareTimelineStepState } from '../../types/SiteCareSite'
import type { SiteCareTimelineProps } from '../../types/SiteCareTimeline'

const props: SiteCareTimelineProps = defineProps({
  steps: {
    type: Array as PropType<SiteCareTimelineStep[]>,
    required: true,
  },
})

const STEP_DOT_CLASSES: Record<SiteCareTimelineStepState, string> = {
  done: 'bg-[var(--app-green)]',
  bad: 'bg-[var(--app-red)]',
  waiting: 'bg-[var(--app-line)]',
}
</script>
