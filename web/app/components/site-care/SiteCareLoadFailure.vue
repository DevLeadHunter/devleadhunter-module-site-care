<template>
  <p class="app-screen-sub py-10 text-center">{{ props.message }}</p>
  <button type="button" class="app-btn-secondary app-btn-lg @4xl:self-center" @click="emit('retry')">Réessayer</button>
</template>

<script lang="ts" setup>
import type { EmitFn } from 'vue'
import type { SiteCareLoadFailureEmits, SiteCareLoadFailureProps } from '../../types/SiteCareLoadFailure'

const props: SiteCareLoadFailureProps = defineProps({
  message: {
    type: String,
    required: true,
  },
})

const emit: EmitFn<SiteCareLoadFailureEmits> = defineEmits<SiteCareLoadFailureEmits>()
</script>
