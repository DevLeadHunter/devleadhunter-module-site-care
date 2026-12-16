<template>
  <div class="app-screen">
    <div>
      <h1 class="app-screen-title">{{ SITE_CARE_HOME_LABEL }}</h1>
      <p v-if="home?.night_note" class="app-screen-sub">{{ home.night_note }}</p>
    </div>

    <UiLoader v-if="home === null && isLoadingHome" label="Chargement…" />

    <SiteCareLoadFailure v-else-if="home === null" message="L’accueil ne se charge pas" @retry="loadHome" />

    <div v-else class="contents @4xl:grid @4xl:grid-cols-3 @4xl:items-start @4xl:gap-6">
      <SiteCareHomeBlock v-for="block in home.blocks" :key="block.key" :block="block" />
    </div>
  </div>
</template>

<script lang="ts" setup>
import type { Ref } from 'vue'
import type { SiteCareHome } from '../../../types/SiteCareSiteLists'
import { onMounted, ref } from 'vue'
import { SITE_CARE_HOME_LABEL, SITE_CARE_HOME_PAGE_STATE_KEY } from '../../../constants/siteCareModule'
import { SiteCareService } from '../../../services/siteCareService'

definePageMeta({ layout: 'dashboard', middleware: ['auth', 'site-care-module'] })

useSeoMeta({ title: 'Accueil · Entretien de sites · DevLeadHunter' })

const home: Ref<SiteCareHome | null> = useState(SITE_CARE_HOME_PAGE_STATE_KEY, (): SiteCareHome | null => null)
const isLoadingHome: Ref<boolean> = ref(true)

/**
 * Read the blocks of the home page; a failure keeps what is shown.
 * @returns A promise resolved once the blocks are shown, or the failure is.
 */
async function loadHome(): Promise<void> {
  isLoadingHome.value = true
  try {
    home.value = await SiteCareService.getHome()
  } catch {
    // The page says it did not load and offers to try again.
  } finally {
    isLoadingHome.value = false
  }
}

onMounted(loadHome)
</script>
