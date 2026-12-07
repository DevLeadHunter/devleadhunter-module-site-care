<template>
  <SiteCareSiteSheet
    :site-id="siteId"
    :default-back-destination="SITE_CARE_TO_CONTACT_BACK_DESTINATION"
    :own-section-path="SITE_CARE_SITES_PATH"
  />
</template>

<script lang="ts" setup>
import type { ComputedRef } from 'vue'
import { computed } from 'vue'
import { SITE_CARE_SITES_PATH, SITE_CARE_TO_CONTACT_BACK_DESTINATION } from '../../../../constants/siteCareModule'
import { SiteCareRouteValues } from '../../../../utils/siteCareRouteValues'

definePageMeta({ layout: 'dashboard', middleware: ['auth', 'site-care-module'] })

useSeoMeta({ title: 'Site à contacter · Entretien de sites · DevLeadHunter' })

const route: ReturnType<typeof useRoute> = useRoute()

const siteId: ComputedRef<number | null> = computed((): number | null =>
  SiteCareRouteValues.readPositiveInteger(route.params.siteId),
)
</script>
