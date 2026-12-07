<template>
  <figure v-if="props.proof.status === 'ready' && props.proof.url !== null" class="flex w-full flex-col gap-2">
    <a
      :href="props.proof.full_url ?? props.proof.url"
      target="_blank"
      rel="noopener"
      :aria-label="`Agrandir la photo : ${props.proof.title ?? props.businessName}`"
    >
      <img
        :src="props.proof.url"
        :alt="`${props.businessName}, ${(props.proof.title ?? 'photo du site').toLowerCase()}`"
        loading="lazy"
        class="aspect-[1350/900] w-full rounded-xl border border-[var(--app-line)] bg-[var(--app-surface-2)] object-cover object-top"
      />
    </a>
    <figcaption v-if="props.proof.caption !== null" class="text-[13px] text-[var(--app-ink-soft)]">
      {{ props.proof.caption }}
    </figcaption>
  </figure>
  <div
    v-else-if="props.proof.status === 'pending'"
    class="flex aspect-[1350/900] w-full items-center justify-center gap-2 rounded-xl border border-dashed border-[var(--app-line)] bg-[var(--app-surface-2)] text-sm text-[var(--app-ink-soft)]"
    role="status"
  >
    <UIcon name="i-lucide-loader-circle" class="size-4 animate-spin motion-reduce:animate-none" aria-hidden="true" />
    Photo en cours
  </div>
</template>

<script lang="ts" setup>
import type { PropType } from 'vue'
import type { SiteCareProofPhotoProps } from '../../types/SiteCareProofPhoto'
import type { SiteCareProof } from '../../types/SiteCareSite'

const props: SiteCareProofPhotoProps = defineProps({
  proof: {
    type: Object as PropType<SiteCareProof>,
    required: true,
  },
  businessName: {
    type: String,
    required: true,
  },
})
</script>
